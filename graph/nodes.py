"""LangGraph nodes. Each takes the state and returns only the keys it updates."""
import json
import pathlib
import re

from app.models import StoryModel
from graph.llm import structured
from graph.state import DraftStory, ParsedTicket, StoryState
from tools.metrics import summarize_metrics
from tools.similar import SimilarSearch

ROOT = pathlib.Path(__file__).resolve().parent.parent
STYLE_GUIDE = (ROOT / "docs" / "style_guide.md").read_text(encoding="utf-8")

# Prompts ported from app/agent.py (v1), with JSON-format instructions removed:
# structured outputs now enforce the schema.
PARSE_SYS = (
    "You are a senior PM agent. Read a messy issue report and extract the facts needed "
    "to write a user story. Do not invent details that are not in the report."
)
DRAFT_SYS = (
    "You are a senior PM. Turn the parsed ticket into one INVEST user story that follows "
    "the style guide. Acceptance criteria must be testable Given/When/Then statements."
)

_similar = None


def redact(text: str) -> str:
    text = re.sub(r"\b[\w\.-]+@[\w\.-]+\.\w{2,}\b", "[redacted-email]", text)
    text = re.sub(r"\+?\d[\d\-\s\(\)]{8,}\d", "[redacted-phone]", text)
    return text


def parse(state: StoryState) -> dict:
    """Extract structure from the raw report, then gather context with the v1 tools."""
    global _similar
    report = redact(state["raw_report"])
    user = f"Ticket:\n{report}\nArea: {state.get('area', '')}\nTags: {state.get('tags', '')}"
    parsed = structured(PARSE_SYS, user, ParsedTicket)

    if _similar is None:
        _similar = SimilarSearch(str(ROOT / "data" / "past_tickets.csv"))
    similars = _similar.topk(parsed.search_query, k=3)
    metrics = summarize_metrics(str(ROOT / "data" / "metrics.csv"), feature=parsed.feature)

    return {"parsed": parsed.model_dump(), "similar_tickets": similars, "metrics": metrics}


def draft(state: StoryState) -> dict:
    """Write the first story draft from the parsed ticket and tool context."""
    user = json.dumps(
        {
            "instruction": "Create INVEST story.",
            "ticket": state["parsed"],
            "tool_outputs": {"similars": state["similar_tickets"], "metrics": state["metrics"]},
            "style_guide": STYLE_GUIDE,
        },
        indent=2,
    )
    story = structured(DRAFT_SYS, user, DraftStory)
    StoryModel(**story.model_dump())  # enforce v1 business rules (e.g. >= 2 acceptance criteria)
    return {"draft_story": story.model_dump(), "revision_count": 0}
