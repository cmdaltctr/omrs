# ruff: noqa: S101
"""Experiment 35 claim judge stage empty and whitespace-only answer skipping."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from tests._exp35_fixtures import load, stage_ctx

from omrs.core.answer.judges.base import JudgeCall, Judgement

datasets35 = load("datasets35")
judges35 = load("judges35")
outputs35 = load("outputs35")
stagekit35 = load("stagekit35")

SETUP = "e4b-c1024-r4b-hon"


class _StubJudge:
    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[str] = []

    async def judge(self, claim: str, texts: tuple[str, ...]) -> Judgement:
        self.calls.append(claim)
        call = JudgeCall(self.name, f"{self.name}-model", None, None, "1", {}, None, None)
        return Judgement("supported", call)


@pytest.fixture(autouse=True)
def _fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stagekit35, "clock", lambda: 0.0)


def test_empty_and_whitespace_answers_are_skipped_with_zero_checker_calls(tmp_path: Path) -> None:
    questions = [
        datasets35.Question(qid=q, text=f"question {q}?", relevant=()) for q in ("q0", "q1", "q2")
    ]
    judge = _StubJudge("chat")
    ctx = stage_ctx(
        tmp_path,
        "judge",
        SETUP,
        kind="answer",
        questions=questions,
        args={"judges": "chat"},
        judge=lambda name: judge,
    )
    rows = [
        {"qid": "q0", "answer": "Claim zero [1].", "evidence": [{"ordinal": 1, "text": "e0"}]},
        {"qid": "q1", "answer": "", "evidence": [{"ordinal": 1, "text": "e1"}]},
        {"qid": "q2", "answer": "   \n", "evidence": [{"ordinal": 1, "text": "e2"}]},
    ]
    ctx.run_dir.mkdir(parents=True, exist_ok=True)
    (ctx.run_dir / "answer.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    outputs35.write_json(ctx.run_dir / ".done-answer.json", {"rows": len(rows)})

    assert asyncio.run(judges35.judge_stage(ctx)) == 0
    assert judge.calls == ["Claim zero."]

    saved = {
        r["qid"]: r
        for r in (
            json.loads(line)
            for line in (ctx.run_dir / "judge-chat.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    for qid in ("q1", "q2"):
        assert saved[qid]["not_judged"] == judges35.NO_TEXT
        assert saved[qid]["verdicts"] == []
        assert saved[qid]["skipped_reason"] is None
        assert saved[qid]["verified"] is False
        assert saved[qid]["seconds"] == 0.0

    summary = json.loads((ctx.run_dir / "judge-chat-summary.json").read_text(encoding="utf-8"))
    assert summary["not_judged"] == 2
    assert summary["claims"] == 1
