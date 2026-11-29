# experiment-module-layout Specification

## Purpose

Defines nested subpackage organisation for multi-file experiments so every module stays readable under 500 lines without flat directory clutter, preserves working CLI and pod entrypoints, isolates test code under `tests/`, and keeps Python lint hygiene separate from pinned Markdown prose.

## Requirements

### Requirement: Multi-file experiments use domain subpackages

When an experiment exceeds 5 Python modules, its Python code SHALL be organised into domain subpackages under the experiment folder rather than placed flat at the experiment root. Experiment 35 SHALL organise its code into `harness/`, `analysis/`, `labelling/`, and `prefreeze/{scripts,watch,checks,tests}/`, keeping only experiment metadata records, documentation, data fixtures, and `run_arms.py` at the experiment root.

#### Scenario: Clean experiment root for Experiment 35

- **WHEN** the root of `experiments/35-full-rag-benchmark-2026-11-01/` is listed
- **THEN** `run_arms.py` MUST be the only Python file at the root alongside the experiment records, documentation, fixture files, and the four domain folders (`harness/`, `analysis/`, `labelling/`, `prefreeze/`)

#### Scenario: Live Ragas stage code lives in the main harness package

- **WHEN** the main Ragas stage imports its prompt and metric builder helper
- **THEN** it MUST import it from `harness/` rather than adding `prefreeze/` to `sys.path`

#### Scenario: Single setup parser definition

- **WHEN** selection or analysis modules parse an arm setup name
- **THEN** they MUST delegate parsing to the single canonical setup parser in `harness/` rather than duplicating the setup regex and dataclass

### Requirement: Canonical subpackage imports prevent split-brain module loading

Every module inside a nested experiment SHALL import peer modules by their canonical subpackage path (such as `from harness import arms`). Test loaders and CLI entrypoints SHALL resolve every module under its canonical subpackage name in `sys.modules` so monkeypatching in tests targets the exact same module object used at runtime.

#### Scenario: Test fixture loader returns canonical package module

- **WHEN** a test loads an Experiment 35 module by short name through the shared fixture loader
- **THEN** the returned object MUST be identical (`is`) to the module imported via its canonical subpackage path

#### Scenario: Nested CLI scripts run directly from the experiment root

- **WHEN** an operator or shell script invokes a nested CLI script with Python from the experiment root
- **THEN** the script MUST resolve sibling subpackages cleanly without `ModuleNotFoundError`

### Requirement: Pre-freeze tests and testkits are isolated under `prefreeze/tests/`

Pre-freeze test files and test-only helper modules SHALL live inside `prefreeze/tests/` rather than alongside operational scripts in `prefreeze/`. Repository test discovery SHALL collect all pre-freeze tests from that folder.

#### Scenario: No test files or testkits remain in operational prefreeze folders

- **WHEN** `prefreeze/scripts/`, `prefreeze/watch/`, and `prefreeze/checks/` are listed
- **THEN** zero `test_*.py` files and zero test-only helper modules MUST appear in those folders

#### Scenario: Global pytest collects all pre-freeze tests

- **WHEN** pytest runs with the repository configuration
- **THEN** all pre-freeze tests under `prefreeze/tests/` MUST be discovered and pass

### Requirement: Python lint hygiene preserves pinned Markdown prompts

All Python files inside Experiment 35 SHALL pass Ruff lint and format checks when checked directly as Python files. Formatting SHALL NOT modify Markdown files such as `preregistration.md` so quoted prompt literals pinned in `plan.json` remain byte-for-byte intact.

#### Scenario: Direct Python Ruff check passes with zero errors

- **WHEN** Ruff check and format verification run on all `.py` files under `experiments/35-full-rag-benchmark-2026-11-01/`
- **THEN** both checks MUST exit with code 0

#### Scenario: Quoted OWN_PROMPT in preregistration.md stays unchanged

- **WHEN** Ruff formatting completes on Experiment 35 Python files
- **THEN** `preregistration.md` MUST retain the exact trailing space in `OWN_PROMPT` matching `closedbook35.py`

### Requirement: Pod scripts and stage plans resolve every nested path

Every shell script and stage plan file under `prefreeze/scripts/` SHALL reference the updated nested script paths and resolve the experiment root accurately. A pod dry run SHALL confirm every script path, entrypoint, and stage command resolves before the plan is frozen.

#### Scenario: Shell scripts resolve experiment root from `prefreeze/scripts/`

- **WHEN** `pod_setup35.sh`, `launch35.sh`, or `pod_test_session.sh` executes in dry-run mode
- **THEN** it MUST locate `plan.json`, `run_arms.py`, and every nested helper script without missing-file errors

### Requirement: Experiment guide documents the subfolder rule and approved stats modules

`experiments/AGENTS.md` SHALL instruct agents to organise experiments with more than 5 Python files into nested subpackages, state that `experiments/` is exempt from the `src/omrs/` 500-line ceiling test while encouraging nested files under 500 lines for readability, and list `_lib/stats_d6.py` and `_lib/stats_cluster.py` alongside `_lib/stats.py`.

#### Scenario: Agent guide reflects current experiment conventions

- **WHEN** `experiments/AGENTS.md` is read
- **THEN** it MUST document the >5-file subpackage rule, the 500-line scope clarification, and all three shared stats modules under `experiments/_lib/`
