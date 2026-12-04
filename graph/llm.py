"""Thin Claude wrapper: one call in, one validated Pydantic object out."""
import os
from typing import Type, TypeVar

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel

from graph.obs import record_usage

load_dotenv()

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
EFFORT = os.getenv("CLAUDE_EFFORT", "medium")

_client = None
T = TypeVar("T", bound=BaseModel)


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        # reads ANTHROPIC_API_KEY; extra retries (with backoff) ride out 429s from parallel judge samples
        _client = anthropic.Anthropic(max_retries=6)
    return _client


def structured(system: str, user: str, schema: Type[T]) -> T:
    """Call Claude with a JSON-schema-constrained output and return the parsed model."""
    resp = client().beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_format=schema,
        output_config={"effort": EFFORT},
        # If the primary model declines, the API retries on a fallback model in the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    record_usage(resp.usage.input_tokens, resp.usage.output_tokens)
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the request: {resp.stop_details}")
    if resp.parsed_output is None:
        raise RuntimeError(f"No structured output (stop_reason={resp.stop_reason})")
    return resp.parsed_output
