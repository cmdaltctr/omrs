# Design

## Context

See `proposal.md` for motivation. Experiment 35 (`experiments/35-full-rag-benchmark-2026-11-01/`) is still unfrozen (`plan.json` has `frozen: []`), so mathematical corrections to `preregistration.md` and structural layout improvements can land cleanly before the freeze commit.

Key constraints discovered during the pre-proposal audit:
- The experiment folder name starts with digits (`35-full-rag-benchmark-2026-11-01`), so Python cannot import it as a dotted subpackage of `experiments`. Subpackages (`harness`, `analysis`, `labelling`, `prefreeze.watch`, `prefreeze.checks`) must live directly under `EXP_ROOT` with `EXP_ROOT` on `sys.path`.
- `plan.json` hashes prompt texts (not source file paths) for `closedbook35.py` (`OWN_PROMPT`) and `ragas_stage.py`, plus dataset/corpus/model hashes. None of the 7 Ruff-flagged `.py` files are SHA-256 pinned in `plan.json`.
- `tests/test_clean_base_tripwire.py` pins the exact fast-suite test count, which includes `prefreeze/` tests wired via `pyproject.toml` `testpaths`.
- `prefreeze/bm25_calibration35.py` already ran on 2026-11-24 and its outputs are recorded in `DATA/`; its PRNG sequence and statistics logic must remain unchanged.
- `mde35.py` is cited in `plan.json` (Amendment A17) and `preregistration.md` §10 as provenance for the static sensitivity table and must remain intact inside `analysis/`.
- Cross-experiment `sys.path` imports to frozen Experiments 34 and 48 (`live35.py`, `idle_repro35.py`, `rerank_scorers35.py`, `labelpage_assets35.py`, `measure_live.py`, `run_aggrefact.py`, `pod_prefreeze.sh`) must continue resolving `../48-pipeline-sweep-llamacpp-2026-11-01` and `../34-worker-sample-review-2026-09-19` relative to `EXP_ROOT` (`Path(__file__).resolve().parents[...]` adjusted for nesting depth).

## Goals / Non-Goals

**Goals:**
- Replace the buggy fixed-IDCG blind audit formula with exact expected binary nDCG@10 (Option 1) in both `audit35.py` and `preregistration.md` §11.3.
- Stop paid Ragas judging on empty or whitespace-only answers and align emptiness checks across `ragas35.py`, `joinscores35.py`, `judges35.py`, and `preregistration.md` §11.4.
- Remove dead `claimkinds35.claimkinds_stage` and deduplicate `select35.parse_setup` onto `harness.arms.parse_setup`.
- Make all Experiment 35 `.py` files pass direct Ruff check and format without touching `preregistration.md`.
- Organise all `93` non-test `.py` files, `7` `.sh` scripts, `6` stage plans, and `37` pre-freeze tests into clean subpackages so the experiment root holds only metadata, docs, fixtures, `run_arms.py`, and 4 domain directories, with every module kept readable under 500 lines.
- Verify the full reorganised layout locally (`pytest`, `./scripts/local_ci.sh`, `omrs experiments check`) and with a quick RunPod dry run before freezing.

**Non-Goals:**
- Merging pass-through modules (`cells35`, `verdicts35`, `faithpool35`, `claimcontext35`, `gateref35`, or the 9 `watch_*` modules) into larger >500-line files; the 500-line readability bar is preserved via nesting.
- Refactoring cross-experiment `sys.path` imports from frozen Experiments 34 or 48 into `experiments/_lib/` (deferred to post-run hygiene so frozen sibling folders and router behaviour stay untouched).
- Changing `bm25_calibration35.py` statistics or PRNG stream, or removing `mde35.py` provenance code.
- Modifying `unjudged35.py` (scored `1 × 2 = 2`, unreachable in Exp 35).
- Modifying `src/omrs/` production code.

## Decisions

### Decision 1: Blind relevance audit Option 1 — exact expected binary nDCG@10

For a fixed question $q$, let $R = |\text{gold}_q|$, $U_{\text{on}}(q) = \{u : (q, u) \in \text{frame}[\text{hon\_only}],\, u \notin \text{gold}_q\}$ with size $n_{\text{on}}$ and audited share $p_{\text{on}}$, and $U_{\text{off}}(q) = \{u : (q, u) \in \text{frame}[\text{hoff\_only}],\, u \notin \text{gold}_q\}$ with size $n_{\text{off}}$ and audited share $p_{\text{off}}$. Note that $\text{gold}_q$, $U_{\text{on}}(q)$, and $U_{\text{off}}(q)$ are pairwise disjoint by construction of `audit35.frames`.

Under independent binary relevance ($\text{rel}(u) \sim \text{Bernoulli}(p_{\text{arm}})$ for $u \in U_{\text{arm}}(q)$), the count of newly relevant units is $B = B_{\text{on}} + B_{\text{off}}$ where $B_{\text{on}} \sim \text{Bin}(n_{\text{on}}, p_{\text{on}})$ and $B_{\text{off}} \sim \text{Bin}(n_{\text{off}}, p_{\text{off}})$. Define $\text{IDCG}(k) = \sum_{r=1}^{\min(k, 10)} 1 / \log_2(r + 1)$ and $D_0 = \text{ndcg}_{s,q} \cdot \text{IDCG}(R)$ (with $D_0 = 0$ if $R = 0$).

For any setup $s$ in arm $a \in \{\text{hon\_only}, \text{hoff\_only}\}$ whose top-3 ranking contains arm-exclusive unjudged units at ranks $r_1, \dots, r_m$ ($m \le 3$), by linearity of expectation:

$$\mathbb{E}[\text{nDCG}_{s,q}@10] = D_0 \cdot \mathbb{E}\!\left[\frac{1}{\text{IDCG}(R + B)}\right] + \sum_{j=1}^{m} \frac{p_a}{\log_2(r_j + 1)} \cdot \mathbb{E}\!\left[\frac{1}{\text{IDCG}(R + 1 + B_{-j})}\right]$$

where $B_{-j}$ omits one $\text{Bernoulli}(p_a)$ trial from $B$ (replacing $n_a$ with $n_a - 1$), and $0 / \text{IDCG}(0) = 0$.

- **Computation:** Exact discrete convolution of two Binomial PMFs capped at $K = \max(0, 10 - R)$ (all outcomes with $R + b \ge 10$ collapse into the $k = 10$ bucket because $\text{IDCG}(k) = \text{IDCG}(10)$ for all $k \ge 10$). Takes ~15 lines of pure Python with zero Monte Carlo noise and $O(n_{\text{on}} + n_{\text{off}})$ work per query.
- **Alternatives considered:**
  - *Query-level fractional-gain IDCG (Option 2):* Simpler to state, but introduces Jensen bias ($\approx +0.2398$ vs exact $+0.1934$ on a 1-gold, $p=0.5$ case). Rejected in favour of exact Option 1 per owner choice.
  - *Per-setup IDCG:* Can penalise a setup for finding a relevant hit at rank 3. Rejected.
  - *Clamping at 1.0:* Erases real bias whenever the base rank-1 hit is gold. Rejected.

### Decision 2: Whitespace-consistent empty-answer skipping

- `harness/ragas35.py`: change `if text is None:` to `if not (text or "").strip():`, writing the standard `NO_ANSWER` final row with `calls=[]` and `metrics={}` so `join35.py` row counts stay intact and `correct35.py` receives `None` (unscored) instead of a discarded Ragas float.
- `analysis/joinscores35.py` (`L105`, `L119`, `L185`) and `harness/judges35.py` (`L210`): check `not (answer.get("answer") or "").strip()` so whitespace-only replies from `closedbook35.py` match `ragas35.py`.
- `preregistration.md` §11.4 (`L278`): tighten wording from *"A checker does not judge either, and the Ragas score of an empty answer is not used"* to *"Neither a checker nor the Ragas judge runs on either"*.

### Decision 3: Complete nested folder map for Experiment 35 (Option C)

Every one of the `93` non-test `.py` files, `7` `.sh` scripts, `6` stage plans, and `37` `prefreeze/` tests is mapped below:

| Destination | Count | Files |
| --- | ---: | --- |
| **Root** | `1` `.py` + records/docs | `run_arms.py`, `experiment.json`, `plan.json`, `protocol.md`, `preregistration.md`, `report.md`, `classify-examples.json`, `halves.json`, `guidelines/` |
| **`harness/`** | `27` `.py` + `__init__.py` | `answers35.py`, `arms.py`, `budget35.py`, `claimkinds35.py`, `claimstage35.py`, `cli35.py`, `closedbook35.py`, `context35.py`, `datasets35.py`, `determinism35.py`, `judges35.py`, `live35.py`, `oracle35.py`, `osf35.py`, `outputs35.py`, `prepare35.py`, `ragas35.py`, `ragas35_judge.py`, `ragas_stage.py` *(moved from `prefreeze/`)*, `rebuild35.py`, `release35.py`, `search35.py`, `segments35.py`, `split35.py`, `stagekit35.py`, `stages35.py`, `zai35.py` |
| **`analysis/`** | `25` `.py` + `__init__.py` | `alpha_runner35.py`, `alphandcg35.py`, `analyse35.py`, `audit35.py`, `bootstrap35.py`, `bounds35.py`, `cells35.py`, `contamination35.py`, `crosstable35.py`, `differential35.py`, `factorial35.py`, `hostedusage35.py`, `join35.py`, `joinscores35.py`, `lengthcheck35.py`, `mde35.py`, `pooled35.py`, `reportextra35.py`, `reporttables35.py`, `score35.py`, `scoring35.py`, `searchcost35.py`, `select35.py`, `unjudged35.py`, `verdicts35.py` |
| **`labelling/`** | `13` `.py` + `__init__.py` | `claimcontext35.py`, `correct35.py`, `faithpool35.py`, `gateref35.py`, `guidelines35.py`, `kindgate35.py`, `labelaids35.py`, `labelpage35.py`, `labelpage_assets35.py`, `labelrender35.py`, `labels35.py`, `refusalreport35.py`, `refusals35.py` |
| **`prefreeze/watch/`** | `11` `.py` + `__init__.py` | `create_pod35.py`, `mac_watch35.py`, `runpod_ssh35.py`, `watch_inputs35.py`, `watch_modes35.py`, `watch_offsite35.py`, `watch_pod35.py`, `watch_podstop35.py`, `watch_stages35.py`, `watch_stop35.py`, `watch_zai35.py` |
| **`prefreeze/checks/`** | `13` `.py` + `2` `.json` + `__init__.py` | `aggrefact_lib.py`, `bm25_calibration35.py`, `idle_repro35.py` *(moved from root)*, `kinds_recheck35.py`, `measure_answers.py`, `measure_lib.py`, `measure_live.py`, `rerank_check35.py` *(moved from root)*, `rerank_scorers35.py` *(moved from root)*, `run_aggrefact.py`, `run_glm_chat.py`, `score_aggrefact.py`, `verify35.py`, `fs_chunks_c1024_expected.json`, `rerank_candidates.json` |
| **`prefreeze/scripts/`** | `7` `.sh` + `6` `.txt` + `1` `.md` | `keep_hold35.sh`, `launch35.sh`, `offsite35.sh`, `pod_prefreeze.sh`, `pod_setup35.sh`, `pod_test_session.sh`, `stage_pack35.sh`, `freeze_check_stages.txt`, `freeze_layout_stages.txt`, `freeze_rerun_stages.txt`, `p2_session_stages.txt`, `test_session_stages.txt`, `verify_session_stages.txt`, `TEST_SESSION_RUNBOOK.md` |
| **`prefreeze/tests/`** | `37` `test_*.py` + `3` testkits | All `37` `test_*.py` files plus `_timeout_shim.py`, `aggrefact_testkit.py`, `r2_testkit35.py` |

*(Total non-test `.py`: `1 + 27 + 25 + 13 + 11 + 13 + 3 testkits = 93`. Zero orphan files.)*

### Decision 4: Canonical package imports and anti-split-brain test loading

- **Inside Experiment 35 code:** Every cross-module import uses its canonical package path (`from harness import arms, outputs35`, `from analysis import cells35, factorial35`, `from labelling import faithpool35`, `from prefreeze.watch import watch_pod35`, `from prefreeze.checks import aggrefact_lib`). Moving `prefreeze/ragas_stage.py` into `harness/ragas_stage.py` deletes the `sys.path` reach from `ragas35.py` into `prefreeze/`.
- **CLI bootstrap:** Every runnable script (any file with `if __name__ == "__main__":`) ensures `EXP_ROOT` (and repo root `REPO_ROOT`, 2 levels above `EXP_ROOT`) is on `sys.path` before importing subpackages, so `uv run --no-sync python harness/prepare35.py ...` or `uv run --no-sync python prefreeze/watch/mac_watch35.py ...` works regardless of current working directory or `PYTHONPATH`.
- **Relative path depth (`__file__`):** Moving a file one or two levels deeper shifts `Path(__file__).resolve().parents[k]`! A single helper or constant in `harness/paths35.py` (or consistent `EXP_ROOT = Path(__file__).resolve().parents[1]` for `harness/`, `analysis/`, `labelling/` and `parents[2]` for `prefreeze/watch/`, `prefreeze/checks/`) prevents silent off-by-one parent bugs when resolving `plan.json`, `classify-examples.json`, `guidelines/`, `../48-pipeline-sweep-llamacpp-2026-11-01`, and `../34-worker-sample-review-2026-09-19`.
- **Single module object in tests (`tests/_exp35_fixtures.py`):** Update `load(name)` to map short names (`"arms"`, `"audit35"`, `"refusals35"`, etc.) to their canonical dotted package path (`"harness.arms"`, `"analysis.audit35"`, `"labelling.refusals35"`, etc.), ensure `ROOT` and `FOLDER` are on `sys.path`, and call `importlib.import_module(dotted)`. Because runtime modules import the exact same dotted names, `sys.modules["harness.arms"]` is the single shared module object; existing `monkeypatch.setattr(arms, ...)` calls across all `81` `tests/test_experiment35_*.py` files keep working with zero double-import split-brain bugs.
- **Deduplicating `select35.parse_setup`:** `analysis/select35.py` imports `Setup`, `EMBEDDERS`, `CHUNKS`, `RERANKERS`, `HYBRIDS`, and `ArmConfigError` from `harness.arms` and delegates `parse_setup(name)` to `arms.parse_setup(name)`, catching `ArmConfigError` and raising `SelectionError`.

### Decision 5: Shell script and stage plan path updates

- Moving `prefreeze/*.sh` into `prefreeze/scripts/` shifts relative roots by one directory:
  - `HERE="$(cd "$(dirname "$0")" && pwd)"` -> `prefreeze/scripts`
  - `PREFREEZE="$(cd "$HERE/.." && pwd)"` -> `prefreeze`
  - `EXP="$(cd "$HERE/../.." && pwd)"` -> `35-full-rag-benchmark-2026-11-01`
  - `REPO="$(cd "$EXP/../.." && pwd)"` -> repository root
- Update every CLI invocation inside `prefreeze/scripts/*.sh` and `prefreeze/scripts/*_stages.txt` (e.g. `prepare35.py` -> `harness/prepare35.py`, `context35.py` -> `harness/context35.py`, `refusals35.py` -> `labelling/refusals35.py`, `rerank_check35.py` -> `prefreeze/checks/rerank_check35.py`, `prefreeze/verify35.py` -> `prefreeze/checks/verify35.py`, `measure_answers.py` -> `prefreeze/checks/measure_answers.py`, `mac_watch35.py` -> `prefreeze/watch/mac_watch35.py`; `run_arms.py` stays at `$EXP/run_arms.py`).
- Update `pyproject.toml` `testpaths` from `"experiments/35-full-rag-benchmark-2026-11-01/prefreeze"` to `"experiments/35-full-rag-benchmark-2026-11-01/prefreeze/tests"`.

## Risks / Trade-offs

- **[Risk] Silent `Path(__file__).parents[k]` off-by-one after moving modules 1–2 levels deeper** → Mitigation: Audit every `__file__` occurrence across all `93` `.py` files and `7` `.sh` scripts with `rg`, fix every parent depth, and verify via the full 1,814-test suite plus `test_experiment35_plan_pins.py`.
- **[Risk] Double-module split-brain in tests when both `load("foo")` and `from harness import foo` run** → Mitigation: `load()` resolves canonical dotted names via `importlib.import_module` only (never `spec_from_file_location` under a bare short name); add a dedicated regression test asserting `load("arms") is harness.arms`.
- **[Risk] Broken script or stage command on RunPod due to moved `.sh` or `.py` paths** → Mitigation: All `37` `prefreeze/tests/test_*.py` script tests must pass locally, followed by a quick RunPod dry run (`pod_setup35.sh --dry-run`, `launch35.sh` dry check, and `freeze_layout_stages.txt` / smoke check) before tagging the freeze commit.
- **[Risk] `ruff format` accidentally touching `preregistration.md` and stripping trailing space in `OWN_PROMPT`** → Mitigation: Run Ruff exclusively on `.py` files (`find ... -name '*.py'`) and add an assertion or diff check confirming `preregistration.md` keeps `OWN_PROMPT` byte-for-byte equal to `closedbook35.py`.
- **[Risk] `tests/test_clean_base_tripwire.py` count mismatch after removing dead `claimkinds_stage` tests and adding new audit/empty-answer/layout tests** → Mitigation: Re-run the full fast suite with JUnit output and update the pinned count in `tests/test_clean_base_tripwire.py` as the final test step before `./scripts/local_ci.sh`.

## Migration Plan

1. Create sibling feature worktree `../omrs-feat-exp35-prefreeze-fixes` off `v3` at implementation start.
2. Apply behavioural fixes first (Bug #3 Option 1, Bug #2, dead `claimkinds_stage`, `select35.parse_setup` delegation) and verify all tests pass before moving files.
3. Move files into the nested subpackages with `git mv`, rewrite imports and `__file__` depths, update `tests/_exp35_fixtures.py`, `tests/test_experiment35_plan_pins.py`, `pyproject.toml`, and `prefreeze/scripts/*`.
4. Run Ruff check/format on `.py` files only (never `.md`), verify `OWN_PROMPT` pin, update `experiments/AGENTS.md`, update `tests/test_clean_base_tripwire.py`, and run `./scripts/local_ci.sh` plus `omrs experiments check`.
5. Run a quick RunPod dry run against the branch to confirm pod scripts and nested paths work cleanly on Linux, then merge to `v3` and freeze `plan.json`.
6. **Rollback:** Single feature branch / worktree; revert or abandon the PR to return immediately to `v3` (`06a9f6e0`) with zero impact on `src/omrs/` or recorded `DATA/`.
