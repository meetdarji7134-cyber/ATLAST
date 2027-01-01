"""The presentation contract is deterministic, isolated and temporal."""
import json
from pathlib import Path
import tempfile
from unittest import TestCase

from portfolio_export import FILES, export, validate
from store import CASE_ID, DEFAULT_SITE, Store

PROTECTED = {
    "build_story.py": "84379b2f17b5cda522593ad9eb5ac03c3c4fbf3e414ffa077584d4a6f91716ae",
    "story.template": "415e2c05fd926f8ab4cb09175a0f7c641d19353aeec3ff0363ce11a97dd75fdf",
    "portfolio/index.html": "a362b8ea27df8285202ccc69dcc825758d7ae84bc8a85ffa05b3479975b1b653",
}


class PortfolioContract(TestCase):
    def test_fresh_export_and_protected_sources(self):
        from hashlib import sha256
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            private = Store(base / "private.sqlite3")
            private.propose(CASE_ID, 24, DEFAULT_SITE, {"days": 14, "stock": 600, "capacity": 800},
                            "analyst", "private-proposal", "PRIVATE-RECORD-KEY-DO-NOT-EXPORT")
            first, second = (base / name for name in ("first", "second"))
            manifests = [export(item) for item in (first, second)]
            self.assertEqual(*manifests)
            for name in FILES:
                self.assertNotIn("PRIVATE-RECORD-KEY", (first / f"{name}.json").read_text())
            self.assertEqual(validate(first), manifests[0])
            with self.assertRaises(ValueError):
                export(root / "portfolio" / "data")
            for path, expected in PROTECTED.items():
                self.assertEqual(sha256((root / path).read_bytes()).hexdigest(), expected)

    def test_semantic_cutoff_check_rejects_future_record_even_if_rehashed(self):
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "fixture"
            manifest = export(out)
            examples = out / "analyst-examples.json"
            rows = json.loads(examples.read_text())
            initial = next(item for item in rows if item["case_id"] == CASE_ID and item["cutoff"].startswith("2024-04-02"))
            initial["evidence_refs"] = ["taiwan-2024/tsmc-call"]
            examples.write_text(json.dumps(rows))
            raw = examples.read_bytes()
            manifest["files"]["analyst-examples.json"] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
            (out / "manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "future evidence"):
                validate(out)
