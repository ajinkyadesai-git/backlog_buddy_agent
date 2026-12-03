"""Human-in-the-loop and logging tests. Claude and GitHub are faked: free and offline."""
import json
import uuid

import pytest

import graph.nodes as nodes
import graph.obs as obs
from graph.build import build_graph
from tests.test_reflect_loop import PARSED, STORY, critique

from graph.state import ParsedTicket, Story


@pytest.fixture
def setup(monkeypatch, tmp_path):
    def fake(system, user, schema):
        obs.record_usage(100, 20)
        if schema is ParsedTicket:
            return PARSED
        if schema is Story:
            return STORY
        return critique(5)

    gh_calls = []
    monkeypatch.setattr(nodes, "structured", fake)
    monkeypatch.setattr("tools.github_api.create_issue",
                        lambda *a, **k: gh_calls.append(a) or "https://github.com/x/y/issues/1")
    # send logs to a temp file
    for h in list(obs.logger.handlers):
        obs.logger.removeHandler(h)
    monkeypatch.setattr(obs, "LOG_DIR", tmp_path)
    yield gh_calls, tmp_path
    for h in list(obs.logger.handlers):
        obs.logger.removeHandler(h)


def run_to_pause(dry_run=True):
    g = build_graph()
    config = {"configurable": {"thread_id": uuid.uuid4().hex, "dry_run": dry_run}}
    g.invoke({"raw_report": "2fa broken"}, config)
    return g, config


def test_pauses_before_create_issue(setup):
    g, config = run_to_pause()
    snap = g.get_state(config)
    assert snap.next == ("create_issue",)
    assert "issue_url" not in snap.values


def test_approve_dry_run_does_not_call_github(setup):
    gh_calls, _ = setup
    g, config = run_to_pause(dry_run=True)
    g.update_state(config, {"approved": True})
    final = g.invoke(None, config)
    assert final["issue_url"].startswith("DRY-RUN")
    assert gh_calls == []


def test_approve_live_calls_github(setup):
    gh_calls, _ = setup
    g, config = run_to_pause(dry_run=False)
    g.update_state(config, {"approved": True})
    final = g.invoke(None, config)
    assert final["issue_url"] == "https://github.com/x/y/issues/1"
    assert len(gh_calls) == 1


def test_reject_creates_nothing(setup):
    gh_calls, _ = setup
    g, config = run_to_pause(dry_run=False)
    g.update_state(config, {"approved": False})
    final = g.invoke(None, config)
    assert final["issue_url"] is None
    assert gh_calls == []


def test_human_edit_is_what_gets_filed(setup):
    g, config = run_to_pause()
    edited = {**STORY.model_dump(), "title": "Edited by a human"}
    g.update_state(config, {"draft_story": edited, "approved": True})
    final = g.invoke(None, config)
    assert final["draft_story"]["title"] == "Edited by a human"


def test_one_json_log_line_per_node(setup):
    _, log_dir = setup
    g, config = run_to_pause()
    lines = [json.loads(l) for l in (log_dir / "nodes.jsonl").read_text().splitlines()]
    assert [l["node"] for l in lines] == ["parse", "draft", "reflect"]
    reflect = lines[-1]
    # the judge samples 3 times per reflect; the log line counts all of them
    assert reflect["input_tokens"] == 300 and reflect["output_tokens"] == 60 and reflect["llm_calls"] == 3
    assert reflect["score"] == 5.0 and reflect["status"] == "ok"
    assert reflect["run_id"] == config["configurable"]["thread_id"]


def test_parallel_runs_log_each_node_once(setup):
    """Regression: parallel runs raced in handler setup and duplicated log lines."""
    from concurrent.futures import ThreadPoolExecutor
    _, log_dir = setup
    with ThreadPoolExecutor(8) as pool:
        configs = [c for _, c in pool.map(lambda _: run_to_pause(), range(8))]
    lines = [json.loads(l) for l in (log_dir / "nodes.jsonl").read_text().splitlines()]
    assert len(lines) == 8 * 3  # parse, draft, reflect per run
    for c in configs:
        mine = [l for l in lines if l["run_id"] == c["configurable"]["thread_id"]]
        assert [l["node"] for l in mine] == ["parse", "draft", "reflect"]
