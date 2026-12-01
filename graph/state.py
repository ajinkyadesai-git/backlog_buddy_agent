"""Explicit graph state and the structured-output schemas the nodes produce."""
from typing import List, Optional, TypedDict

from pydantic import BaseModel, Field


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


class DraftStory(BaseModel):
    """Sprint-ready user story. Same fields as the v1 StoryModel."""
    story_title: str
    user_story: str = Field(description="As a <user>, I want <goal> so that <benefit>")
    acceptance_criteria: List[str] = Field(description="Given/When/Then statements, at least 2")
    labels: List[str]
    estimate_points: int = Field(description="Fibonacci story points: 1, 2, 3, 5, 8 or 13")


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
    revision_count: int
    # human-in-the-loop
    approved: Optional[bool]
    issue_url: Optional[str]
