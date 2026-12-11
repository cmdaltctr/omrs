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
join35 = load("join35")
verify35 = load("verify35")

BASE_COMMIT = "496ede914fd31db1b9c683815943aed6ae52467e"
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
