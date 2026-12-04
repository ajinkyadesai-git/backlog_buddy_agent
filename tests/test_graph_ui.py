"""Smoke test for the Streamlit demo UI in offline mode: run, pause, approve. Free, no API key."""
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

import app.offline_llm as offline  # noqa: E402


def test_ui_runs_graph_pauses_and_approves(monkeypatch):
    monkeypatch.setattr(offline, "DELAY_S", 0)
    at = AppTest.from_file("../app/graph_ui.py", default_timeout=60).run()
    assert not at.exception

    at.button[0].click().run()  # Run the graph
    assert not at.exception
    assert any("paused before `create_issue`" in w.value for w in at.warning)
    path = next(m.value for m in at.markdown if "Path taken" in m.value)
    assert "reflect (3.11, fail) → revise → reflect (4.78, pass)" in path

    next(b for b in at.button if "Approve" in b.label).click().run()
    assert not at.exception
    assert any("DRY-RUN" in s.value for s in at.success)
