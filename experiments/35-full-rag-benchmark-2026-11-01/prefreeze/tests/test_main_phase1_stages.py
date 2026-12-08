"""Checks on the 9 Phase 1 main-run stage files, Legal input packing and 36 h session caps.

No pod runs and no network host is reached. Every ``run_arms.py`` line is parsed with
``cli35.parse_args`` and checked against the Phase 1 factorial (9 indexes x 4 datasets
ingest/seal, 72 setups x 4 datasets search, G2 rebuild gate on ``e4b-c1024``). Watcher
integration checks use the local SSH/SCP/tmux stubs of ``test_mac_watch35.py``.
"""

from __future__ import annotations

import tarfile
from pathlib import Path

import pytest
import test_session_stages as ts
from test_mac_watch35 import EXP, INPUTS, PLAN, POD, Session, _last
from test_session_stages import OUT, SCRIPTS, _calls, _folder, _opts, _read, _runs
from tests._exp35_fixtures import load

arms = load("arms")
datasets35 = load("datasets35")

DATASETS = ("financebench", "legal", "bioasq", "freshstack")
PASSAGE_DATASETS = frozenset({"legal", "bioasq", "freshstack"})
LEGAL_FILES = sorted(PLAN["pins"]["datasets"]["legal"]["sha256"])


def _stage_file(index: str) -> Path:
    slug = index.replace(".", "").replace("-", "_")
    return SCRIPTS / f"main_{slug}_stages.txt"


MAIN_FILES: dict[str, Path] = {index: _stage_file(index) for index in arms.INDEXES}
EACH_MAIN = pytest.mark.parametrize(
    ("index", "path"), list(MAIN_FILES.items()), ids=list(MAIN_FILES)
)


@EACH_MAIN
def test_every_main_stage_file_exists_and_passes_general_checks(index: str, path: Path) -> None:
    assert path.is_file(), f"missing Phase 1 stages file for {index}: {path}"
    ts.test_every_stage_has_a_unique_name_and_its_own_timeout(path)
    ts.test_no_line_holds_a_key_or_names_one(path)
    ts.test_no_stage_file_holds_a_literal_workspace_path(path)
    ts.test_every_variable_is_given_by_the_chain_or_defined_in_the_file(path)
    ts.test_every_script_exists_or_is_pending_and_takes_its_options(path)


@EACH_MAIN
def test_setup_context_and_gpulog_run_first_in_each_main_file(index: str, path: Path) -> None:
    stages, values = _read(path)
    assert values == {"SWEEP_GGUF_DIR": "/root/gguf"}
    assert [s.name for s in stages[:3]] == ["setup", "context", "gpulog"]
    want_fatal = ["setup", "context"]
    if index == "e4b-c1024":
        want_fatal += ["g2-cmp-fb", "g2-cmp-legal", "g2-cmp-bio", "g2-cmp-fs"]
    assert [s.name for s in stages if s.fatal] == want_fatal
    assert "prefreeze/scripts/pod_setup35.sh" in stages[0].command
    assert '--commit "$COMMIT"' in stages[0].command
    assert "harness/context35.py" in stages[1].command
    assert any(s.name == "check-search-done" and ".done-search.json" in s.command for s in stages)


@EACH_MAIN
def test_every_main_runner_call_is_confirmatory_single_call_per_stage(
    index: str, path: Path
) -> None:
    runs = _runs(path)
    assert len(runs) >= 40, (index, len(runs))  # 4 ingest + 4 seal + 32 search minimum
    for call, args in runs:
        where = f"{path.name}:{call.stage.name}"
        assert not args.prefreeze, where
        assert not args.smoke, where
        assert (args.limit, args.corpus_sample, args.qids) == (None, None, None), where
        assert call.stage.command.count("run_arms.py ") == 1, where  # auto-resume on exit 4/5/6
        assert str(args.out_dir).startswith(OUT + "/"), where
        assert str(args.local_dir) == "/root/exp35-local", where
        if args.dataset in PASSAGE_DATASETS:
            assert args.passages_dir == Path("/root/exp35-work/passages"), where


@EACH_MAIN
def test_each_main_file_builds_seals_and_searches_all_four_datasets(index: str, path: Path) -> None:
    runs = _runs(path)
    expected_setups = {s.name for s in arms.index_setups(index)}
    is_g2 = index == "e4b-c1024"
    idx_folder = "main" if is_g2 else "idx"
    search_folder = "main" if is_g2 else "search"

    for dataset in DATASETS:
        ingest = [
            c.stage.index
            for c, a in runs
            if a.dataset == dataset and a.stage == "ingest" and _folder(a.out_dir) == idx_folder
        ]
        seal = [
            c.stage.index
            for c, a in runs
            if a.dataset == dataset and a.stage == "seal" and _folder(a.out_dir) == idx_folder
        ]
        assert len(ingest) == 1 and len(seal) == 1, (index, dataset)
        assert ingest[0] < seal[0], (index, dataset)
        built_idx = {
            a.index for _, a in runs if a.dataset == dataset and a.stage in ("ingest", "seal")
        }
        assert built_idx == {index}

        searches = [
            (c.stage.index, a)
            for c, a in runs
            if a.dataset == dataset and a.stage == "search" and _folder(a.out_dir) == search_folder
        ]
        assert {a.setup for _, a in searches} == expected_setups, (index, dataset)
        assert len(searches) == 8, (index, dataset)
        assert seal[0] < min(i for i, _ in searches), (index, dataset)
        if is_g2:
            assert all(a.index_from is None for _, a in searches), (index, dataset)
        else:
            assert all(_folder(a.index_from) == "idx" for _, a in searches), (index, dataset)


def test_union_across_all_nine_main_files_covers_entire_phase1_factorial() -> None:
    built = set()
    sealed = set()
    searched = set()
    for path in MAIN_FILES.values():
        for _, a in _runs(path):
            if a.stage == "ingest" and _folder(a.out_dir) in ("main", "idx"):
                built.add((a.dataset, a.index))
            elif a.stage == "seal" and _folder(a.out_dir) in ("main", "idx"):
                sealed.add((a.dataset, a.index))
            elif a.stage == "search" and _folder(a.out_dir) in ("main", "search"):
                searched.add((a.dataset, a.setup))
    assert built == {(d, idx) for d in DATASETS for idx in arms.INDEXES}
    assert sealed == {(d, idx) for d in DATASETS for idx in arms.INDEXES}
    assert searched == {(d, s) for d in DATASETS for s in arms.SEARCH_SETUPS}
    assert len(searched) == 4 * 72


def test_e4b_c1024_main_file_runs_full_g2_rebuild_gate_before_main_searches() -> None:
    path = MAIN_FILES["e4b-c1024"]
    runs = _runs(path)
    calls = _calls(path)
    for dataset in DATASETS:
        rb_ingest = [
            c.stage.index
            for c, a in runs
            if a.dataset == dataset and a.stage == "ingest" and _folder(a.out_dir) == "rb"
        ]
        rb_seal = [
            c.stage.index
            for c, a in runs
            if a.dataset == dataset and a.stage == "seal" and _folder(a.out_dir) == "rb"
        ]
        assert len(rb_ingest) == 1 and len(rb_seal) == 1 and rb_ingest[0] < rb_seal[0], dataset

        chk = [
            c.stage.index
            for c, a in runs
            if a.dataset == dataset
            and a.stage == "search"
            and a.setup == "e4b-c1024-roff-hoff"
            and _folder(a.index_from) == "main"
            and _folder(a.out_dir) == "chk"
        ]
        rbs = [
            c.stage.index
            for c, a in runs
            if a.dataset == dataset
            and a.stage == "search"
            and a.setup == "e4b-c1024-roff-hoff"
            and _folder(a.index_from) == "rb"
            and _folder(a.out_dir) == "rbs"
        ]
        assert len(chk) == 1 and len(rbs) == 1, dataset

        cmp_calls = [c for c in calls if "harness/rebuild35.py" in c.words and dataset in c.words]
        assert len(cmp_calls) == 1, dataset
        opts = _opts(cmp_calls[0].words)
        tail = f"{dataset}/search/e4b-c1024-roff-hoff/run1/search.jsonl"
        assert (opts["--a"], opts["--b"]) == (f"{OUT}/chk/{tail}", f"{OUT}/rbs/{tail}")
        assert (opts["--out-dir"], opts["--dataset"]) == (f"{OUT}/main", dataset)
        assert "--prefreeze" not in cmp_calls[0].words, dataset

        main_searches = [
            c.stage.index
            for c, a in runs
            if a.dataset == dataset and a.stage == "search" and _folder(a.out_dir) == "main"
        ]
        assert rb_seal[0] < rbs[0] < cmp_calls[0].stage.index < min(main_searches), dataset
        assert chk[0] < cmp_calls[0].stage.index, dataset


def _seconds(spec: str | None) -> int:
    assert spec is not None
    unit = {"s": 1, "m": 60, "h": 3600}[spec[-1]]
    return int(spec[:-1]) * unit


MIN_SEARCH_TIMEOUT_S: dict[str, int] = {
    "search-fb-r06b-hoff": 30 * 60,
    "search-fb-r06b-hon": 30 * 60,
    "search-fb-r4b-hoff": 60 * 60,
    "search-fb-r4b-hon": 60 * 60,
    "search-fb-r8b-hoff": 2 * 3600,
    "search-fb-r8b-hon": 2 * 3600,
    "search-legal-r4b-hoff": 30 * 60,
    "search-legal-r4b-hon": 30 * 60,
    "search-legal-r8b-hoff": 60 * 60,
    "search-legal-r8b-hon": 60 * 60,
    "search-bio-r06b-hoff": 60 * 60,
    "search-bio-r06b-hon": 60 * 60,
    "search-bio-r4b-hoff": 2 * 3600,
    "search-bio-r4b-hon": 2 * 3600,
    "search-bio-r8b-hoff": 4 * 3600,
    "search-bio-r8b-hon": 4 * 3600,
    "search-fs-roff-hon": 90 * 60,
    "search-fs-r06b-hoff": 60 * 60,
    "search-fs-r06b-hon": 2 * 3600,
    "search-fs-r4b-hoff": 2 * 3600,
    "search-fs-r4b-hon": 3 * 3600,
    "search-fs-r8b-hoff": 4 * 3600,
    "search-fs-r8b-hon": 4 * 3600,
}


@EACH_MAIN
def test_main_search_timeouts_cover_measured_reranker_and_hybrid_runtimes(
    index: str, path: Path
) -> None:
    stages, _ = _read(path)
    by_name = {s.name: s for s in stages}
    for name, floor_s in MIN_SEARCH_TIMEOUT_S.items():
        got = _seconds(by_name[name].timeout)
        assert got >= floor_s, f"{path.name}:{name} timeout {by_name[name].timeout} < {floor_s}s"


def _with_legal(s: Session) -> None:
    for rel in LEGAL_FILES:
        s._write(s.root / rel, f"legal data {rel}\n")


def test_main_stages_auto_include_legal_and_set_36h_caps(tmp_path: Path) -> None:
    s = Session(tmp_path, ["done"])
    _with_legal(s)
    result = s.run("--stages", "main_e4b_c1024_stages.txt")
    out = result.stdout + result.stderr
    assert result.returncode == 0, out
    assert _last(result) == f"DELETE_POD_NOW {POD}"
    assert "cap 36.5 h" in out
    assert "(with Legal)" in out

    env = (s.work / "session.env").read_text(encoding="utf-8").splitlines()
    assert "SESSION_CAP=36h" in env
    assert any(line.endswith("/main_e4b_c1024_stages.txt") for line in env)

    folders = sorted((s.root / "experiments" / EXP.name).glob("main-e4b-c1024-*"))
    assert len(folders) == 1
    with tarfile.open(folders[0] / "inputs/exp35-inputs.tgz") as tar:
        names = sorted(tar.getnames())
    assert names == sorted([*INPUTS, *LEGAL_FILES])


def test_stages_local_copies_local_stages_and_pins_commit_on_resume(tmp_path: Path) -> None:
    from test_watch_resume35 import _again

    s = Session(tmp_path, ["done"])
    _with_legal(s)
    assert s.run("--stages", "main_e4b_c1024_stages.txt").returncode == 0
    _again(s, ["done"])

    dry = s.run("--stages", "main_e4b_c1024_stages.txt", "--resume", "--stages-local", "--dry-run")
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert "/root/exp35-work/stages.override.txt" in dry.stdout

    res = s.run("--stages", "main_e4b_c1024_stages.txt", "--resume", "--stages-local")
    assert res.returncode == 0, res.stdout + res.stderr
    env = (s.work / "session.env").read_text(encoding="utf-8").splitlines()
    assert any(
        line.startswith("STAGES_FILE=") and line.endswith("/stages.override.txt") for line in env
    )
    assert "RESUME=1" in env
    local_bytes = (SCRIPTS / "main_e4b_c1024_stages.txt").read_bytes()
    assert (s.work / "stages.override.txt").read_bytes() == local_bytes
    assert not (s.work / "stages.override.txt.tmp").exists()
    scp = s.log("scp.log")
    assert any("stages.override.txt.tmp" in line for line in scp)
    folders = sorted((s.root / "experiments" / EXP.name).glob("main-e4b-c1024-*"))
    assert (folders[0] / "stages.override.txt").read_bytes() == local_bytes
    assert (folders[0] / "stages.override.txt.sha256").is_file()

    # A second --resume --stages-local moves the override aside and refuses if tmux is alive.
    _again(s, ["+still running", "+still running"])
    (s.pod / "alive").touch()
    sentinel = b"# live chain stages\n"
    (s.work / "stages.override.txt").write_bytes(sentinel)
    live = s.run("--stages", "main_e4b_c1024_stages.txt", "--resume", "--stages-local")
    assert live.returncode == 5, live.stdout + live.stderr
    assert (s.work / "stages.override.txt").read_bytes() == sentinel
    assert (folders[0] / "stages.override.txt.attempt1").read_bytes() == local_bytes
    (s.pod / "alive").unlink()

    bad = s.run("--stages", "main_e4b_c1024_stages.txt", "--attach", "--stages-local", "--dry-run")
    assert bad.returncode == 2
    assert "--stages-local cannot be used with --attach" in bad.stdout


def test_no_stop_writes_keep_marker_skips_pod_stop_and_works_with_attach(tmp_path: Path) -> None:
    from test_watch_resume35 import _again

    s = Session(tmp_path, ["+[00:00:01] == a: start (timeout 600s)", "detach"])
    _with_legal(s)
    first = s.run("--stages", "main_e4b_c1024_stages.txt", "--no-stop")
    assert first.returncode == 15, first.stdout + first.stderr
    assert "--no-stop" in first.stdout

    dry = s.run("--stages", "main_e4b_c1024_stages.txt", "--attach", "--no-stop", "--dry-run")
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert "--no-stop" in dry.stdout

    _again(s, ["done"])
    res = s.run("--stages", "main_e4b_c1024_stages.txt", "--attach", "--no-stop")
    assert res.returncode == 0, res.stdout + res.stderr
    assert (s.work / "PULLED").read_text(encoding="utf-8").strip() == "keep"
    assert "pod-stop=skipped-no-stop" in res.stdout
    assert _last(res).startswith(f"KEEP_POD {POD}: --no-stop")
    assert "DELETE_POD_NOW" not in res.stdout

    # When writing PULLED=keep fails, exit non-zero and do not claim the pod is retained.
    fail_dir = tmp_path / "fail_keep"
    fail_dir.mkdir()
    s2 = Session(fail_dir, ["done"])
    _with_legal(s2)
    ssh_path = s2.tmp / "bin" / "ssh"
    orig_ssh = ssh_path.read_text(encoding="utf-8")
    ssh_path.write_text(
        orig_ssh.replace(
            'exec bash -c "',
            'case "$cmd" in *"> /root/exp35-work/PULLED"*) exit 255 ;; esac\nexec bash -c "',
        ),
        encoding="utf-8",
    )
    fail = s2.run("--stages", "main_e4b_c1024_stages.txt", "--no-stop")
    assert fail.returncode != 0, fail.stdout + fail.stderr
    assert "pod-stop=skipped-no-stop" in fail.stdout
    assert "pulled-marker=not-written" in fail.stdout
    assert "may stop itself" in _last(fail)
    assert "DELETE_POD_NOW" not in fail.stdout


def test_main_stages_refuses_when_legal_files_are_missing(tmp_path: Path) -> None:
    s = Session(tmp_path, ["done"])
    result = s.run("--stages", "main_e8b_c512_stages.txt")
    assert result.returncode == 2, result.stdout + result.stderr
    assert "REFUSED" in result.stdout and "legal-rag-bench" in result.stdout
    assert not s.log("ssh.log") and not s.log("scp.log")


def test_include_legal_flag_and_custom_wall_cap_work_on_any_stage_file(tmp_path: Path) -> None:
    s = Session(tmp_path, ["done"])
    _with_legal(s)
    result = s.run("--include-legal", "--wall-cap-h", "22.5")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "cap 22.5 h" in result.stdout
    env = (s.work / "session.env").read_text(encoding="utf-8").splitlines()
    assert "SESSION_CAP=22h" in env
    with tarfile.open(s.folder() / "inputs/exp35-inputs.tgz") as tar:
        names = sorted(tar.getnames())
    assert names == sorted([*INPUTS, *LEGAL_FILES])
