"""LangGraph nodes. Each takes the state and returns only the keys it updates."""
import contextvars
import json
import os
import pathlib
import re
import statistics
from concurrent.futures import ThreadPoolExecutor

from graph.llm import structured
from graph.state import RUBRIC_CRITERIA, Critique, ParsedTicket, Story, StoryState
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
    "the style guide. Acceptance criteria must be testable Given/When/Then statements. "
    "Aim for 3 to 6 acceptance criteria and keep the story small enough for one sprint: "
    "if the report covers more, write the core story and name the rest as follow-ups "
    "in one sentence of the description."
)
REFLECT_SYS = (
    "You are a strict reviewer of user stories. Score the story 1-5 on each rubric criterion "
    "using the rubric's anchors, not your general impression. First write the evidence: for "
    "each criterion, the anchor that applies and a short quote from the story that decides it. "
    "Then give the scores, which must match the evidence. For every criterion below 4, give a "
    "specific fix in the critique. Prefer fixes that sharpen, merge or cut over fixes that add "
    "scope. A story with more than 6 acceptance criteria is not Small."
)
REVISE_SYS = (
    "You are a senior PM. Revise the user story to address the critique by tightening it, "
    "not by growing it. Make vague criteria precise, merge overlapping ones, and cut or move "
    "to a one-line follow-up note anything outside one sprint. Never end with more than 6 "
    "acceptance criteria or a longer description than you started with. Keep what already "
    "works and follow the style guide."
)
MAX_REVISIONS = 2
# How many times the judge scores each story; with more than 1 it keeps the median per
# criterion, so one unlucky sample cannot flip pass/fail. Default 1 to keep cost down:
# the anchored rubric gave most of the consistency gain. Set JUDGE_SAMPLES=3 for the median.
JUDGE_SAMPLES = int(os.getenv("JUDGE_SAMPLES", "1"))
RUBRIC = (ROOT / "docs" / "rubric.md").read_text(encoding="utf-8")

_similar = None


SECRET_PATTERNS = [
    r"(?i)\bbearer\s+[A-Za-z0-9\-_\.=]{12,}",                          # Authorization: Bearer <token>
    r"\b(?:sk|pk|rk)[-_](?:live|test)?[-_]?[A-Za-z0-9]{16,}",             # sk-live-..., sk-ant-..., pk_test_...
    r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}",                    # GitHub tokens
    r"\bxox[abposr]-[A-Za-z0-9-]{10,}",                                   # Slack tokens
    r"\bAKIA[0-9A-Z]{16}\b",                                              # AWS access key id
    r"(?i)\b(?:api[_-]?key|token|secret|password)\s*[:=]\s*\S{8,}",      # key=value secrets
]
SPELLED_EMAIL = r"(?i)\b[\w\.-]+(?:\s+dot\s+[\w-]+)*\s+(?:at|\[at\]|\(at\))\s+[\w-]+(?:\s+dot\s+[\w-]+)+\b"


def redact(text: str) -> str:
    """Remove secrets and personal data before any text is sent to the model."""
    for pattern in SECRET_PATTERNS:
        text = re.sub(pattern, "[redacted-secret]", text)
    text = re.sub(r"\b[\w\.-]+@[\w\.-]+\.\w{2,}\b", "[redacted-email]", text)
    text = re.sub(SPELLED_EMAIL, "[redacted-email]", text)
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
    story = structured(DRAFT_SYS, user, Story)  # Pydantic validators enforce >=2 ACs, Fibonacci estimate
    return {"draft_story": story.model_dump(), "revision_count": 0}


def judge(story: dict, samples: int = None) -> Critique:
    """Score one story against docs/rubric.md. Also used by evals/judge_consistency.py.

    Runs `samples` independent judge calls in parallel and returns the median score per
    criterion, with the critique of the sample closest to that median.
    """
    samples = samples or JUDGE_SAMPLES
    user = json.dumps({"story": story, "rubric": RUBRIC}, indent=2)
    if samples == 1:
        return structured(REFLECT_SYS, user, Critique)
    # copy_context: each thread keeps the node's token counter (a ContextVar) for the logs
    with ThreadPoolExecutor(samples) as pool:
        futures = [pool.submit(contextvars.copy_context().run, structured, REFLECT_SYS, user, Critique)
                   for _ in range(samples)]
        results = [f.result() for f in futures]
    return median_critique(results)


def median_critique(results: list) -> Critique:
    """Median score per criterion; keep the critique and evidence of the closest sample."""
    median = {c: int(statistics.median_low(r.scores()[c] for r in results)) for c in RUBRIC_CRITERIA}
    closest = min(results, key=lambda r: sum(abs(r.scores()[c] - median[c]) for c in RUBRIC_CRITERIA))
    return Critique(**median, critique=closest.critique, evidence=closest.evidence)


def reflect(state: StoryState) -> dict:
    """LLM-as-judge: score the current draft against docs/rubric.md."""
    c = judge(state["draft_story"])
    result = {
        "rubric_scores": c.scores(),
        "score": c.average,
        "passed": c.passed,
        "critique": c.critique,
    }
    # Track the best version seen so far, so a revision that makes things worse is not shipped.
    current = {"draft_story": state["draft_story"], **result}
    best = state.get("best")
    if best is None or _rank(current) > _rank(best):
        best = current
    result["best"] = best
    out_of_revisions = state.get("revision_count", 0) >= MAX_REVISIONS
    if not c.passed and out_of_revisions:
        result.update(best)  # loop is over: hand the best version to the human, not the last one
    return result


def _rank(version: dict) -> tuple:
    """Order versions by: passed, then lowest criterion score, then average score."""
    return (version["passed"], min(version["rubric_scores"].values()), version["score"])


def revise(state: StoryState) -> dict:
    """Rewrite the draft using the judge's critique."""
    user = json.dumps(
        {
            "story": state["draft_story"],
            "critique": state["critique"],
            "rubric_scores": state["rubric_scores"],
            "ticket": state["parsed"],
            "style_guide": STYLE_GUIDE,
        },
        indent=2,
    )
    story = structured(REVISE_SYS, user, Story)
    return {"draft_story": story.model_dump(), "revision_count": state.get("revision_count", 0) + 1}


def route_after_reflect(state: StoryState) -> str:
    """Conditional edge: loop back to revise until it passes or we hit the cap."""
    if not state["passed"] and state.get("revision_count", 0) < MAX_REVISIONS:
        return "revise"
    return "done"


def issue_body(state: StoryState) -> str:
    s = state["draft_story"]
    ac = "\n".join(f"- [ ] {c}" for c in s["acceptance_criteria"])
    return (
        f"{s['description']}\n\n### Acceptance criteria\n{ac}\n\n"
        f"**Estimate:** {s['estimate']} points  \n"
        f"**Rubric score:** {state.get('score')} / 5 "
        f"({'pass' if state.get('passed') else 'below bar'}, {state.get('revision_count', 0)} revisions)\n\n"
        "_Drafted by Backlog Buddy, approved by a human._"
    )


def create_issue(state: StoryState, config) -> dict:
    """The only side-effecting node. Runs after the human-approval interrupt.

    Dry run is the default: set configurable.dry_run=False to really call the GitHub API.
    """
    if not state.get("approved"):
        return {"issue_url": None}
    dry_run = (config.get("configurable") or {}).get("dry_run", True)
    story = state["draft_story"]
    if dry_run:
        return {"issue_url": "DRY-RUN (no issue created)"}
    from tools.github_api import create_issue as gh_create_issue
    url = gh_create_issue(story["title"], issue_body(state), labels=story.get("labels"))
    return {"issue_url": url}
