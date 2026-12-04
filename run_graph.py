"""Backlog Buddy CLI: messy ticket in, approved GitHub issue out.

    python run_graph.py                        # sample ticket, dry run (no issue created)
    python run_graph.py path/to/ticket.txt     # your own report
    python run_graph.py --live                 # really create the GitHub issue on approval
    python run_graph.py --yes                  # auto-approve (non-interactive demos and evals)

The graph pauses before create_issue. You approve, edit or reject, then it resumes.
Per-node logs (timing, tokens, score) are appended to logs/nodes.jsonl.
"""
import argparse
import json
import os
import subprocess
import tempfile
import time
import uuid

from pydantic import ValidationError

from graph.build import build_graph
from graph.state import Story

SAMPLE = (
    "hey, so our android folks keep getting 'code expired' when they type the 2FA code, "
    "even if they type it like 5 seconds after it arrives. iOS seems fine?? happened to "
    "me twice this morning. customer jane.doe@acme.com escalated, call her at +1 415 555 0199. "
    "pls fix asap, people are locked out"
)


def show_story(state):
    s = state["draft_story"]
    print("\n" + "=" * 70)
    print(f"  {s['title']}   [{s['estimate']} pts]  labels: {', '.join(s['labels'])}")
    print("=" * 70)
    print(s["description"])
    print("\nAcceptance criteria:")
    for i, c in enumerate(s["acceptance_criteria"], 1):
        print(f"  {i}. {c}")
    verdict = "PASS" if state.get("passed") else "below bar"
    print(f"\nJudge: {state.get('score')} / 5 ({verdict}) after {state.get('revision_count', 0)} revision(s)")
    if not state.get("passed") and state.get("critique"):
        print("Open critique:", state["critique"][:500] + ("..." if len(state["critique"]) > 500 else ""))


def edit_in_editor(story: dict) -> dict:
    """Open the story as JSON in $EDITOR; re-validate with the Story schema."""
    with tempfile.NamedTemporaryFile("w+", suffix=".json", delete=False) as f:
        json.dump(story, f, indent=2)
        path = f.name
    while True:
        subprocess.call([os.environ.get("EDITOR", "nano"), path])
        try:
            return Story(**json.load(open(path))).model_dump()
        except (ValidationError, json.JSONDecodeError) as e:
            print(f"Invalid story: {e}\nPress Enter to edit again.")
            input()


def ask_human(state) -> dict:
    """Returns the state update that records the person's decision."""
    while True:
        choice = input("\n[a]pprove  [e]dit  [r]eject > ").strip().lower()
        if choice == "a":
            return {"approved": True}
        if choice == "r":
            return {"approved": False}
        if choice == "e":
            edited = edit_in_editor(state["draft_story"])
            return {"draft_story": edited, "approved": True}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ticket", nargs="?")
    ap.add_argument("--live", action="store_true", help="create the issue on GitHub (default: dry run)")
    ap.add_argument("--yes", action="store_true", help="auto-approve")
    args = ap.parse_args()

    report = open(args.ticket, encoding="utf-8").read() if args.ticket else SAMPLE
    graph = build_graph()
    run_id = uuid.uuid4().hex[:8]
    config = {"configurable": {"thread_id": run_id, "dry_run": not args.live}}

    t0 = time.time()
    for step in graph.stream({"raw_report": report, "area": "Auth", "tags": "android,2fa"}, config):
        for node in step:
            if node != "__interrupt__":
                print(f"  {node:<12} done at {time.time() - t0:5.1f}s")

    snapshot = graph.get_state(config)
    print(f"\nPaused before: {snapshot.next}   (run {run_id})")
    show_story(snapshot.values)

    decision = {"approved": True} if args.yes else ask_human(snapshot.values)
    graph.update_state(config, decision)
    final = graph.invoke(None, config)  # resume from the checkpoint

    if final.get("approved"):
        print(f"\nApproved. Issue: {final.get('issue_url')}")
    else:
        print("\nRejected. Nothing was sent to GitHub.")
    print(f"Node logs: logs/nodes.jsonl (run_id={run_id})")


if __name__ == "__main__":
    main()
