"""How consistent is the LLM judge? Score the SAME stories several times and compare.

    python evals/judge_consistency.py --make-fixtures   # once: draft fixed stories, save them
    python evals/judge_consistency.py --runs 5 --label before

The stories never change between runs, so any difference in scores is judge noise.
Reports, per story: how often it passed, the spread of the average score, and how many
of the 9 criteria ever changed score. Writes evals/judge_consistency_<label>.json.
"""
import argparse
import json
import pathlib
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from graph import nodes  # noqa: E402
from graph.state import RUBRIC_CRITERIA  # noqa: E402

FIXTURES = ROOT / "evals" / "judge_fixtures.json"
# The three tickets the judge failed in the 18-ticket run, plus three it passed.
FIXTURE_IDS = ["E07", "E10", "H06", "E01", "E03", "H02"]


def make_fixtures():
    tickets = {json.loads(l)["id"]: json.loads(l) for l in (ROOT / "evals" / "tickets.jsonl").read_text().splitlines() if l.strip()}

    def draft_one(tid):
        t = tickets[tid]
        state = {"raw_report": t["report"], "area": t["area"], "tags": t["tags"]}
        state.update(nodes.parse(state))
        return {"id": tid, "story": nodes.draft(state)["draft_story"]}

    with ThreadPoolExecutor(6) as pool:
        fixtures = list(pool.map(draft_one, FIXTURE_IDS))
    FIXTURES.write_text(json.dumps(fixtures, indent=2))
    print(f"wrote {len(fixtures)} stories to {FIXTURES.relative_to(ROOT)}")


def measure(runs: int, label: str):
    fixtures = json.loads(FIXTURES.read_text())
    jobs = [(f, i) for f in fixtures for i in range(runs)]
    with ThreadPoolExecutor(3) as pool:  # x JUDGE_SAMPLES calls each; stays under the concurrency limit
        scored = list(pool.map(lambda job: nodes.judge(job[0]["story"]), jobs))

    rows, report = [], []
    for k, f in enumerate(fixtures):
        cs = scored[k * runs:(k + 1) * runs]
        avgs = [c.average for c in cs]
        passes = sum(c.passed for c in cs)
        unstable = [c for c in RUBRIC_CRITERIA if len({x.scores()[c] for x in cs}) > 1]
        rows.append({
            "id": f["id"], "passes": passes, "runs": runs,
            "avg_min": min(avgs), "avg_max": max(avgs), "avg_stdev": round(statistics.pstdev(avgs), 3),
            "unstable_criteria": unstable,
            "scores": [c.scores() for c in cs],
        })
        report.append(f"| {f['id']} | {passes}/{runs} | {min(avgs)}–{max(avgs)} | {len(unstable)}/9 ({', '.join(unstable) or '-'}) |")

    flips = sum(0 < r["passes"] < runs for r in rows)
    changes = sum(len(r["unstable_criteria"]) for r in rows)
    summary = (f"**{label}**: {flips}/{len(rows)} stories got different pass/fail verdicts across {runs} runs; "
               f"{changes}/{9 * len(rows)} criterion scores changed between runs; "
               f"mean spread of the average score {statistics.mean(r['avg_max'] - r['avg_min'] for r in rows):.2f}.")
    md = "\n".join([summary, "", "| Story | Passed | Average score range | Criteria that changed |", "|---|---|---|---|", *report])
    print(md)
    (ROOT / "evals" / f"judge_consistency_{label}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=2))
    (ROOT / "evals" / f"judge_consistency_{label}.md").write_text(md + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--make-fixtures", action="store_true")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--label", default="run")
    a = ap.parse_args()
    make_fixtures() if a.make_fixtures else measure(a.runs, a.label)
