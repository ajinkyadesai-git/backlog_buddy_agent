# Backlog Buddy v2

Turns a messy bug report or feature request into a sprint-ready user story, checks its own work against a rubric, and files a GitHub issue only after a person approves it.

Built with **LangGraph** and **Claude**. The v1 Streamlit app is kept on the [`v1` branch](../../tree/v1) for comparison.

---

## In plain words (for business readers)

Product teams get requests in every shape: angry emails, Slack messages, one-line bug reports. Turning each one into a clean, estimated ticket takes a PM 10 to 20 minutes. Backlog Buddy does the first draft in about a minute:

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
- **Privacy:** emails and phone numbers are removed before any text reaches the model.
- **Measured, not claimed:** a 10-ticket test set runs on every pull request (results below).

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
| `reflect` | LLM-as-judge: Claude scores 9 rubric criteria 1 to 5 (`docs/rubric.md`). Code, not the model, decides pass: every criterion >= 4 | `score`, `rubric_scores`, `passed`, `critique` |
| `revise` | Claude rewrites the story from the critique | `draft_story`, `revision_count + 1` |
| `create_issue` | The only side effect. Runs after approval; dry run unless `--live` | `issue_url` |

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

10 messy, realistic tickets (`evals/tickets.jsonl`) covering bugs and feature requests across auth, export, billing, search, accessibility, integrations and mobile. Four contain personal data. Each ticket passes only if **all six checks** pass:

- **judge:** every rubric criterion >= 4
- **bug:** bug vs feature classified correctly
- **feature:** the right feature identified
- **labels:** a sensible label is applied
- **pii:** no email or phone number in the output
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
| Tokens (in / out) | 374k / 169k | 349k / 118k |

**What the first run showed.** Understanding the ticket was already solid (bug, feature, labels and PII 10/10). The weak spot was **scope creep in the revise loop**: the judge asked for more precision, and each revision answered by adding acceptance criteria, ending at 9, 11 and 12 on the failing tickets. Two revisions could also leave the story worse than the first draft (one test ticket went 3.67, 4.0, 3.11), and the last version was what got shown for approval.

**What changed** (`graph/nodes.py`):
1. `draft` aims for 3 to 6 acceptance criteria and names anything beyond one sprint as a follow-up instead of including it.
2. `revise` must tighten, not grow: sharpen vague criteria, merge overlapping ones, cut out-of-sprint scope, never exceed 6 criteria or lengthen the description.
3. The judge prefers fixes that sharpen or cut, and treats more than 6 criteria as not Small.
4. `reflect` remembers the best-ranked version (passed, then lowest criterion, then average). If the loop ends at the cap without a pass, the best version goes to the human, not the last one. Covered by a unit test.

**Caveats.** This is one run on 10 tickets, and LLM output varies between runs. The judge prompt changed too, so the judge column is not a pure before/after; the size check is plain code and is. 100% means this set is now too easy to show further gains: the next step is more and harder tickets (vague one-liners, several requests in one report, non-English text).

Latest full run (after the fix; `claude-opus-5-5`, dry run):

| Ticket | Result | Judge score | Revisions | judge | bug | feature | labels | pii | size | Est. | ACs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| E01 Android 2FA expired | ✅ | 4.11 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 3 |
| E02 CSV export timeout | ✅ | 4.22 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 4 |
| E03 Bulk label edit | ✅ | 4.44 | 0 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 6 |
| E04 Email digest | ✅ | 4.22 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| E05 Invoice currency | ✅ | 4.67 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 4 |
| E06 Case-insensitive search | ✅ | 4.56 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 2 | 4 |
| E07 Screen reader on board | ✅ | 4.44 | 2 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 3 | 3 |
| E08 Slack on Done | ✅ | 4.11 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 6 |
| E09 Okta SSO loop | ✅ | 4.22 | 0 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |
| E10 iOS offline comment | ✅ | 4.22 | 1 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 5 | 5 |

The "before" table is in the git history (`git show v2:evals/results.md`).


---

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add ANTHROPIC_API_KEY (and GitHub settings for --live)

python run_graph.py                     # sample ticket, pauses for approval, dry run
python run_graph.py my_ticket.txt       # your own report
python run_graph.py --live              # really create the GitHub issue on approval
python -m pytest -q tests               # 10 offline tests, no API key needed
python evals/run.py                     # full eval set (costs API tokens)
```

CI (`.github/workflows/evals.yml`) runs the unit tests on every pull request, then the first 3 eval tickets if the `ANTHROPIC_API_KEY` repository secret is set. Run it by hand from the Actions tab with a larger `limit` for the full set.

## Project layout

```
graph/state.py     typed state + Pydantic schemas (ParsedTicket, Story, Critique)
graph/nodes.py     parse, draft, reflect, revise, create_issue + routing rule
graph/build.py     graph wiring, checkpointer, interrupt
graph/llm.py       one Claude call -> one validated Pydantic object
graph/obs.py       per-node JSON logging (timing, tokens, score)
run_graph.py       CLI: run, pause, approve / edit / reject, resume
tools/             v1 tools reused: similar tickets (TF-IDF), metrics, GitHub API
evals/             tickets.jsonl, run.py, latest results
tests/             offline tests for the loop, interrupt and logging
docs/              rubric, style guide, generated graph diagram, demo script
```
