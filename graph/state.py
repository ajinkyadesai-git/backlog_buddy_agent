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
    score: Optional[float]
    revision_count: int
    # human-in-the-loop
    approved: Optional[bool]
    issue_url: Optional[str]
