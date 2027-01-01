"""Optional, pinned local ONNX rankers for evaluation of visible evidence."""

import argparse
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import NamedTemporaryFile


@dataclass(frozen=True)
class ModelSpec:
    repository: str
    revision: str
    graph: str
    graph_sha256: str
    tokenizer_sha256: str
    pooling: str
    query_prefix: str = ""

    def files(self):
        return (
            (self.graph, "model.onnx", self.graph_sha256, 145_000_000),
            ("tokenizer.json", "tokenizer.json", self.tokenizer_sha256, 5_000_000),
        )


MODELS = {
    "minilm": ModelSpec(
        "sentence-transformers/all-MiniLM-L6-v2", "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        "onnx/model_qint8_arm64.onnx", "4278337fd0ff3c68bfb6291042cad8ab363e1d9fbc43dcb499fe91c871902474",
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037", "mean",
    ),
    "bge": ModelSpec(
        "BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
        "onnx/model.onnx", "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
        "cls", "Represent this sentence for searching relevant passages: ",
    ),
}


def _check(path, expected):
    checksum = sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            checksum.update(block)
    if checksum.hexdigest() != expected:
        raise ValueError(f"Downloaded file does not match its pinned checksum: {path.name}.")


def setup(directory, name):
    """Download only pinned model data and a tokenizer, with TLS and checked byte hashes."""
    curl = shutil.which("curl")
    if curl is None:
        raise RuntimeError("Optional model setup needs curl.")
    spec = MODELS[name]
    destination = directory / name
    destination.mkdir(parents=True, exist_ok=True)
    for relative, filename, expected, limit in spec.files():
        target = destination / filename
        if target.exists():
            _check(target, expected)
            continue
        with NamedTemporaryFile(dir=destination, prefix="atlas-download-", delete=False) as file:
            staged = Path(file.name)
        try:
            url = f"https://huggingface.co/{spec.repository}/resolve/{spec.revision}/{relative}"
            subprocess.run(
                [curl, "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
                 "--proto-redir", "=https", "--connect-timeout", "15", "--max-time", "120",
                 "--max-filesize", str(limit), "--output", str(staged), url],
                check=True,
            )
            _check(staged, expected)
            staged.replace(target)
        finally:
            staged.unlink(missing_ok=True)
    return destination


class OfflineRanker:
    """Evaluate retrieved excerpts only. The optional model never generates answers."""

    def __init__(self, directory, name):
        import numpy
        import onnxruntime
        from tokenizers import Tokenizer

        self.spec = MODELS[name]
        self._np = numpy
        files = directory / name
        for _, filename, expected, _ in self.spec.files():
            _check(files / filename, expected)
        onnxruntime.disable_telemetry_events()
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(str(files / "model.onnx"), sess_options=options,
                                                    providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(files / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding()
        self._encode_documents = lru_cache(maxsize=4)(self._encode)

    def _encode(self, texts):
        np = self._np
        encodings = self.tokenizer.encode_batch(texts)
        features = {
            "input_ids": np.array([item.ids for item in encodings], dtype=np.int64),
            "attention_mask": np.array([item.attention_mask for item in encodings], dtype=np.int64),
            "token_type_ids": np.array([item.type_ids for item in encodings], dtype=np.int64),
        }
        hidden = self.session.run(["last_hidden_state"], features)[0]
        if self.spec.pooling == "cls":
            vectors = hidden[:, 0, :]
        else:
            mask = features["attention_mask"][..., None]
            vectors = (hidden * mask).sum(axis=1) / mask.sum(axis=1).clip(min=1)
        lengths = np.linalg.norm(vectors, axis=1, keepdims=True).clip(min=1e-12)
        return vectors / lengths

    def prepare(self, scoped_records):
        """Use only the passed case-and-cutoff corpus. No index crosses a replay boundary."""
        records = tuple(scoped_records)
        texts = tuple(f"{row['title']}. {row['detail']}" for row in records)
        vectors = self._encode_documents(texts) if texts else None
        return records, vectors

    def rank(self, index, question, limit=10):
        records, vectors = index
        if vectors is None:
            return []
        query = self._encode([self.spec.query_prefix + question])[0]
        values = (vectors @ query).tolist()
        items = sorted(zip(values, records), key=lambda item: (-item[0], item[1]["id"]))
        return [(float(score), row["id"]) for score, row in items[:limit]]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", choices=sorted(MODELS), help="Pinned public model to download")
    cli.add_argument("--models-dir", type=Path, default=Path(".atlas/models"))
    args = cli.parse_args()
    try:
        print(setup(args.models_dir, args.model))
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        cli.exit(1, f"{exc}\n")
