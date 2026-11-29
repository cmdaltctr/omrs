# Proposal

## Why

An independent audit of Experiment 35 (`experiments/35-full-rag-benchmark-2026-11-01`) before freezing `plan.json` found two genuine scoring defects (blind-audit adjusted nDCG@10 exceeds `1.0` and inflates FinanceBench H3 bias by `+63%` to `>100%`; Ragas pays to judge empty answers whose scores `joinscores35.py` discards while `correct35.py` can still read them), dead legacy stage code (`claimkinds35.claimkinds_stage`), `15` Ruff lint errors and `4` unformatted `.py` files, and severe flat-directory clutter (`68` Python files dumped flat in the experiment root and `75` mixed scripts, shell files, stage plans, and tests flat inside `prefreeze/`). Fixing the defects and nesting the experiment into clear subpackages before freezing avoids post-freeze deviations and keeps every file under the 500-line readability bar without a messy flat directory.

## What Changes

- **Blind relevance audit nDCG@10 fix (Option 1):** Replace the fixed-IDCG `_adjusted` formula in `audit35.py` and `preregistration.md` §11.3 with exact expected binary nDCG@10 under independent `Bernoulli(p_arm)` relevance for arm-exclusive top-3 frame units, sharing one query-level IDCG distribution across all setups of a question so scores stay in `[0, 1]` and FinanceBench H3 bias is not inflated.
- **Empty and whitespace-only answer skipping in Ragas and scoring:** Skip paid Ragas judge calls in `ragas35.py` when `not (text or "").strip()` (still writing the `NO_ANSWER` row), align `.strip()` emptiness checks across `joinscores35.py` and `judges35.py`, and tighten `preregistration.md` §11.4 to match.
- **Dead code and small duplication cleanup:** Remove dead `claimkinds35.claimkinds_stage` (and unused `ModelCall`), remove or repoint its dead-stage unit tests, update `tests/test_clean_base_tripwire.py`, and delegate `select35.parse_setup` to `arms.parse_setup` (preserving `SelectionError`).
- **Python-only Ruff hygiene:** Fix the `15` Ruff lint errors and `4` `.py` formatting diffs in Experiment 35 (adding `# noqa: S311` on `bm25_calibration35.py` without changing its PRNG stream or math), explicitly excluding `preregistration.md` so `OWN_PROMPT` is never stripped or corrupted.
- **Full nested folderisation of Experiment 35 (Option C):** Reorganise the `93` non-test Python files, `7` shell scripts, `6` stage plans, and `37` pre-freeze tests into domain subpackages (`harness/`, `analysis/`, `labelling/`, and `prefreeze/{scripts,watch,checks,tests}/`), moving `prefreeze/ragas_stage.py` into `harness/ragas_stage.py`, keeping `run_arms.py` at the root, rewriting internal imports to canonical subpackage imports, updating `tests/_exp35_fixtures.py`, `tests/test_experiment35_plan_pins.py`, `pyproject.toml` `testpaths`, and RunPod shell/stage scripts, and validating with a pod dry run.
- **Standing experiment layout rule:** Update `experiments/AGENTS.md` to require nested subpackages once an experiment grows beyond 5 Python files and to document `_lib/stats_d6.py` and `_lib/stats_cluster.py` alongside `_lib/stats.py`.

## Capabilities

### New Capabilities
- `benchmark-blind-audit-scoring`: Defines exact expected binary nDCG@10 calculation for blind relevance bias audits (shared query-level IDCG, `[0, 1]` bounds, monotonicity) and consistent empty/whitespace-only answer handling across Ragas, scoring joins, and claim judges.
- `experiment-module-layout`: Defines nested subpackage organisation for multi-file experiments (`harness/`, `analysis/`, `labelling/`, `prefreeze/{scripts,watch,checks,tests}/`), canonical package imports, isolated pre-freeze tests and testkits, `.py`-only Ruff hygiene preserving Markdown prompt fidelity, and RunPod dry-run path verification.

### Modified Capabilities
<!-- No existing main spec requirements under openspec/specs/ are modified. -->

## Impact

- **Experiment 35 code and docs:** `experiments/35-full-rag-benchmark-2026-11-01/` (all `93` non-test `.py` files, `7` `.sh` scripts, `6` `*_stages.txt` files, `37` `prefreeze/test_*.py` files, `preregistration.md` §11.3 and §11.4, and `plan.json` / `protocol.md` path notes where applicable).
- **Tests and configuration:** `tests/_exp35_fixtures.py`, `tests/test_experiment35_audit.py`, `tests/test_experiment35_ragas.py`, `tests/test_experiment35_claimkinds.py`, `tests/test_experiment35_kindgate.py`, `tests/test_experiment35_plan_pins.py`, `tests/test_clean_base_tripwire.py`, `pyproject.toml` (`testpaths`), and `experiments/AGENTS.md`.
- **Production OMRS library (`src/omrs/`):** Unchanged.
- **External dependencies:** None.
- **Verification:** Full Experiment 35 unit suite (`tests/test_experiment35_*.py` and `prefreeze/tests/test_*.py`), `./scripts/local_ci.sh`, `omrs experiments check`, and a quick RunPod dry run of the updated pod scripts and stage commands before tagging the freeze commit.
