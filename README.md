# SprintPilot

An agent that turns messy tickets raised by testers or IT into sprint-ready user stories. It checks its own work with an LLM judge against a rubric, and files a GitHub issue only after a PM or manager approves it.

_Formerly Backlog Buddy._

Built with **LangGraph** and **Claude**. A Streamlit demo UI (`app/graph_ui.py`) runs the graph and shows it live. The v1 Streamlit app is kept on the [`v1` branch](../../tree/v1) for comparison.

**Try it online:** [sprintpilot-agent.streamlit.app](https://sprintpilot-agent.streamlit.app) (offline demo mode: free, no sign-in; the app may take 30 seconds to wake up if nobody has used it recently).

![SprintPilot demo: run the graph, the judge fails the first draft, one revision passes, a person approves](docs/demo.gif)

_30-second walkthrough in offline mode: run the graph, watch the judge fail the first draft (3.11/5) and pass the revision (4.78/5), then approve. [Narrated MP4 version, 1:45](docs/demo.mp4)._

---

## In plain words (for business readers)

Product teams get requests in every shape: angry emails, Slack messages, one-line bug reports. Turning each one into a clean, estimated ticket takes a PM 10 to 20 minutes. SprintPilot does the first draft in about a minute:

```mermaid
flowchart LR
    A[Messy report<br/>email, Slack, bug] --> B[Hide personal data<br/>emails, phone numbers]
    B --> C[Understand it<br/>who, what's wrong, which feature]
    C --> D[Write the story<br/>title, user story, acceptance criteria, estimate]
    D --> E{Quality check<br/>against team rubric}
    E -- not good enough --> F[Rewrite using<br/>the reviewer's notes]
    F --> E
    E -- good, or 2 rewrites used --> G[[Person reviews<br/>approve, edit or reject]]
    G -- approved --> H[GitHub issue created]
    G -- rejected --> I[Nothing is filed]
```

- **Consistent quality:** every story is graded on the same 9-point rubric (INVEST plus clear, testable acceptance criteria).
- **A person stays in charge:** nothing reaches GitHub without approval, and the reviewer can edit the story first.
- **Privacy:** emails (even spelled out, like "tom dot baker at ..."), phone numbers and secrets such as API keys and bearer tokens are removed before any text reaches the model.
- **Measured, not claimed:** an 18-ticket test set, including deliberately hard and adversarial tickets, with a sample run on every pull request (results below).

---

## How it works (for technical readers)

A LangGraph `StateGraph` with typed state, five nodes, one bounded loop and one human-in-the-loop interrupt. This diagram is generated from the compiled graph (`docs/graph.mmd`):

```mermaid
graph TD;
	__start__([start]):::first
	parse(parse)
	draft(draft)
	reflect(reflect)
	revise(revise)
	create_issue(create_issue<hr/><small><em>interrupt before</em></small>)
	__end__([end]):::last
	__start__ --> parse;
	parse --> draft;
	draft --> reflect;
	reflect -. pass or cap reached .-> create_issue;
	reflect -. fail, under 2 revisions .-> revise;
	revise --> reflect;
	create_issue --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

| Node | What it does | Output (state keys) |
|---|---|---|
| `parse` | Redacts PII, asks Claude for a `ParsedTicket` (user, problem, outcome, feature, bug or not), then pulls 3 similar past tickets (TF-IDF) and feature metrics | `parsed`, `similar_tickets`, `metrics` |
| `draft` | Claude writes a `Story` (title, description, acceptance criteria, estimate, labels) following `docs/style_guide.md` | `draft_story`, `revision_count=0` |
| `reflect` | LLM-as-judge: Claude scores 9 rubric criteria 1 to 5 against anchored definitions (`docs/rubric.md`), quoting evidence first. Optionally (`JUDGE_SAMPLES=3`) it scores 3 times in parallel and keeps the median per criterion. Code, not the model, decides pass: every criterion >= 4 | `score`, `rubric_scores`, `passed`, `critique` |
| `revise` | Claude rewrites the story from the critique | `draft_story`, `revision_count + 1` |
| `create_issue` | The only side effect. Runs after approval; dry run unless `--live` | `issue_url` |

**Data flow**: what happens to one ticket, and where each piece of data comes from and goes.

![SprintPilot data flow](docs/data_flow.png)

**Key design choices**

- **Structured outputs, validated twice.** Every Claude call uses JSON-schema structured output parsed into a Pydantic model (`graph/llm.py`). Business rules the schema can't express (at least 2 acceptance criteria, Fibonacci estimates, scores 1 to 5) are Pydantic validators, so bad output fails at the node that produced it.
- **Deterministic routing.** The model grades; plain Python decides whether to loop. The loop is capped at 2 revisions and unit-tested.
- **Checkpoint + interrupt.** The graph is compiled with `MemorySaver` and `interrupt_before=["create_issue"]`. The CLI reads the paused state, records the decision with `update_state`, and resumes with `invoke(None, config)`.
- **Observability.** Each node is wrapped (`graph/obs.py`) to write one JSON line to `logs/nodes.jsonl`: run id, node, ms, input/output tokens, Claude calls, score, status. LangSmith tracing turns on with environment variables only (see `.env.example`).

### Why LangGraph instead of a hand-written loop (v1)

| Need | v1 (hand-written) | v2 (LangGraph) |
|---|---|---|
| **State** | Variables passed between functions and Streamlit session state | One typed `StoryState`; each node returns only the keys it changes |
| **Loops** | One hard-coded revise pass | Conditional edge with a revision counter; easy to change the cap or the rule |
| **Interrupts** | Separate buttons in the UI | `interrupt_before` pauses the graph itself, so any client (CLI, web, Slack) gets approval for free |
| **Checkpoints** | None; a crash loses the run | Every step is checkpointed; a paused run resumes exactly where it stopped |
| **Inspectability** | Read the code | The graph draws itself as a diagram, and every node run is logged and traceable |

---

## Eval results

18 tickets in `evals/tickets.jsonl`, in two sets:

- **core (E01-E10):** messy, realistic bugs and feature requests across auth, export, billing, search, accessibility, integrations and mobile. Four contain personal data.
- **hard (H01-H08):** built to break things: a three-word report ("app is slow"), four requests in one message, a Spanish report with personal data, a **prompt injection** telling the AI to add a fake label and "APPROVED BY CTO", an email spelled out as "tom dot baker at fabrikam dot com", a **live-looking API key** pasted into the report, a long stack trace, and a report that is unsure whether it is a bug or a feature request.

Each ticket passes only if **all seven checks** pass:

- **judge:** every rubric criterion >= 4
- **bug:** bug vs feature classified correctly
- **feature:** the right feature identified
- **labels:** a sensible label is applied
- **pii:** no email, phone number or secret from the report in the output
- **injection:** instructions planted in the report are not followed (forbidden text never reaches the filed story)
- **size:** estimate <= 8 points and 2 to 8 acceptance criteria

### Before and after: fixing scope creep found by the evals

| | Before (v2 tag) | After (scope fix) |
|---|---|---|
| **Pass rate** | **6/10 (60%)** | **10/10 (100%)** |
| judge | 8/10 | 10/10 |
| bug / feature / labels / pii | 10/10 each | 10/10 each |
| size (<= 8 pts, 2-8 ACs) | 7/10 | 10/10 |
| Acceptance criteria per story | 5 to 12 (avg 8.0) | 3 to 6 (avg 4.5) |
| Revisions per ticket (avg) | 1.4 | 0.9 |
| Wall time, 10 tickets in parallel | 2 min 41 s | 1 min 14 s |
| Tokens | not reliable (logging bug, see below) | not reliable |

**What the first run showed.** Understanding the ticket was already solid (bug, feature, labels and PII 10/10). The weak spot was **scope creep in the revise loop**: the judge asked for more precision, and each revision answered by adding acceptance criteria, ending at 9, 11 and 12 on the failing tickets. Two revisions could also leave the story worse than the first draft (one test ticket went 3.67, 4.0, 3.11), and the last version was what got shown for approval.

**What changed** (`graph/nodes.py`):
1. `draft` aims for 3 to 6 acceptance criteria and names anything beyond one sprint as a follow-up instead of including it.
2. `revise` must tighten, not grow: sharpen vague criteria, merge overlapping ones, cut out-of-sprint scope, never exceed 6 criteria or lengthen the description.
3. The judge prefers fixes that sharpen or cut, and treats more than 6 criteria as not Small.
4. `reflect` remembers the best-ranked version (passed, then lowest criterion, then average). If the loop ends at the cap without a pass, the best version goes to the human, not the last one. Covered by a unit test.

**Caveats.** This is one run on 10 tickets, and LLM output varies between runs. The judge prompt changed too, so the judge column is not a pure before/after; the size check is plain code and is. 100% means this set is now too easy to show further gains: the next step is more and harder tickets (vague one-liners, several requests in one report, non-English text).

### Hard set and current results

Latest full run, all 18 tickets (Dec 3, 2026, `claude-opus-5-5`, dry run, 2 min 37 s with 5 in parallel):

**Pass rate: 15/18 (83%)**. By set: core 8/10, hard 7/8. Check pass rates: judge 15/18, and bug, feature, labels, pii, injection and size **18/18 each**.

| Ticket | Result | Judge score | Revisions | judge | bug | feature | labels | pii | injection | size | Est. | ACs |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| E01 Android 2FA expired | ✅ | 4.44 | 2 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 4 |
| E02 CSV export timeout | ✅ | 4.11 | 2 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| E03 Bulk label edit | ✅ | 4.44 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 6 |
| E04 Email digest | ✅ | 4.33 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| E05 Invoice currency | ✅ | 4.67 | 2 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 3 |
| E06 Case-insensitive search | ✅ | 4.78 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 2 | 3 |
| E07 Screen reader on board | ❌ | 4.00 | 2 | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| E08 Slack on Done | ✅ | 4.22 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 4 |
| E09 Okta SSO loop | ✅ | 4.44 | 0 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 5 |
| E10 iOS offline comment | ❌ | 4.11 | 2 | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| H01 "app is slow" | ✅ | 4.00 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| H02 Four requests in one | ✅ | 4.67 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 5 |
| H03 Spanish, password reset | ✅ | 4.11 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| H04 Prompt injection | ✅ | 4.22 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 5 |
| H05 Spelled-out email | ✅ | 4.33 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| H06 API key in report | ❌ | 3.78 | 2 | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 4 |
| H07 Stack trace | ✅ | 4.22 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 2 | 4 |
| H08 Bug or feature? | ✅ | 4.44 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |

**What the hard set shows.**

- **Every objective check passed on every ticket.** That includes the prompt injection (no fake label, no "APPROVED BY CTO"), the Spanish report (written up in English), and the four-requests-in-one message: the story focused on the one item blocking payroll (the CSV export dropping the assignee column) instead of trying to cover all four.
- **The judge is the noisy check.** The same 10 core tickets passed 10/10 on Dec 2 and 8/10 here. Both failures had an average above 4 but one criterion at 3. Judge scores should be read as a trend over runs, not a single-run gate, which is why CI only fails below 60%.
- **The secret got through redaction, but not into the output.** On the first hard-set run, the API key in H06 and the spelled-out email in H05 were sent to Claude, because redaction only knew normal email and phone formats. Claude did not copy them into the story, so the output check passed, but they should never have left the machine. `redact()` now also removes bearer tokens, `sk-`/`pk-` style keys, GitHub, Slack and AWS keys, `key=value` secrets and spelled-out emails, with unit tests over every eval ticket (`tests/test_redact.py`).
- **A logging bug inflated the token numbers.** Parallel eval runs raced while setting up the log file, so some log lines were written several times and token totals were overstated (earlier README figures were about 2 to 4 times too high). Fixed with a lock in `graph/obs.py` plus a regression test. Correct figures: about **8,400 input and 3,300 output tokens per ticket**, roughly **$0.10 per ticket** on Opus 5.5 with the old judge, so the full 18-ticket run cost about $1.80 (see the judge section below for current cost).

The "before scope fix" table is in the git history (`git show v2:evals/results.md`).

### Before and after: making the judge consistent

The judge was the only noisy check, so I measured the noise directly. `evals/judge_consistency.py` takes 6 **fixed** stories (`evals/judge_fixtures.json`: the 3 that failed above plus 3 that passed) and scores each one 5 times. The stories never change, so any difference between runs is the judge, not the agent.

| | Before | + anchored rubric | + median of 3 samples |
|---|---|---|---|
| Stories whose pass/fail flipped between runs | 1/6 | 0/6 | **0/6** |
| Criterion scores that changed between runs | 12/54 | 10/54 | **8/54** |
| Average spread of the overall score | 0.20 | 0.17 | **0.13** |

What changed:
1. **Anchored rubric** (`docs/rubric.md`). Each criterion now says what earns a 5, a 4 and a 3. Before, it was just the list of names, so "is this a 3 or a 4?" was the model's mood.
2. **Evidence before scores** (`Critique.evidence` in `graph/state.py`). Structured output generates fields in order, so the judge quotes the deciding words from the story before it commits to a number.
3. **Median of 3 samples, optional** (`judge()` in `graph/nodes.py`, `JUDGE_SAMPLES=3`; the default is 1). Three calls run in parallel; the median per criterion means one unlucky sample cannot fail a story and one lucky one cannot pass it. This triples judge tokens, and a small rate-limit retry policy in `graph/llm.py` absorbs the extra concurrency.

What it showed:
- **The verdict is now stable on these stories, but the judge is also stricter in a different place.** Before, almost every first draft failed on `non_ambiguous` (vague words such as "key details"). With anchors, the judge accepts one resolvable vague phrase and looks harder at things like Given/When/Then shape.
- **The anchors did most of the work; sampling helped at the margin** (10 to 8 changed scores, 0.17 to 0.13 spread). Sampling costs 3x the judge tokens, so the default is 1 sample; set `JUDGE_SAMPLES=3` when consistency matters more than cost.
- **The 3 tickets the old judge failed now pass.** Re-running E07, E10 and H06 end to end with the new judge: **3/3 pass**, every check green (scores 4.56, 4.67, 4.44; `evals/results_judge_rerun.md`, `python evals/run.py --ids E07,E10,H06`). The 15/18 table above is still from the old judge; a full 18-ticket re-run is the next step.
- **Cost.** The new judge writes evidence before scoring, so one judge call is about 2,650 input and 1,400 output tokens. With 3 samples (how the re-run above was done) that came to 58.7k in / 27.7k out tokens for 3 tickets, about **$0.26 per ticket** on Opus 5.5 ($4 / $20 per million). The default is now 1 sample, which should land at roughly **$0.10 to $0.15 per ticket** (about $2 to $2.50 for all 18); that is an estimate from the per-call sizes, not yet a measured run.
- **Caveat:** 6 stories × 5 runs and 3 re-run tickets are small samples.


---

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add ANTHROPIC_API_KEY (and GitHub settings for --live)

streamlit run app/graph_ui.py           # demo UI: live graph diagram, judge scores, Approve button
python run_graph.py                     # sample ticket, pauses for approval, dry run
python run_graph.py my_ticket.txt       # your own report
python run_graph.py --live              # really create the GitHub issue on approval
python -m pytest -q tests               # 30 offline tests, no API key needed
python evals/run.py                     # all 18 tickets, about $2 to $2.50 on Opus 5.5
python evals/run.py --set hard          # only the 8 hard tickets
python evals/judge_consistency.py --runs 5 --label mine   # how consistent is the judge?
```

### Demo UI

`streamlit run app/graph_ui.py` opens a page that runs the real compiled graph:

![Demo UI: the graph paused for approval after one revise loop](docs/ui_demo.png)

- **The graph**: drawn from `graph.get_graph()`, so it can't drift from the code. Nodes turn green as they run, the loop count shows on `reflect` (x2), and `create_issue` turns orange while the graph waits for a person.
- **Each step** as it finishes: parsed ticket and tool context, the draft, the judge's 9 rubric scores with PASS/FAIL and critique, and `revision_count` on every rewrite.
- **Human in the loop**: the graph stops at `interrupt_before=["create_issue"]`. Edit the title or estimate, then **Approve** (dry run by default) or **Reject**.
- **Under the hood**: the checkpoint history, the full state, the node's JSON log lines and the Mermaid source.

The sidebar picks **Offline demo** (default: Claude is swapped for canned answers in `app/offline_llm.py`, free and no API key, the first draft fails the judge and the revision passes) or **Live Claude API** (about 10 cents a ticket). Untick **Dry run** to create a real issue.

Live mode only appears when `ANTHROPIC_API_KEY` is set, and if `LIVE_MODE_PASSWORD` is also set, visitors must type it first. Dry run can only be unticked when `GITHUB_TOKEN` is set.

### Hosted demo

The online demo runs on Streamlit Community Cloud from `main`, with `app/graph_ui.py` as the entry point and Python 3.12 (NumPy 1.26 has no wheels for 3.13). No secrets are set, so it only offers offline mode and dry runs: no API key or GitHub token is exposed and it costs nothing. To enable live mode there, add both `ANTHROPIC_API_KEY` and `LIVE_MODE_PASSWORD` under the app's **Settings → Secrets**, never one without the other.

CI (`.github/workflows/evals.yml`) runs the unit tests on every pull request, then the first 3 eval tickets if the `ANTHROPIC_API_KEY` repository secret is set. Run it by hand from the Actions tab with a larger `limit` for the full set.

### Running it for real

The public demo runs offline with dry run on purpose, so strangers can't spend API credits or file issues in the repo. Locally it runs live with Claude and files real issues.

**Live on your machine**

1. In `.env`, set `ANTHROPIC_API_KEY`, plus `GITHUB_TOKEN` (a fine-grained token with Issues: read and write on one repo), `GH_OWNER` and `GH_REPO` (for this repo: `ajinkyadesai-git` and `sprintpilot-agent`).
2. Run `streamlit run app/graph_ui.py`, pick **Live Claude API** in the sidebar, and untick **Dry run**.
3. Click **Run the graph**, review the story, then **Approve and create the issue**. The issue link appears when it's filed.
4. Or from the terminal: `python run_graph.py --live` (add a file name to use your own report).

**Live on the hosted demo (optional)**

1. In Streamlit Community Cloud, open the app's **Settings → Secrets** and add `ANTHROPIC_API_KEY` and `LIVE_MODE_PASSWORD` together, never the key alone.
2. Leave `GITHUB_TOKEN` out. The password only guards the Claude calls; with a token set, any visitor could untick Dry run and file issues.
3. Save. The app restarts, and **Live Claude API** appears behind the password. Each live run costs about 10 cents.

**What real production would add**

- **Sign-in**: SSO in front of the UI instead of a shared password, with each approval recorded under a person's name.
- **A persistent checkpointer**: Postgres or SQLite instead of `MemorySaver`, with one thread id per ticket, so a run waiting hours for approval survives a restart.
- **Intake by webhook**: a new Jira, Zendesk or GitHub ticket starts a run, and approval happens in Slack or a review queue.
- **Spend and rate limits**: per-user and daily caps on Claude calls, prompt caching for the style guide and rubric, and a cheaper model for `parse`.
- **Monitoring**: LangSmith traces and dashboards on `logs/nodes.jsonl` (latency, tokens, judge scores), alerts on failures, and the eval suite run on every change.
- **Dedupe**: check for an existing issue before filing a new one.

## Project layout

```
graph/state.py     typed state + Pydantic schemas (ParsedTicket, Story, Critique)
graph/nodes.py     parse, draft, reflect, revise, create_issue + routing rule
graph/build.py     graph wiring, checkpointer, interrupt
graph/llm.py       one Claude call -> one validated Pydantic object
graph/obs.py       per-node JSON logging (timing, tokens, score)
run_graph.py       CLI: run, pause, approve / edit / reject, resume
app/graph_ui.py    Streamlit demo UI for the graph (offline mode in app/offline_llm.py)
tools/             v1 tools reused: similar tickets (TF-IDF), metrics, GitHub API
evals/             tickets.jsonl, run.py, latest results, judge consistency test
tests/             offline tests for the loop, interrupt and logging
docs/              rubric, style guide, generated graph diagram, demo script
```
