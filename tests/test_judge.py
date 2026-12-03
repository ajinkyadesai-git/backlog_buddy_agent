"""The steadier judge: median of several samples. Claude is faked, so this is free and offline."""
import graph.nodes as nodes
import graph.obs as obs
from graph.state import Critique
from tests.test_reflect_loop import STORY, critique


def with_score(base: int, **overrides) -> Critique:
    return critique(base).model_copy(update=overrides)


def test_one_unlucky_sample_cannot_fail_a_story():
    # two samples say sprint-ready, one says non_ambiguous is a 3: the median is 4, so it passes
    c = nodes.median_critique([with_score(4), with_score(4, non_ambiguous=3), with_score(5)])
    assert c.non_ambiguous == 4 and c.passed


def test_one_lucky_sample_cannot_pass_a_story():
    c = nodes.median_critique([with_score(3), with_score(3), with_score(5)])
    assert c.non_ambiguous == 3 and not c.passed


def test_critique_comes_from_the_sample_closest_to_the_median():
    far = with_score(5, critique="outlier")
    near = with_score(3, critique="closest")
    c = nodes.median_critique([with_score(3, critique="also close", testable=2), near, far])
    assert c.critique == "closest"


def test_judge_runs_samples_in_parallel_and_counts_every_call(monkeypatch):
    calls = []

    def fake(system, user, schema):
        obs.record_usage(100, 20)
        calls.append(schema)
        return critique(4)

    monkeypatch.setattr(nodes, "structured", fake)
    token = obs._usage.set({"input_tokens": 0, "output_tokens": 0, "llm_calls": 0})
    try:
        c = nodes.judge(STORY.model_dump(), samples=3)
        usage = obs._usage.get()
    finally:
        obs._usage.reset(token)
    assert len(calls) == 3 and c.passed
    # the threads' token counts land in the node's log totals
    assert usage == {"input_tokens": 300, "output_tokens": 60, "llm_calls": 3}
