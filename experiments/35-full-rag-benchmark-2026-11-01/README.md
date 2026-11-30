# Experiment 35: Full-Document Local RAG Benchmark

Experiment 35 measures how four retrieval choices in OMRS affect retrieval quality, groundedness, and answer correctness across real document benchmarks. The choices are:

- **Embedding model size:** Qwen3-Embedding `0.6B`, `4B`, `8B` (GGUF Q8_0 on `llama.cpp`)
- **Chunk size:** `512`, `1,024`, `2,048` Qwen3 tokens
- **Reranker:** `off`, Qwen3-Reranker `0.6B`, `4B`, `8B`
- **Hybrid sparse fusion:** `off` compared with BM25 (`on`, RRF `k=60`)

The core datasets are FinanceBench (150 questions, 84 SEC PDFs), FreshStack LangChain (203 queries, 49,514 corpus documents), and BioASQ (`rag-mini-bioasq`, 707 questions, 40,181 passages). The exploratory dataset is Legal RAG Bench (100 questions, 4,876 passages).

## Key Documents

| File | Purpose |
| --- | --- |
| `preregistration.md` | Governing study specification (hypotheses, metrics, splits, gates, pins, budget) |
| `plan.json` | Machine-readable pins, runtime hashes, seeds, gates, and amendments |
| `protocol.md` | Working history, dated pre-freeze notes, and calibration records |
| `experiment.json` | Experiment registry metadata (`omrs experiments check`) |
| `report.md` | Results report (filled after the main run) |
| `halves.json` | Registered Half A / Half B split for every dataset |
| `classify-examples.json` | Pinned few-shot examples for the claim-kind classifier |

## Folder Layout

```text
experiments/35-full-rag-benchmark-2026-11-01/
├── run_arms.py          Main CLI entrypoint for ingest, seal, search, answer, judge, Ragas, and claim-kinds
├── harness/             Runtime execution modules (datasets, arms, search, answer, judges, Ragas, OSF, release)
├── analysis/            Scoring, statistics, bootstrap, blind audit, tables, and cell selection
├── labelling/           Human labelling guidelines, pages, refusal gate, faithfulness pool, correctness gate
├── guidelines/          Committed human labelling guidelines (4 sets)
├── examples/            Small public CC BY 2.5 example pack with reading guide (`examples/README.md`)
└── prefreeze/
    ├── scripts/         Pod setup, launch, stage lists, off-site R2 copy, and `TEST_SESSION_RUNBOOK.md`
    ├── watch/           Mac-side watcher (`mac_watch35.py`) and pod request builder (`create_pod35.py`)
    ├── checks/          Pre-freeze checks (BM25 calibration, reranker rank check, AggreFact, verify)
    └── tests/           Pre-freeze script and watcher tests (collected by pytest)
```

## Common Commands

Run these commands from the repository root, unless a comment says otherwise.

```bash
# Check experiment metadata and pins
uv run --no-sync omrs experiments check
uv run --no-sync pytest tests/test_experiment35_plan_pins.py -q

# Run all Experiment 35 tests (harness + pre-freeze)
uv run --no-sync pytest tests/test_experiment35_*.py experiments/35-full-rag-benchmark-2026-11-01/prefreeze/tests/ -q

# Check the shareable example pack (exit 0 = clean)
uv run --no-sync python experiments/_lib/release_check.py \
  experiments/35-full-rag-benchmark-2026-11-01/examples \
  --corpus <path-to-corpus-text-dir>

# Dry-check the RunPod launcher from this experiment folder
cd experiments/35-full-rag-benchmark-2026-11-01
uv run --no-sync python prefreeze/watch/create_pod35.py
uv run --no-sync python prefreeze/watch/mac_watch35.py \
  --pod-id DRYRUN --commit "$(git rev-parse HEAD)" \
  --examples classify-examples.json \
  --stages freeze_rerun_stages.txt --dry-run
```

## Data and Outputs

Large corpora, model weights, pod tarballs, and experiment outputs are kept outside Git under `~/Development/DATA/omrs/experiments/35-full-rag-benchmark-2026-11-01/` (indexed with SHA-256 checksums in `~/Development/DATA/omrs/DATA_LOCATIONS.md`). Never commit corpus text, `.env` files, or personal paths.
