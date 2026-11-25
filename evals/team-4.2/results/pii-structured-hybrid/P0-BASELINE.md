# P0 baseline evidence

Status: **PASS**. P0 only; no runtime changes or activation. Captured the current working files, including preexisting uncommitted/untracked Python files, rather than assuming HEAD represents the deployed baseline.

`p0-baseline.json` contains hashes, package versions, allowlisted PII settings and aggregate counts. `p0_audit.py` reproduces the capture into fresh outputs and intentionally refuses to overwrite existing evidence. Its SHA-256 is available from the filesystem; the frozen JSON SHA-256 is `bb6c2c30b71fc3e801b73575832d5581b626c27d47e7f1404a62f83589b2917e`.

## Verified identities

| Artifact | SHA-256 / revision |
|---|---|
| Frozen v2 JSONL | `1fe9cd32b319b3a1a047f3b97f755b5ced8e6ff681d3d7214845556e1328314e` |
| Frozen v2 manifest | `b4dfe6e86258acceb6a0eaa9c1489754e93ee2a30de57e96d69e8e19203c7127` |
| V2 generator | `271fa2fd0d0022d333e76a62d4d2674c50a0f660aed3cae38f4adf40a2fda5f2` |
| BigMed revision | `f253fd932f0508be1eac3d1323e41bc3efe2ef70` |
| BigMed weights | `8ac3d4c22144c9de5eda6258241f698c11a73c6a7d5ee0378863055f6db4513c` |
| Baseline hybrid/legal fingerprint | `85e76993670958be13aefbc42187391e3f2714634bbe835438ea52225f1e1e5d` |

All nine model manifest entries were verified against disk with the existing production verifier, including config, tokenizer and weights. The checkpoint exposes the pinned identity; P0 does not run checkpoint inference.

Dataset validation confirmed 1,956 rows: 978 dev and 978 test. The test split retains 1,194 raw gold spans across 54 labels, 703 canonical legal application gold spans and 395 legal-preserved spans. Raw-label and canonical application counts remain distinct.

The prior `pii-benchmark-v2/bigmed-hybrid-legal/report.json` has SHA-256 `16556e3e728358bf68077bc858f9e04499aa61a5a28e6437ce89e213c36e9e63`. Its application P/R/F1 are 41.46% / 31.44% / 35.76%, full coverage 35.28%, with 3 of 395 preserved spans masked. Its raw54 F1 is 25.00%. These are existing results, not a new P0 benchmark.

## Snapshot and immutability

Local read-only snapshot: `.test-tmp/pii-a-baseline/` containing 302 explicitly scoped files: Python files in `app/team-4.2/src`, `app/team-4.2/tests`, `evals/team-4.2/runners`, plus `app/team-4.2/pyproject.toml` and `app/team-4.2/scripts/provision_pii_model.py`. It excludes `.env`, corpus, models, venv and non-Python fixtures. No raw source or test fixtures were copied into this evidence directory.

Before/after hashes matched for all scoped source files, frozen PII datasets, 60 live files in `app/team-4.2/data` and `data/team-4.2`, and the `.env` file. Live filenames are represented by opaque path hashes; `.env` is represented by digest and byte count only. No git reset, clean, staging or commit occurred.

Serving settings were captured only from PIIConfig-defined fields: hybrid, CUDA float16, legal, threshold 0.5, max_tokens 256, overlap 64, queue timeout 1 second, max_chars 200,000, cpu_threads 4, inference timeout 30 seconds. No serving settings were changed. Package metadata includes torch 2.10.0, transformers 4.57.6, tokenizers 0.22.2, safetensors 0.7.0 and pytest 9.1.1. Separate read-only runtime inspection reports torch `2.10.0+cu128`, CUDA build 12.8, CUDA available.

## Validation

The following command completed with **50 passed**, exit 0, no skips reported:

```powershell
& 'F:/RAG_AI20k/.test-tmp/pii-venv/Scripts/python.exe' -m pytest app/team-4.2/tests/test_pii_model.py app/team-4.2/tests/test_pii_eval.py app/team-4.2/tests/test_pii_benchmark_v2.py --import-mode=importlib --basetemp=.test-tmp/pii-a-p0 -o cache_dir=.test-tmp/pii-a-cache -q
```

The child process received `PYTHONPATH=F:/RAG_AI20k/app/team-4.2/src`, `PII_BACKEND=regex`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and `PYTHONDONTWRITEBYTECODE=1`. Parent/serving environment remained unchanged. Raw pytest output was held in memory and discarded; evidence retains only safe counts and its digest, avoiding accidental fixture disclosure in failures.

Self-review: evidence contains hashes, code, counts and allowlisted configuration; no input texts, entity values, credentials or raw `.env`. Snapshot hashes match the audited working baseline. P0 establishes unit/regression reproducibility only; it does not establish quality targets, real GPU masking behavior, latency/SLO, independent holdout acceptance or production readiness. V2 remains exposed synthetic regression.
