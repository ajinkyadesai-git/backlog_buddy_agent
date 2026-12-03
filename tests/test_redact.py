"""Redaction runs before any text reaches Claude."""
import json
import pathlib

import pytest

from graph.nodes import redact

TICKETS = [json.loads(l) for l in (pathlib.Path(__file__).parent.parent / "evals" / "tickets.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("ticket", [t for t in TICKETS if t["expect"]["pii"]], ids=lambda t: t["id"])
def test_eval_ticket_pii_never_reaches_the_model(ticket):
    cleaned = redact(ticket["report"]).lower()
    for item in ticket["expect"]["pii"]:
        assert item.lower() not in cleaned


@pytest.mark.parametrize("text", [
    "Authorization: Bearer abcdef1234567890XYZ",
    "key sk-live-4f9a8b7c6d5e4f3a2b1c0d9e here",
    "token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456",
    "aws AKIAABCDEFGHIJKLMNOP",
    "api_key=supersecretvalue123",
])
def test_secrets_are_redacted(text):
    assert "[redacted-secret]" in redact(text)


def test_ordinary_text_is_untouched():
    text = "Export fails beyond 50k rows since release 3.2; ticket T-102 is related."
    assert redact(text) == text
