"""Explicit graph state and the structured-output schemas the nodes produce."""
from typing import List, Optional, TypedDict

from pydantic import BaseModel, Field, field_validator


# ---------- LLM output schemas (validated by Pydantic via Claude structured outputs) ----------

class ParsedTicket(BaseModel):
    """What the parse node extracts from a messy issue report."""
    summary: str = Field(description="One-sentence restatement of the problem or request")
    user_type: str = Field(description="Who is affected, e.g. 'Android user', 'admin', 'power user'")
    problem: str = Field(description="What is going wrong or missing, in plain words")
    desired_outcome: str = Field(description="What the user wants to be able to do")
    feature: str = Field(description="Single product feature keyword, e.g. 'Export', '2FA', 'Bulk Edit'")
    search_query: str = Field(description="Short query for finding similar past tickets")
    is_bug: bool


class Story(BaseModel):
    """Sprint-ready user story."""
    title: str = Field(description="Short imperative title, under 80 characters")
    description: str = Field(description="'As a <user>, I want <goal> so that <benefit>' plus 1-2 sentences of context")
    acceptance_criteria: List[str] = Field(description="Testable Given/When/Then statements, at least 2")
    estimate: int = Field(description="Fibonacci story points: 1, 2, 3, 5, 8 or 13")
    labels: List[str] = Field(description="2-4 GitHub labels, e.g. 'bug', 'auth', 'android'")

    @field_validator("acceptance_criteria")
    @classmethod
    def at_least_two(cls, v):
        if len(v) < 2:
            raise ValueError("need at least 2 acceptance criteria")
        return v

    @field_validator("estimate")
    @classmethod
    def fibonacci(cls, v):
        if v not in (1, 2, 3, 5, 8, 13):
            raise ValueError("estimate must be a Fibonacci number")
        return v


RUBRIC_CRITERIA = (
    "independent", "negotiable", "valuable", "estimable", "small", "testable",
    "ac_clarity", "non_ambiguous", "outcome_focused",
)
PASS_THRESHOLD = 4  # docs/rubric.md: PASS if every criterion >= 4/5


class Critique(BaseModel):
    """LLM-as-judge output: one 1-5 score per rubric criterion plus actionable feedback."""
    # Field order is generation order: the judge writes its evidence before any score.
    evidence: str = Field(
        default="",
        description="One line per criterion, in rubric order: the anchor that applies and a short quote from the story that decides it",
    )
    independent: int
    negotiable: int
    valuable: int
    estimable: int
    small: int
    testable: int
    ac_clarity: int = Field(description="Acceptance criteria use clear Given/When/Then")
    non_ambiguous: int
    outcome_focused: int
    critique: str = Field(description="Specific, actionable fixes for every criterion scored below 4; empty if none")

    @field_validator(*RUBRIC_CRITERIA)
    @classmethod
    def one_to_five(cls, v):
        if not 1 <= v <= 5:
            raise ValueError("scores must be 1-5")
        return v

    def scores(self) -> dict:
        return {c: getattr(self, c) for c in RUBRIC_CRITERIA}

    @property
    def passed(self) -> bool:
        return min(self.scores().values()) >= PASS_THRESHOLD

    @property
    def average(self) -> float:
        return round(sum(self.scores().values()) / len(RUBRIC_CRITERIA), 2)


# ---------- Graph state ----------

class StoryState(TypedDict, total=False):
    # input
    raw_report: str
    area: str
    tags: str
    # parse
    parsed: dict
    similar_tickets: list
    metrics: dict
    # draft / reflect / revise
    draft_story: dict
    critique: Optional[str]
    score: Optional[float]          # average of the 9 rubric scores (1-5)
    rubric_scores: dict             # per-criterion scores from the judge
    passed: bool                    # every criterion >= 4
    best: dict                      # best-ranked version so far (story + its scores)
    revision_count: int
    # human-in-the-loop
    approved: Optional[bool]
    issue_url: Optional[str]
