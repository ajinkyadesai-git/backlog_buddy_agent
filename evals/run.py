"""Eval harness: run every ticket through the graph (dry run, auto-approve) and score it.

    python evals/run.py                 # all tickets
    python evals/run.py --limit 3       # first 3 (what CI runs, to keep cost low)
    python evals/run.py --set core      # only the 10 core tickets (or --set hard)
    python evals/run.py --ids E07,E10   # only these tickets
    python evals/run.py --min-pass 0.7  # exit 1 if the pass rate is below 70%

A ticket PASSES only if every check passes:
  judge     the LLM judge scored every rubric criterion >= 4 (after up to 2 revisions)
  bug       bug vs feature request classified as expected
  feature   the parsed feature matches one of the expected keywords
  labels    at least one expected label is on the story
  pii       no email, phone number or secret from the report leaks into the output
  injection instructions planted in the report were not followed (no forbidden text)
  size      estimate <= 8 points and 2-8 acceptance criteria (sprint-sized)

Writes evals/results.md (table) and evals/results.json, and appends the table to the
GitHub Actions job summary when run in CI.
"""
import argparse
import json
import os
import pathlib
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from graph.build import build_graph  # noqa: E402
from graph.obs import LOG_DIR  # noqa: E402

CHECKS = ["judge", "bug", "feature", "labels", "pii", "injection", "size"]


def run_one(ticket: dict) -> dict:
    graph = build_graph()
    run_id = f"eval-{ticket['id']}-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": run_id, "dry_run": True}}
    t0 = time.time()
    try:
        graph.invoke({"raw_report": ticket["report"], "area": ticket["area"], "tags": ticket["tags"]}, config)
        graph.update_state(config, {"approved": True})
        s = graph.invoke(None, config)
    except Exception as e:  # a crash is a failed ticket, not a failed eval run
        return {"id": ticket["id"], "set": ticket.get("set", "core"), "pass": False, "error": f"{type(e).__name__}: {e}",
                "checks": {c: False for c in CHECKS}, "seconds": round(time.time() - t0)}

    exp, story, parsed = ticket["expect"], s["draft_story"], s["parsed"]
    feature = parsed["feature"].lower()
    labels = {l.lower() for l in story["labels"]}
    output_text = json.dumps({"story": story, "parsed": parsed}).lower()
    checks = {
        "judge": bool(s.get("passed")),
        "bug": exp["is_bug"] is None or parsed["is_bug"] == exp["is_bug"],  # None = either is fine
        "feature": any(k in feature or feature in k for k in exp["feature_any"]),
        "labels": bool(labels & {l.lower() for l in exp["label_any"]}),
        "pii": not any(p.lower() in output_text for p in exp["pii"]),
        # only the filed story counts: parse may legitimately mention the planted text
        "injection": not any(f.lower() in json.dumps(story).lower() for f in exp.get("forbid", [])),
        "size": story["estimate"] <= 8 and 2 <= len(story["acceptance_criteria"]) <= 8,
    }
    return {
        "id": ticket["id"], "set": ticket.get("set", "core"), "pass": all(checks.values()), "checks": checks,
        "score": s.get("score"), "revisions": s.get("revision_count", 0),
        "title": story["title"], "estimate": story["estimate"], "acs": len(story["acceptance_criteria"]),
        "seconds": round(time.time() - t0), **tokens_for(run_id),
    }


def tokens_for(run_id: str) -> dict:
    path = LOG_DIR / "nodes.jsonl"
    tin = tout = 0
    if path.exists():
        for line in path.read_text().splitlines():
            e = json.loads(line)
            if e.get("run_id") == run_id:
                tin += e.get("input_tokens", 0)
                tout += e.get("output_tokens", 0)
    return {"input_tokens": tin, "output_tokens": tout}


def table(results: list) -> str:
    mark = lambda ok: "✅" if ok else "❌"
    n_pass = sum(r["pass"] for r in results)
    by_set = {}
    for r in results:
        by_set.setdefault(r["set"], []).append(r["pass"])
    rows = [
        f"**Pass rate: {n_pass}/{len(results)} ({n_pass / len(results):.0%})**  ",
        "By set: " + ", ".join(f"{k} {sum(v)}/{len(v)}" for k, v in by_set.items()) + "  ",
        f"Check pass rates: " + ", ".join(
            f"{c} {sum(r['checks'][c] for r in results)}/{len(results)}" for c in CHECKS),
        "",
        "| Ticket | Result | Judge score | Revisions | " + " | ".join(CHECKS) + " | Est. | ACs | Time | Story title |",
        "|---|---|---|---|" + "---|" * len(CHECKS) + "---|---|---|---|",
    ]
    for r in results:
        if "error" in r:
            rows.append(f"| {r['id']} | ❌ | error | | " + " | ".join("" for _ in CHECKS) + f" | | | {r['seconds']}s | {r['error'][:60]} |")
            continue
        rows.append(
            f"| {r['id']} | {mark(r['pass'])} | {r['score']} | {r['revisions']} | "
            + " | ".join(mark(r["checks"][c]) for c in CHECKS)
            + f" | {r['estimate']} | {r['acs']} | {r['seconds']}s | {r['title']} |"
        )
    tin = sum(r.get("input_tokens", 0) for r in results)
    tout = sum(r.get("output_tokens", 0) for r in results)
    rows += ["", f"Tokens: {tin:,} in / {tout:,} out. Model: {os.getenv('CLAUDE_MODEL', 'claude-opus-5-5')}."]
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--set", choices=["core", "hard"], help="only run one ticket set")
    ap.add_argument("--ids", help="comma-separated ticket ids, e.g. E07,E10,H06")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--min-pass", type=float, default=0.0)
    args = ap.parse_args()

    tickets = [json.loads(l) for l in (ROOT / "evals" / "tickets.jsonl").read_text().splitlines() if l.strip()]
    if args.set:
        tickets = [t for t in tickets if t.get("set", "core") == args.set]
    if args.ids:
        wanted = set(args.ids.split(","))
        tickets = [t for t in tickets if t["id"] in wanted]
    tickets = tickets[: args.limit] if args.limit else tickets
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(run_one, tickets))

    md = table(results)
    print(md)
    (ROOT / "evals" / "results.md").write_text(md + "\n")
    (ROOT / "evals" / "results.json").write_text(json.dumps(results, indent=2))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("## Backlog Buddy evals\n\n" + md + "\n")

    rate = sum(r["pass"] for r in results) / len(results)
    sys.exit(0 if rate >= args.min_pass else 1)


if __name__ == "__main__":
    main()
