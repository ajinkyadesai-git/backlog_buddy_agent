"""Run the LangGraph pipeline on one ticket.

    python run_graph.py                     # built-in sample ticket
    python run_graph.py path/to/ticket.txt  # your own report
"""
import json
import sys
import time

from graph.build import build_graph

SAMPLE = (
    "hey, so our android folks keep getting 'code expired' when they type the 2FA code, "
    "even if they type it like 5 seconds after it arrives. iOS seems fine?? happened to "
    "me twice this morning. customer jane.doe@acme.com escalated, call her at +1 415 555 0199. "
    "pls fix asap, people are locked out"
)


def main():
    report = open(sys.argv[1], encoding="utf-8").read() if len(sys.argv) > 1 else SAMPLE
    graph = build_graph()
    t0 = time.time()
    for step in graph.stream({"raw_report": report, "area": "Auth", "tags": "android,2fa"}):
        for node, update in step.items():
            print(f"\n=== {node} ({time.time() - t0:.1f}s) ===")
            print(json.dumps(update, indent=2, default=str))


if __name__ == "__main__":
    main()
