"""Checks on the 10 Phase 2 main-run stage files for selected sizes e8b + r4b.

No pod runs and no network host is reached. Every ``run_arms.py`` line is parsed with
``cli35.parse_args`` and checked against the Phase 2 answer factorial (15 answer setups
x 4 datasets x 3 runs across answer, determinism, judge, ragas and claimkinds) plus the
single-run baselines (closed-book own/RAG and oracle with Ragas).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import test_session_stages as ts
from test_session_stages import SCRIPTS, _calls, _folder, _opts, _read, _runs
from tests._exp35_fixtures import load

arms = load("arms")

DATASETS = ("financebench", "legal", "bioasq", "freshstack")
PASSAGE_DATASETS = frozenset({"legal", "bioasq", "freshstack"})
CHUNKS = (512, 1024, 2048)
RUNS = (1, 2, 3)
SELECTED_EMBEDDER = "8b"
SELECTED_RERANKER = "4b"
SELECTED_CELL = "e8b-c2048-r4b-hon"
SEED_STAGE_NAMES = [
    "ingest-fb",
    "seal-fb",
    "ingest-legal",
    "seal-legal",
    "ingest-bio",
    "seal-bio",
    "ingest-fs",
    "seal-fs",
]


def _chunk_file(chunk: int, run: int) -> Path:
    return SCRIPTS / f"main_p2_e8b_c{chunk}_r{run}_stages.txt"


CHUNK_FILES: dict[tuple[int, int], Path] = {(c, r): _chunk_file(c, r) for c in CHUNKS for r in RUNS}
BASELINES_FILE = SCRIPTS / "main_p2_baselines_stages.txt"
ALL_PHASE2_FILES: dict[str, Path] = {
    **{f"c{c}-r{r}": p for (c, r), p in CHUNK_FILES.items()},
    "baselines": BASELINES_FILE,
}

EACH_P2 = pytest.mark.parametrize(
    ("label", "path"), list(ALL_PHASE2_FILES.items()), ids=list(ALL_PHASE2_FILES)
)
EACH_CHUNK_RUN = pytest.mark.parametrize(
    ("chunk", "run", "path"),
    [(c, r, p) for (c, r), p in CHUNK_FILES.items()],
    ids=[f"c{c}-r{r}" for c, r in CHUNK_FILES],
)


def _seconds(spec: str | None) -> int:
    assert spec is not None
    unit = {"s": 1, "m": 60, "h": 3600}[spec[-1]]
    return int(spec[:-1]) * unit


@EACH_P2
def test_every_phase2_stage_file_exists_and_passes_general_checks(label: str, path: Path) -> None:
    assert path.is_file(), f"missing Phase 2 stages file {label}: {path}"
    ts.test_every_stage_has_a_unique_name_and_its_own_timeout(path)
    ts.test_no_line_holds_a_key_or_names_one(path)
    ts.test_no_stage_file_holds_a_literal_workspace_path(path)
    ts.test_every_variable_is_given_by_the_chain_or_defined_in_the_file(path)
    ts.test_every_script_exists_or_is_pending_and_takes_its_options(path)


@EACH_CHUNK_RUN
def test_chunk_run_header_seeding_and_fatal_gates(chunk: int, run: int, path: Path) -> None:
    stages, values = _read(path)
    assert values == {"SWEEP_GGUF_DIR": "/root/gguf"}
    assert [s.name for s in stages[:3]] == ["setup", "context", "gpulog"]
    g1_names = [s.name for s in stages if s.name.startswith("g1-")]
    assert len(g1_names) == 20
    if run == 1:
        assert [s.name for s in stages[3:11]] == SEED_STAGE_NAMES
        assert [s.name for s in stages if s.fatal] == [
            "setup",
            "context",
            "unpack-meta",
            *g1_names,
            "gate-g1",
        ]
    else:
        header = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
        assert "/root/exp35-work/stage-out" in header and "without --resume" in header
        assert f"p2-seed-e8b-c{chunk}" in header
        if run == 2 or (chunk == 2048 and run == 3):
            assert "--no-stop" in header
        assert stages[3].name == "check-idx"
        assert [s.name for s in stages if s.fatal] == [
            "setup",
            "context",
            "check-idx",
            "unpack-meta",
            *g1_names,
            "gate-g1",
        ]
    unpack_cmd = next(s.command for s in stages if s.name == "unpack-meta")
    assert f"p2-meta-e8b-c{chunk}.tgz" in unpack_cmd
    assert f"*/search/e8b-c{chunk}-*/run1/search.jsonl" in unpack_cmd


@EACH_P2
def test_every_phase2_runner_call_is_confirmatory_single_call_with_pinned_hosts(
    label: str, path: Path
) -> None:
    runs = _runs(path)
    assert runs, label
    concurrency_flags = {
        "answer": ("--answer-concurrency", "16"),
        "closedbook": ("--answer-concurrency", "16"),
        "oracle": ("--answer-concurrency", "16"),
        "judge": ("--chat-concurrency", "4"),
        "ragas": ("--ragas-concurrency", "16"),
        "claimkinds": ("--classify-concurrency", "16"),
    }
    for call, args in runs:
        where = f"{path.name}:{call.stage.name}"
        assert not args.prefreeze, where
        assert not args.smoke, where
        assert (args.limit, args.corpus_sample, args.qids) == (None, None, None), where
        assert call.stage.command.count("run_arms.py ") == 1, where
        assert str(args.local_dir) == "/root/exp35-local", where
        if args.dataset in PASSAGE_DATASETS:
            assert args.passages_dir == Path("/root/exp35-work/passages"), where
        if args.stage in ("ingest", "seal"):
            assert _folder(args.out_dir) == "idx", where
            continue
        assert _folder(args.out_dir) == "ans", where
        if args.stage != "determinism":
            assert _folder(args.index_from) == "idx", where
        if args.stage in concurrency_flags:
            flag, want = concurrency_flags[args.stage]
            assert _opts(call.words).get(flag) == want, where
        if args.stage in ("answer", "closedbook", "oracle"):
            assert args.answer_host == "deepinfra/fp8", where
        elif args.stage == "judge":
            assert args.judges == "chat,clef_flash", where
        elif args.stage == "ragas":
            assert args.ragas_host == "deepinfra/bf16", where
            assert args.ragas_venv == Path("/root/exp35-work/ragas-venv"), where
        elif args.stage == "claimkinds":
            want_ex = Path("/root/exp35-work/inputs/classify-examples.json")
            assert args.classify_examples == want_ex, where


@EACH_CHUNK_RUN
def test_chunk_run_stage_order_enforces_gate_g1_before_paid_judging(
    chunk: int, run: int, path: Path
) -> None:
    stages, _ = _read(path)
    by_name = {s.name: s for s in stages}
    runs = _runs(path)
    want_setups = {
        s.name for s in arms.answer_setups(SELECTED_EMBEDDER, SELECTED_RERANKER) if s.chunk == chunk
    }
    assert len(want_setups) == 5

    unpack_idx = by_name["unpack-meta"].index
    gate_g1_idx = by_name["gate-g1"].index
    by_stage: dict[str, list[int]] = {}
    for call, args in runs:
        if args.stage in ("ingest", "seal"):
            assert args.index == f"e8b-c{chunk}"
            continue
        assert args.run == run, (path.name, call.stage.name)
        assert args.setup in want_setups, (path.name, args.setup)
        by_stage.setdefault(args.stage, []).append(call.stage.index)

    for stage in ("answer", "determinism", "judge", "ragas", "claimkinds"):
        assert len(by_stage[stage]) == 20, (path.name, stage)

    assert unpack_idx < min(by_stage["answer"])
    assert max(by_stage["answer"]) < gate_g1_idx
    assert max(by_stage["determinism"]) < gate_g1_idx
    assert gate_g1_idx < min(by_stage["judge"])
    assert max(by_stage["judge"]) < min(by_stage["ragas"])
    assert max(by_stage["ragas"]) < min(by_stage["claimkinds"])
    assert max(by_stage["claimkinds"]) < by_name["check-answers"].index

    # Verify each dataset+setup runs determinism directly after its own answer stage.
    ans_pos = {(a.dataset, a.setup): c.stage.index for c, a in runs if a.stage == "answer"}
    det_pos = {(a.dataset, a.setup): c.stage.index for c, a in runs if a.stage == "determinism"}
    assert set(ans_pos) == set(det_pos)
    for key in ans_pos:
        assert ans_pos[key] < det_pos[key], (path.name, key)


def test_union_across_all_nine_chunk_run_files_covers_entire_phase2_factorial() -> None:
    want_setups = {s.name for s in arms.answer_setups(SELECTED_EMBEDDER, SELECTED_RERANKER)}
    assert len(want_setups) == 15
    expected = {(d, s, r) for d in DATASETS for s in want_setups for r in RUNS}
    assert len(expected) == 180

    seen: dict[str, set[tuple[str, str, int]]] = {
        stage: set() for stage in ("answer", "determinism", "judge", "ragas", "claimkinds")
    }
    for path in CHUNK_FILES.values():
        for _, args in _runs(path):
            if args.stage in seen:
                seen[args.stage].add((args.dataset, args.setup, args.run))

    for stage, found in seen.items():
        assert found == expected, stage


def test_baselines_file_covers_closedbook_oracle_and_ragas_for_all_datasets() -> None:
    header = "\n".join(BASELINES_FILE.read_text(encoding="utf-8").splitlines()[:5])
    assert "/root/exp35-work/stage-out" in header and "without --resume" in header
    assert "p2-seed-e8b-c2048" in header
    stages, values = _read(BASELINES_FILE)
    by_name = {s.name: s for s in stages}
    assert values == {"SWEEP_GGUF_DIR": "/root/gguf"}
    assert [s.name for s in stages if s.fatal] == ["setup", "context", "check-idx", "unpack-meta"]

    runs = _runs(BASELINES_FILE)
    cb = {(a.dataset, c.stage.index) for c, a in runs if a.stage == "closedbook"}
    orc = {(a.dataset, c.stage.index) for c, a in runs if a.stage == "oracle"}
    ragas = {(a.answers, a.dataset): c.stage.index for c, a in runs if a.stage == "ragas"}

    assert {d for d, _ in cb} == set(DATASETS)
    assert {d for d, _ in orc} == set(DATASETS)
    assert set(ragas) == {
        (kind, d) for kind in ("closedbook-own", "closedbook-rag", "oracle") for d in DATASETS
    }
    for _, args in runs:
        assert args.setup == SELECTED_CELL
        assert args.run == 1

    cb_by_ds = dict(cb)
    orc_by_ds = dict(orc)
    for d in DATASETS:
        assert by_name["unpack-meta"].index < cb_by_ds[d] < ragas[("closedbook-own", d)]
        assert cb_by_ds[d] < ragas[("closedbook-rag", d)]
        assert by_name["unpack-meta"].index < orc_by_ds[d] < ragas[("oracle", d)]

    verify_calls = [c for c in _calls(BASELINES_FILE) if "prefreeze/checks/verify35.py" in c.words]
    assert len(verify_calls) >= 6


@EACH_CHUNK_RUN
def test_phase2_timeouts_cover_measured_r4b_and_ragas_runtimes(
    chunk: int, run: int, path: Path
) -> None:
    stages, _ = _read(path)
    by_name = {s.name: s for s in stages}
    floors = {
        "answer-bio-r4b-hon": 4 * 3600,
        "answer-bio-r4b-hon-t20k": 4 * 3600,
        "answer-fs-r4b-hon": 3 * 3600,
        "judge-bio-r4b-hon": 3 * 3600,
        "ragas-bio-r4b-hon": 6 * 3600,
        "ragas-fs-r4b-hon": 3 * 3600,
    }
    for name, floor_s in floors.items():
        got = _seconds(by_name[name].timeout)
        assert got >= floor_s, f"{path.name}:{name} timeout {by_name[name].timeout} < {floor_s}s"
