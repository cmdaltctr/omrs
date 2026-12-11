"""Regression tests for JSONL Unicode line separators (U+2028/U+2029) and commit compatibility."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest
from experiments._lib import ordered_rows
from experiments._lib.trace import TraceWriter
from tests._exp35_fixtures import load

outputs35 = load("outputs35")
arms = load("arms")
join35 = load("join35")
run_arms = load("run_arms")
verify35 = load("verify35")

REPO_ROOT = Path(__file__).resolve().parents[1]
PLAN_PATH = REPO_ROOT / "experiments/35-full-rag-benchmark-2026-11-01/plan.json"
STAGE_PACK = (
    REPO_ROOT / "experiments/35-full-rag-benchmark-2026-11-01/prefreeze/scripts/stage_pack35.sh"
)
BASE_COMMIT = "496ede914fd31db1b9c683815943aed6ae52467e"
A22_COMMIT = "24ff4463a912bd8cddaf2a9521ec0bae67aadd01"
FIX_COMMIT = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
OTHER_COMMIT = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


def test_outputs35_reads_raw_u2028_and_u2029_without_splitting_lines(tmp_path: Path) -> None:
    path = tmp_path / "answer.jsonl"
    row = {"qid": "q1", "answer": "before\u2029after\u2028end", "evidence": [{"text": "a\u2029b"}]}
    # Simulate legacy unescaped JSONL written prior to the fix.
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")

    assert outputs35.read_rows(path) == [row]
    key = {"limit": None, "corpus_sample": None, "seed": 1, "qids": ["q1"]}
    with outputs35.RowFile(tmp_path, "answer", key, resume=True) as log:
        assert log.rows() == [row]
        assert log.done_ids("qid") == {"q1"}


def test_outputs35_append_escapes_u2028_and_u2029_and_roundtrips(tmp_path: Path) -> None:
    key = {"limit": None, "corpus_sample": None, "seed": 1, "qids": ["q1"]}
    row = {"qid": "q1", "answer": "line1\u2029line2\u2028line3"}
    with outputs35.RowFile(tmp_path, "answer", key, resume=False) as log:
        log.append(row)
        assert log.rows() == [row]

    raw = (tmp_path / "answer.jsonl").read_text(encoding="utf-8")
    assert "\u2028" not in raw
    assert "\u2029" not in raw
    assert len(raw.splitlines()) == 1


def test_ordered_rows_reads_raw_and_writes_escaped_u2029(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy.pending.jsonl"
    entry = {"id": "q1", "row": {"qid": "q1", "text": "x\u2029y\u2028z"}, "trace": None}
    legacy.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")
    assert ordered_rows.read_lines(legacy) == [entry]

    fresh = tmp_path / "fresh.pending.jsonl"
    ordered_rows.append_line(fresh, entry)
    raw = fresh.read_text(encoding="utf-8")
    assert "\u2028" not in raw and "\u2029" not in raw
    assert ordered_rows.read_lines(fresh) == [entry]


def test_trace_writer_handles_raw_and_escaped_u2029(tmp_path: Path) -> None:
    path = tmp_path / "traces.jsonl"
    kwargs = dict(
        benchmark_revision="rev",
        run_id="r1",
        arm="a1",
        repetition=1,
        effective_settings={},
        model_identities={},
    )
    writer = TraceWriter(path, **kwargs)
    row = {"qid": "q1", "error": "bad\u2029text"}
    # Existing raw line on disk still matches contains().
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    assert writer.contains(row)

    path2 = tmp_path / "traces2.jsonl"
    writer2 = TraceWriter(path2, **kwargs)
    writer2.append(row)
    raw = path2.read_text(encoding="utf-8")
    assert "\u2029" not in raw
    assert writer2.contains(row)


def test_verify35_finish_reads_answer_jsonl_with_raw_u2029(tmp_path: Path) -> None:
    ans = tmp_path / "answer.jsonl"
    out = tmp_path / "finish.json"
    row = {
        "qid": "q1",
        "answer": "ok\u2029still ok",
        "finish_reasons": ["stop"],
        "output_tokens": 12,
    }
    ans.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    args = argparse.Namespace(paths=[str(ans)], cap=2048, out=out)
    assert verify35.finish(args) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["files"][str(ans)]["rows"] == 1


def test_check_index_config_allows_compatible_base_commit_only(tmp_path: Path) -> None:
    base_cfg = {
        "settings_sha256": "s1",
        "runtime_sha256": "r1",
        "prompt_sha256": {"answer": "p1"},
        "harness_commit": BASE_COMMIT,
        "run_mode": "main",
    }
    outputs35.write_json(tmp_path / ".done-ingest.json", {"config": base_cfg})

    # Upgrading from compatible base commit passes when all other fields match.
    outputs35.check_index_config(tmp_path, {**base_cfg, "harness_commit": FIX_COMMIT})

    # Any other field mismatch still fails.
    with pytest.raises(outputs35.ResumeMismatchError, match="settings_sha256"):
        outputs35.check_index_config(
            tmp_path, {**base_cfg, "harness_commit": FIX_COMMIT, "settings_sha256": "s2"}
        )

    # An unknown commit on disk still fails.
    outputs35.write_json(
        tmp_path / ".done-ingest.json", {"config": {**base_cfg, "harness_commit": OTHER_COMMIT}}
    )
    with pytest.raises(outputs35.ResumeMismatchError, match="harness_commit"):
        outputs35.check_index_config(tmp_path, {**base_cfg, "harness_commit": FIX_COMMIT})


def test_check_stage_key_allows_compatible_base_commit_including_nested_index_config(
    tmp_path: Path,
) -> None:
    idx_base = {"settings_sha256": "s1", "harness_commit": BASE_COMMIT, "run_mode": "main"}
    key_base = {
        "limit": None,
        "seed": 1,
        "qids": ["q1"],
        "harness_commit": BASE_COMMIT,
        "index_config": idx_base,
    }
    outputs35.write_json(tmp_path / "answer.key.json", key_base)

    key_fix = {
        **key_base,
        "harness_commit": FIX_COMMIT,
        "index_config": {**idx_base, "harness_commit": FIX_COMMIT},
    }
    outputs35.check_stage_key(tmp_path, "answer", key_fix)

    # Nested non-commit drift still fails.
    with pytest.raises(outputs35.ResumeMismatchError, match="index_config"):
        outputs35.check_stage_key(
            tmp_path,
            "answer",
            {
                **key_fix,
                "index_config": {**idx_base, "harness_commit": FIX_COMMIT, "settings_sha256": "s2"},
            },
        )


def test_join35_key_differences_allows_single_upgrade_from_base_commit() -> None:
    base_key = {
        "seed": 1,
        "harness_commit": BASE_COMMIT,
        "index_config": {"settings_sha256": "s1", "harness_commit": BASE_COMMIT},
    }
    fix_key = {
        "seed": 1,
        "harness_commit": FIX_COMMIT,
        "index_config": {"settings_sha256": "s1", "harness_commit": FIX_COMMIT},
    }
    other_key = {
        "seed": 1,
        "harness_commit": OTHER_COMMIT,
        "index_config": {"settings_sha256": "s1", "harness_commit": OTHER_COMMIT},
    }
    assert join35._key_differences({1: base_key, 2: fix_key, 3: fix_key}) == []
    assert join35._key_differences({1: base_key, 2: fix_key, 3: other_key}) == [
        "harness_commit",
        "index_config",
    ]
    assert join35._key_differences({1: base_key, 2: {**fix_key, "seed": 2}}) == ["seed"]


def test_arms_settings_values_includes_4b_embedder_for_ragas_on_e8b_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    gguf_dir = tmp_path / "gguf"
    gguf_dir.mkdir()
    for model in plan["runtime"]["models"]:
        (gguf_dir / model["file"]).write_bytes(b"gguf")

    for setup_name, want_ans, want_ragas in (
        (
            "e8b-c2048-r4b-hon",
            {"embedding-8b", "reranker-4b"},
            {"embedding-8b", "reranker-4b", "embedding-baseline-4b"},
        ),
        (
            "e0.6b-c512-roff-hoff",
            {"embedding-06b"},
            {"embedding-06b", "embedding-baseline-4b"},
        ),
        (
            "e4b-c1024-roff-hoff",
            {"embedding-baseline-4b"},
            {"embedding-baseline-4b"},
        ),
    ):
        setup = arms.parse_setup(setup_name)
        ans_vals = arms.settings_values(
            setup, plan, gguf_dir, answer_host="", judges=(), stage="answer"
        )
        ragas_vals = arms.settings_values(
            setup, plan, gguf_dir, answer_host="", judges=(), stage="ragas"
        )
        assert set(ans_vals["llamacpp_models"]) == want_ans
        assert set(ragas_vals["llamacpp_models"]) == want_ragas
        assert run_arms._config(plan, ans_vals, FIX_COMMIT, "main") == run_arms._config(
            plan, ragas_vals, FIX_COMMIT, "main"
        )

    # Exercise run_arms._configure directly to ensure stage=args.stage is wired through.
    import copy

    plan_for_cfg = copy.deepcopy(plan)
    plan_for_cfg["pins"]["settings"]["pdf_reader"] = "pypdf"
    monkeypatch.delenv("EMBED_PROVIDER", raising=False)
    monkeypatch.setenv("SWEEP_GGUF_DIR", str(gguf_dir))
    monkeypatch.setenv("OPENROUTER_API_KEY", "dummy")
    monkeypatch.setattr(run_arms, "resolve_pdf_reader", lambda s: s.pdf_reader)
    setup = arms.parse_setup("e8b-c2048-r4b-hon")
    layout = outputs35.Layout(tmp_path / "out", local=tmp_path / "local")
    args = argparse.Namespace(dataset="financebench", stage="ragas", judges="", answer_host="")
    values, _, cfg_path, _ = run_arms._configure(args, setup, setup.name, plan_for_cfg, layout)
    assert "embedding-baseline-4b" in values["llamacpp_models"]
    assert "Qwen3-Embedding-4B-Q8_0.gguf" in cfg_path.read_text(encoding="utf-8")


def test_outputs35_and_join35_accept_a22_commit_in_compatible_base_commits(tmp_path: Path) -> None:
    base_key = {
        "seed": 1,
        "harness_commit": BASE_COMMIT,
        "index_config": {"settings_sha256": "s1", "harness_commit": BASE_COMMIT},
    }
    a22_key = {
        "seed": 1,
        "harness_commit": A22_COMMIT,
        "index_config": {"settings_sha256": "s1", "harness_commit": A22_COMMIT},
    }
    fix_key = {
        "seed": 1,
        "harness_commit": FIX_COMMIT,
        "index_config": {"settings_sha256": "s1", "harness_commit": FIX_COMMIT},
    }
    outputs35.write_json(tmp_path / "answer.key.json", a22_key)
    outputs35.check_stage_key(tmp_path, "answer", fix_key)
    assert join35._key_differences({1: base_key, 2: a22_key, 3: fix_key}) == []


@pytest.mark.slow
def test_stage_pack35_commit_verdict_accepts_comma_separated_commits(tmp_path: Path) -> None:
    import subprocess

    for sha, want in ((BASE_COMMIT, "override"), (A22_COMMIT, "override"), (OTHER_COMMIT, "other")):
        tgz = tmp_path / f"{sha[:6]}.tgz"
        tgz.with_suffix(".tgz.commit").write_text(sha + "\n", encoding="utf-8")
        res = subprocess.run(
            [
                "bash",
                "-c",
                f'source "{STAGE_PACK}" && RUN_COMMIT="{FIX_COMMIT}" '
                f'RESUME_FROM_COMMIT="{BASE_COMMIT},{A22_COMMIT}" '
                f'commit_verdict "{tgz}" && printf "%s" "$VERDICT"',
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert res.stdout == want
