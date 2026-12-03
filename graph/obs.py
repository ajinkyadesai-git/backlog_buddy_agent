"""Observability: one structured JSON log line per node run (timing, tokens, score).

Lines go to logs/nodes.jsonl. LangSmith tracing is separate and needs no code:
set LANGSMITH_TRACING=true and LANGSMITH_API_KEY in .env and LangGraph sends traces.
"""
import json
import logging
import pathlib
import threading
import time
from contextvars import ContextVar

LOG_DIR = pathlib.Path(__file__).resolve().parent.parent / "logs"

_usage: ContextVar[dict] = ContextVar("usage", default=None)

logger = logging.getLogger("backlog_buddy")
logger.setLevel(logging.INFO)
logger.propagate = False


_handler_lock = threading.Lock()
_usage_lock = threading.Lock()


def _ensure_handler():
    # Lock: parallel eval runs used to race here and add several handlers,
    # which wrote every log line (and its token counts) more than once.
    with _handler_lock:
        if any(isinstance(h, logging.FileHandler) for h in logger.handlers):
            return
        LOG_DIR.mkdir(exist_ok=True)
        h = logging.FileHandler(LOG_DIR / "nodes.jsonl", encoding="utf-8")
        h.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(h)


def record_usage(input_tokens: int, output_tokens: int) -> None:
    """Called by the Claude helper after every API call; adds to the current node's totals."""
    u = _usage.get()
    if u is not None:
        with _usage_lock:  # the judge's parallel samples share one node's totals
            u["input_tokens"] += input_tokens or 0
            u["output_tokens"] += output_tokens or 0
            u["llm_calls"] += 1


def logged(name: str, fn):
    """Wrap a node so every run writes one JSON log line, including on failure."""

    def wrapper(state, config=None):  # no functools.wraps: LangGraph must see the `config` param
        _ensure_handler()
        token = _usage.set({"input_tokens": 0, "output_tokens": 0, "llm_calls": 0})
        t0 = time.perf_counter()
        status, update = "ok", {}
        try:
            update = fn(state, config) if _takes_config(fn) else fn(state)
            return update
        except Exception as e:
            status = f"error: {type(e).__name__}: {e}"
            raise
        finally:
            entry = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "run_id": ((config or {}).get("configurable") or {}).get("thread_id"),
                "node": name,
                "status": status,
                "ms": round((time.perf_counter() - t0) * 1000),
                **_usage.get(),
                "revision_count": (update or {}).get("revision_count", state.get("revision_count")),
            }
            for key in ("score", "passed", "issue_url"):
                if update and key in update:
                    entry[key] = update[key]
            logger.info(json.dumps(entry))
            _usage.reset(token)

    wrapper.__name__ = name
    return wrapper


def _takes_config(fn) -> bool:
    import inspect
    return "config" in inspect.signature(fn).parameters
