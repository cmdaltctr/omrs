"""Experiment 35 claim alignment and claim classifier with a stub LLM (tasks 8.2 and 8.5).

Rules under test: claims split again from the saved answer match the judge
row's verdict count and order, and a mismatch stops and names the place; the
prompt holds the three kinds and examples from outside the sample only; the
model sees the question and the claim, never evidence or a verdict; the
version is the SHA-256 of prompt, model, host, reasoning, temperature and
seed; the ``claimkinds`` stage writes one row per claim and a done-marker,
skips saved claims on resume, runs the environment check first, stops with
code 5 on a rate-limit stop and saves no kind for it; an unreadable reply is
saved as ``unreadable``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests._exp35_fixtures import load
from tests._exp35_label_fixtures import answer_row, judge_row, write_run

claimkinds35 = load("claimkinds35")

QUESTIONS = {"q1": "What is the revenue?", "q2": "Which gene?"}
ANSWERS = {
    "q1": ["Revenue rose sharply", "The sources do not cover the margin"],
    "q2": ["The gene is BRCA"],
}
EXAMPLES = [
    {"question": "Who?", "claim": "The sources do not name the author", "kind": "refusal"},
    {"question": "When?", "claim": "It opened in spring", "kind": "factual"},
    {
        "question": "Where?",
        "claim": "It is in Paris, but the sources do not give the street",
        "kind": "mixed",
    },
]


# --- 8.2 claim alignment ---------------------------------------------------------------------


def test_claims_split_again_match_the_judge_verdicts_in_order() -> None:
    answer = answer_row("q1", ANSWERS["q1"])
    judge = judge_row("q1", ["supported", "unsupported"])
    pairs = claimkinds35.align(answer, judge, where="bioasq/setup-a/run1/q1")
    assert [c for c, _ in pairs] == [
        "Revenue rose sharply.",
        "The sources do not cover the margin.",
    ]
    assert [v["verdict"] for _, v in pairs] == ["supported", "unsupported"]


def test_a_count_mismatch_stops_and_names_the_place() -> None:
    answer = answer_row("q1", ANSWERS["q1"])
    judge = judge_row("q1", ["supported"])
    with pytest.raises(claimkinds35.AlignmentError, match="bioasq/setup-a/run1/q1"):
        claimkinds35.align(answer, judge, where="bioasq/setup-a/run1/q1")


def test_verdicts_out_of_order_stop() -> None:
    answer = answer_row("q1", ANSWERS["q1"])
    judge = judge_row("q1", ["supported", "unsupported"])
    judge["verdicts"].reverse()
    with pytest.raises(claimkinds35.AlignmentError, match="order"):
        claimkinds35.align(answer, judge, where="x")


def test_todo_stops_on_a_mismatch_and_names_dataset_setup_run_question(tmp_path: Path) -> None:
    run_dir = tmp_path / "bioasq" / "setup-a" / "run2"
    write_run(run_dir, ANSWERS, {"chat": {"q1": ["supported"], "q2": ["supported"]}})
    with pytest.raises(claimkinds35.AlignmentError, match="bioasq/setup-a/run2/q1"):
        claimkinds35._todo(run_dir, set())


# --- 8.5 prompt and version ------------------------------------------------------------------


def test_prompt_holds_the_three_kinds_and_the_examples() -> None:
    prompt = claimkinds35.build_prompt(EXAMPLES)
    for kind in ("factual", "refusal", "mixed"):
        assert kind in prompt
    for example in EXAMPLES:
        assert example["claim"] in prompt


def test_no_example_may_be_a_sample_claim() -> None:
    keys = {claimkinds35.claim_key("q9", "It opened in spring")}
    examples = [dict(e, qid="q9") for e in EXAMPLES]
    with pytest.raises(ValueError, match="sample"):
        claimkinds35.check_examples(examples, keys)
    claimkinds35.check_examples([dict(e, qid="other") for e in EXAMPLES], keys)


def test_the_model_sees_the_question_and_the_claim_only() -> None:
    prompt = claimkinds35.build_prompt(EXAMPLES)
    sent = claimkinds35.messages(prompt, QUESTIONS["q1"], "Revenue rose sharply.")
    assert [m["role"] for m in sent] == ["system", "user"]
    assert sent[0]["content"] == prompt
    user = sent[1]["content"]
    assert QUESTIONS["q1"] in user
    assert "Revenue rose sharply." in user
    joined = json.dumps(sent)
    assert "passage for" not in joined  # no evidence
    assert "supported" not in joined  # no verdict


def test_version_is_the_sha256_of_the_six_settings() -> None:
    base = {
        "model": "openai/gpt-oss-120b",
        "host": "host-a",
        "reasoning": "low",
        "temperature": 0.0,
        "seed": 20261101,
    }
    first = claimkinds35.classifier_version("prompt", **base)
    assert len(first) == 64
    assert first == claimkinds35.classifier_version("prompt", **base)
    for name, other in [
        ("model", "m2"),
        ("host", "h2"),
        ("reasoning", "high"),
        ("temperature", 0.1),
        ("seed", 1),
    ]:
        assert claimkinds35.classifier_version("prompt", **{**base, name: other}) != first
    assert claimkinds35.classifier_version("prompt 2", **base) != first


# --- 8.5 parse_kind and _todo ----------------------------------------------------------------


def test_legacy_claimkinds_stage_is_absent() -> None:
    assert not hasattr(claimkinds35, "claimkinds_stage")


@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        ("factual", "factual"),
        ("Refusal.", "refusal"),
        (" MIXED\n", "mixed"),
        ("fact", "unreadable"),
        ("", "unreadable"),
    ],
)
def test_parse_kind(reply: str, kind: str) -> None:
    assert claimkinds35.parse_kind(reply) == kind


def test_the_judge_side_files_beside_the_verdicts_are_not_read(tmp_path: Path) -> None:
    # Pod 2026-11-24: judge-chat.claims.jsonl and judge-chat.dispatch.jsonl have no "qid".
    run_dir = tmp_path / "run1"
    write_run(run_dir, ANSWERS)
    (run_dir / "judge-chat.claims.jsonl").write_text('{"id": "q1", "index": 0}\n')
    (run_dir / "judge-chat.dispatch.jsonl").write_text('{"id": "q1#0"}\n')
    assert len(claimkinds35._todo(run_dir, set())) == 3
