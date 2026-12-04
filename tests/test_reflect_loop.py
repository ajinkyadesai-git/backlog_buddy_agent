"""Offline tests for the reflect/revise loop. Claude is replaced by a fake, so no API key or cost."""
import uuid

import pytest

import graph.nodes as nodes
from graph.build import build_graph
from graph.state import Critique, ParsedTicket, Story

PARSED = ParsedTicket(
    summary="s", user_type="Android user", problem="p", desired_outcome="o",
    feature="2FA", search_query="android 2fa", is_bug=True,
)
STORY = Story(
    title="Fix 2FA", description="As a user...", acceptance_criteria=["Given a", "Given b"],
    estimate=3, labels=["bug"],
)


def cfg():
    return {"configurable": {"thread_id": uuid.uuid4().hex}}


def critique(score: int) -> Critique:
    return Critique(
        independent=score, negotiable=score, valuable=score, estimable=score, small=score,
        testable=score, ac_clarity=score, non_ambiguous=score, outcome_focused=score,
        critique="" if score >= 4 else "AC are vague",
    )


@pytest.fixture
def fake_claude(monkeypatch):
    """Replace the Claude call. `judge_scores` is the sequence of scores the judge returns."""
    calls = {"Critique": 0, "Story": 0, "ParsedTicket": 0}
    judge_scores = []

    def fake(system, user, schema):
        calls[schema.__name__] += 1
        if schema is ParsedTicket:
            return PARSED
        if schema is Story:
            return STORY
        return critique(judge_scores.pop(0))

    monkeypatch.setattr(nodes, "structured", fake)
    monkeypatch.setattr(nodes, "JUDGE_SAMPLES", 1)  # loop logic tests: one judge call per reflect
    return calls, judge_scores


def test_loop_stops_at_revision_cap(fake_claude):
    calls, judge_scores = fake_claude
    judge_scores.extend([2, 2, 2])  # judge always fails

    final = build_graph().invoke({"raw_report": "2fa broken on android"}, cfg())

    assert final["revision_count"] == nodes.MAX_REVISIONS == 2
    assert final["passed"] is False
    assert calls["Critique"] == 3  # draft + 2 revisions, each judged
    assert calls["Story"] == 3     # 1 draft + 2 revisions


def test_passing_draft_skips_revise(fake_claude):
    calls, judge_scores = fake_claude
    judge_scores.extend([5])

    final = build_graph().invoke({"raw_report": "2fa broken on android"}, cfg())

    assert final["passed"] is True
    assert final["revision_count"] == 0
    assert calls["Critique"] == 1 and calls["Story"] == 1


def test_fail_then_pass_revises_once(fake_claude):
    calls, judge_scores = fake_claude
    judge_scores.extend([3, 4])

    final = build_graph().invoke({"raw_report": "2fa broken on android"}, cfg())

    assert final["passed"] is True
    assert final["revision_count"] == 1
    assert final["score"] == 4.0


def test_critique_pass_rule():
    assert critique(4).passed
    one_low = critique(5).model_copy(update={"small": 3})
    assert not one_low.passed


def test_cap_hands_over_best_version_not_last(monkeypatch):
    """Scores get worse with each revision: the human should see the first draft."""
    stories = iter([
        STORY.model_copy(update={"title": "v0 draft"}),
        STORY.model_copy(update={"title": "v1 worse"}),
        STORY.model_copy(update={"title": "v2 worst"}),
    ])
    scores = iter([3, 2, 1])

    def fake(system, user, schema):
        if schema is ParsedTicket:
            return PARSED
        if schema is Story:
            return next(stories)
        return critique(next(scores))

    monkeypatch.setattr(nodes, "structured", fake)
    monkeypatch.setattr(nodes, "JUDGE_SAMPLES", 1)
    final = build_graph().invoke({"raw_report": "x"}, cfg())

    assert final["revision_count"] == 2
    assert final["draft_story"]["title"] == "v0 draft"
    assert final["score"] == 3.0
