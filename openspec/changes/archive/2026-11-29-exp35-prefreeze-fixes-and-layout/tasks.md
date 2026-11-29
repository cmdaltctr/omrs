# Tasks

## 1. Branch and Worktree Setup

- [x] 1.1 Create sibling feature worktree `../omrs-feat-exp35-prefreeze-fixes` branched off `v3` (`feat/exp35-prefreeze-fixes`) and verify `git rev-parse --show-toplevel` and `git branch --show-current` point to the new worktree before editing any code

## 2. Blind Relevance Audit Adjusted nDCG@10 Fix (Option 1)

- [x] 2.1 Replace fixed-IDCG `_adjusted` in `audit35.py` with exact expected binary nDCG@10 under independent `Bernoulli(p_arm)` relevance using truncated Binomial convolution capped at `10 - len(gold)` and shared query-level IDCG across all setups of a question; verify `_adjusted` stays within `[0.0, 1.0]` and gives exact `ON=1.0`, `OFF=0.80657`, `bias=+0.19343` on the 1-gold `p=0.5` case
- [x] 2.2 Update `tests/test_experiment35_audit.py` to replace the old fixed-IDCG expectation (`1.315465`) with tests verifying `[0.0, 1.0]` bounds, exact Bernoulli expectation on 1-gold and multi-gold queries, monotonicity for rank-3 hits, saturation at `len(gold) >= 10`, and `p=0` identity; verify `uv run --no-sync pytest tests/test_experiment35_audit.py -q` passes
- [x] 2.3 Update `experiments/35-full-rag-benchmark-2026-11-01/preregistration.md` §11.3 (line 263) to replace "IDCG unchanged" with the exact expected binary nDCG@10 query-level model and verify `uv run --no-sync pytest tests/test_experiment35_plan_pins.py -q` passes

## 3. Empty and Whitespace-Only Answer Skipping in Ragas and Scoring

- [x] 3.1 Update `ragas35.py` to skip paid judging when `not (text or "").strip()` while still writing the `NO_ANSWER` final row, and align `.strip()` emptiness checks in `joinscores35.py` (lines 105, 119, 185) and `judges35.py` (line 210); verify zero paid calls are issued for `""` and `"   \n"`
- [x] 3.2 Update `tests/test_experiment35_ragas.py` and add regression tests in `tests/test_experiment35_join_scores.py` and `tests/test_experiment35_correct.py` covering `""` and whitespace-only answers (confirming `not_judged` row written, correctness `0.0`, not flagged unjudged, and unscored in `correct35.py`); verify `uv run --no-sync pytest tests/test_experiment35_ragas.py tests/test_experiment35_join_scores.py tests/test_experiment35_correct.py tests/test_experiment35_judges.py -q` passes
- [x] 3.3 Update `experiments/35-full-rag-benchmark-2026-11-01/preregistration.md` §11.4 (line 278) to state that neither a checker nor the Ragas judge runs on missing or empty answers, and verify `uv run --no-sync pytest tests/test_experiment35_plan_pins.py -q` passes

## 4. Dead Code Removal and Setup Parser Deduplication

- [x] 4.1 Remove dead `claimkinds_stage` (lines 189–250) and unused `ModelCall` (line 35) from `claimkinds35.py`, remove or repoint the dead-stage tests in `tests/test_experiment35_claimkinds.py` and `tests/test_experiment35_kindgate.py`, and verify `uv run --no-sync pytest tests/test_experiment35_claimkinds.py tests/test_experiment35_claimstage.py tests/test_experiment35_kindgate.py -q` passes
- [x] 4.2 Deduplicate `Setup`, grid tuples, and `_SETUP` in `select35.py` by delegating `select35.parse_setup` to `arms.parse_setup` (translating `ArmConfigError` into `SelectionError`), and verify `uv run --no-sync pytest tests/test_experiment35_select.py tests/test_experiment35_arms.py -q` passes

## 5. Full Nested Folderisation of Experiment 35 (Option C)

- [x] 5.1 Create subpackages `harness/`, `analysis/`, `labelling/`, `prefreeze/watch/`, `prefreeze/checks/`, `prefreeze/scripts/`, and `prefreeze/tests/` (with `__init__.py` on each Python package) and `git mv` every file according to the `design.md` Decision 3 file map (including `prefreeze/ragas_stage.py` -> `harness/ragas_stage.py`, `idle_repro35.py`/`rerank_check35.py`/`rerank_scorers35.py` -> `prefreeze/checks/`, and the 3 testkits + 37 `test_*.py` -> `prefreeze/tests/`); verify only `run_arms.py` remains as a root `.py` file alongside records, docs, fixtures, and the 4 directories
- [x] 5.2 Rewrite internal imports across `run_arms.py`, `harness/`, `analysis/`, `labelling/`, `prefreeze/watch/`, and `prefreeze/checks/` to canonical subpackage imports, remove `ragas35.py`/`ragas35_judge.py`'s `prefreeze/` `sys.path` insertion, add `EXP_ROOT` bootstrap on every CLI entrypoint, and adjust every `Path(__file__).resolve().parents[k]` reference for the new nesting depth (including Exp 34/48 sibling lookups); verify zero unresolved bare sibling imports remain via `rg` and `python -c` import smoke test across every module
- [x] 5.3 Update `tests/_exp35_fixtures.py` `load(name)` to resolve short module names to their canonical dotted package path via `importlib.import_module` (no `spec_from_file_location` split-brain), add a regression test asserting `load("arms") is harness.arms` and `load("audit35") is analysis.audit35`, update `tests/test_experiment35_plan_pins.py` paths (`harness/ragas_stage.py`, `prefreeze/checks/bm25_calibration35.py`, `prefreeze/scripts/test_session_stages.txt`), and update `pyproject.toml` `testpaths` to `experiments/35-full-rag-benchmark-2026-11-01/prefreeze/tests`; verify `uv run --no-sync pytest tests/test_experiment35_*.py -q` passes
- [x] 5.4 Update `prefreeze/scripts/*.sh` (`HERE`, `PREFREEZE`, `EXP`, `REPO` path depths and nested CLI invocations), `prefreeze/scripts/*_stages.txt`, `prefreeze/scripts/TEST_SESSION_RUNBOOK.md`, and the `37` tests in `prefreeze/tests/test_*.py` to match the nested paths; verify `uv run --no-sync pytest experiments/35-full-rag-benchmark-2026-11-01/prefreeze/tests/ -q` passes with zero failures

## 6. Python-Only Ruff Hygiene and Standing Experiment Guide

- [x] 6.1 Run `uv run --no-sync ruff check --fix` and `uv run --no-sync ruff format` strictly on `.py` files under `experiments/35-full-rag-benchmark-2026-11-01/` (never on `.md`), add `# noqa: S311 - seeded resample` in `prefreeze/checks/bm25_calibration35.py` without changing its PRNG stream or statistics code, and verify `find experiments/35-full-rag-benchmark-2026-11-01 -name '*.py' -print0 | xargs -0 uv run --no-sync ruff check` and `ruff format --check` both exit 0 while `git diff experiments/35-full-rag-benchmark-2026-11-01/preregistration.md` shows `OWN_PROMPT` untouched
- [x] 6.2 Update `experiments/AGENTS.md` to add the >5-file nested subpackage rule, clarify that `experiments/` is exempt from `tests/test_file_size_ceiling.py` while keeping nested files under 500 lines for readability, and list `_lib/stats_d6.py` and `_lib/stats_cluster.py` alongside `_lib/stats.py`; verify `uv run --no-sync omrs experiments check` exits 0

## 7. Integration Verification, Tripwire, and RunPod Dry Run

- [x] 7.1 Run the full Experiment 35 fast and slow test suites (`tests/test_experiment35_*.py` and `prefreeze/tests/test_*.py`), update the pinned fast-suite executed count in `tests/test_clean_base_tripwire.py`, and verify `./scripts/local_ci.sh` passes completely with 0 failures
- [x] 7.2 Run `bash experiments/35-full-rag-benchmark-2026-11-01/prefreeze/scripts/pod_setup35.sh --dry-run` and dry-check `launch35.sh` and `pod_test_session.sh` locally, then run a quick RunPod dry run against the feature branch confirming pod setup, `run_arms.py`, and nested CLI/stage commands resolve cleanly on Linux before merging to `v3` and freezing `plan.json`

## Workflow follow-up

- Open a pull request from `feat/exp35-prefreeze-fixes` to `v3`, confirm all CI checks pass, and wait for owner approval before merging.
- After merge and verification, archive `exp35-prefreeze-fixes-and-layout` via `/opsx-archive`.
