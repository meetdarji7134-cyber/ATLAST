# ATLAS V3 Analyst evaluation

The World Analyst works against the public evidence admitted at the current replay cutoff. Lexical retrieval and structured analytical handlers are enabled by default. When a request changes a scenario, the analyst exposes the bounded numerical interpretation as an editable preview. Applying that preview to a calculation and authorizing a decision are separate application actions. The analyst has no decision-write path.

## Frozen V2 regression suite

The same 100 questions were run against the V2 archive and V3. All four original fixture SHA-256 digests stayed unchanged. The V3 results are regression reruns after the known failures informed development.

| Criteria | V2 baseline | V3 |
|---|---:|---:|
| Evidence status, required terms, references and applicable cutoff | 73 / 76 | 76 / 76 |
| Required evidence abstentions | 34 / 34 | 34 / 34 |
| Independently labeled cutoff checks | 6 / 6 | 6 / 6 |
| Detected out-of-cutoff citations | 0 | 0 |
| Typed simulation outcomes | 24 / 24 | 24 / 24 |
| Typed numerical fields | 90 / 90 | 90 / 90 |
| Natural-language simulation outcomes | 12 / 24 | 22 / 24 (91.67%) |
| Natural-language full input map, including unspecified defaults | 9 / 24 | 13 / 24 |

The three original evidence misses now cite the March Chile system operator submission, the Suez insurer's grounding-to-refloat interval at its availability boundary, and the initial Panama Canal January slot plan before it was superseded. The attribution handlers require visible source text for the submission and visible typed measurements for the duration or forecast. Pre-publication records cannot meet those criteria.

The exact shelter-budget request preserves all three supplied values, including an incremental budget of zero. It reports 55 unmet shelter places as a model result. Two frozen scenario outcomes still differ because the prose omits the initial port queue or independent energy recharge. The analyst exposes the numerical defaults used for those unstated fields. The existing-configuration handler separately marks zero new spending as derived when a request explicitly restricts the answer to the already stated setup.

## Independent input challenge

A separate team member wrote and froze 20 prompts without editing the parser. They cover six models, numbers written as words, exact conversions, a relative change against a previous turn, conflicting values, nonconvertible units, and negatives outside the model bounds. The file SHA-256 is `c1c2afb3e6b55e9edfd87402cab36e13244adfcfa017d4da2a43fbac2c4d0c8b`.

| Criteria | First run | After fixes |
|---|---:|---:|
| Exact explicit maps on answerable questions | 11 / 14 | 14 / 14 |
| Individual explicit input values | 33 / 43 | 43 / 43 |
| Exact scored provenance maps | 10 / 14 | 14 / 14 |
| Required abstentions | 6 / 6 | 6 / 6 |
| Recognized values silently changed between parser and calculator | 0 | 0 |

The first-run misses exposed overlapping duration aliases, a shelter capacity paraphrase, a cargo trip paraphrase, and a follow-up that lost its previous capacity. The after-fix run uses the same authored labels. The explicit metric compares only user-provided values, including exact unit conversions. The separate provenance metric checks derived and prior values where the label includes those fields. A recognized value is an override failure only when it changes between parser output and the calculator input. Unsupported or missed values are covered by exact-map and abstention scoring.

## Retrieval comparison

Measured on Apple M5 with 16 GiB unified memory, macOS 27.2.1 and arm64 CPython 3.14.0. Each mode ran in a fresh process against the same fixture sets. Ranking metrics use the 44 public questions with labeled source IDs. Recall is the fraction of annotated sources returned. MRR uses the first labeled source in the top ten. Retrieval latency includes both applied embedding-cache hits and new context builds. RSS is the evaluator's peak process resident set.

| Mode | Recall@1 | Recall@5 | Recall@10 | MRR@10 | Retrieval p50 | Retrieval p95 | Peak RSS |
|---|---:|---:|---:|---:|---:|---:|---:|
| Lexical BM25 | 36.36% | 97.73% | 97.73% | 0.6909 | 0.36 ms | 0.42 ms | 41.62 MiB |
| MiniLM INT8 | 34.85% | 89.77% | 96.59% | 0.6623 | 1.65 ms | 111.64 ms | 315.69 MiB |
| Lexical + MiniLM | 35.98% | 96.59% | 97.73% | 0.6814 | 1.77 ms | 95.30 ms | 325.61 MiB |
| BGE small FP32 | 37.12% | 92.05% | 96.59% | 0.6847 | 5.52 ms | 286.77 ms | 406.44 MiB |
| Lexical + BGE | 35.98% | 96.59% | 97.73% | 0.6864 | 5.41 ms | 289.10 ms | 396.47 MiB |

All five modes achieved the same final evidence and scenario results. Lexical ranking led this workload on Recall@5 and MRR, while BGE led Recall@1. The lexical route has the smallest measured latency and memory use. The 73.75% annotation-based citation precision proxy uses only the sources named by reference authors. Additional cited context is outside that numerator. The packaged evaluator records case-level outputs and checks that every cited record was visible in the measured replay. This fixture is too small to infer production answer accuracy or ranking behavior on unrelated documents.

## Experimental local instruction model

The 335,450,584-byte Apache-2.0 quantized [Qwen3-0.6B-4bit](https://huggingface.co/mlx-community/Qwen3-0.6B-4bit) was tested outside the server on the same M5. It ran locally through [MLX LM](https://github.com/ml-explore/mlx-lm), with verified weight bytes, a 150-token limit, no sampling, no model repository Python, and no user data. Peak process RSS was 667 MiB, and MLX reported 793.85 MiB peak allocations. The two unified-memory figures use different measurement scopes. Model load took 315.84 ms. Median first text was 44.73 ms, median total response was 362.23 ms, p95 total response was 460.33 ms, and median generation was 214.62 tokens per second across 44 requests.

Zero of 44 responses passed as raw JSON with the exact schema. After stripping at most one complete JSON code fence, 34 of 44 passed deterministic key, type and range checks. The model reproduced 11 of 24 frozen scenario outcomes and 8 of 24 full input maps. Four of 20 independent questions met the status and new-input-map criteria. It filled omitted fields in some responses and mislabeled inputs in others. The measured results support retaining the deterministic parser. The experimental model is absent from the server workflow and release archives.

[SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct) provides smaller Apache-licensed generation and [GLiNER small](https://huggingface.co/urchade/gliner_small-v2.1) provides prompted entity spans. The cards support evaluating them for optional explanation or entity discovery. These two candidates were researched without downloading weights or measuring accuracy. Entity discovery would still require admitted IDs and evidence after extraction.

## Response contract

A resolved scenario preview includes `calculation.interpretation` with `model_id`, `event_id`, `status`, `requires_confirmation` and `fields`. Each field carries its name, label, model unit, typed value, provenance and the source phrase where applicable. Provenance values are `explicit`, `derived`, `prior`, `exercise-default` and `model-default`. Base values persist only across contextual turns with the same selected model, scope and effective cutoff. Reopening a scenario can send validated values to the existing calculator with the analyst's preview. Unresolved values use an abstained status and `interpretation.status=clarification-required`.

## Reproduce

Run the local lexical evaluator, with or without the independent fixture.

```sh
python3 -B -m scripts.evaluate_world_analyst --backend lexical \
  --input-challenge fixtures/eval_world_inputs_v3.json --output /tmp/atlas-v3-evaluation.json
```

The optional ranker experiment uses `requirements-ai-macos-arm64.lock` and the verified local MiniLM or BGE directories expected by `semantic_retrieval.py`. Select `minilm`, `bge`, `hybrid-minilm` or `hybrid-bge` and pass `--models-dir /path/to/local-models`. Run the offline production fallback with no model flags.

The optional MLX experiment uses `requirements-mlx-experiment.lock` on the measured macOS/arm64 runtime. Supply a local directory downloaded at model revision `73e3e38d981303bc594367cd910ea6eb48349da8`. The benchmark verifies the pinned weight SHA-256 before loading.

```sh
python3 -B -m scripts.evaluate_world_instruction --model-dir /path/to/pinned-qwen \
  --input-challenge fixtures/eval_world_inputs_v3.json --output /tmp/atlas-v3-instruction.json
```

[Lexical results](../../evaluation/world-analyst-lexical-v3.json) · [MiniLM](../../evaluation/world-analyst-minilm-v3.json) · [MiniLM hybrid](../../evaluation/world-analyst-hybrid-minilm-v3.json) · [BGE](../../evaluation/world-analyst-bge-v3.json) · [BGE hybrid](../../evaluation/world-analyst-hybrid-bge-v3.json) · [MLX results](../../evaluation/world-instruction-qwen3-06b-4bit-v3.json)
