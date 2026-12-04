# 5-minute demo script

Setup before the call: terminal in `~/backlog-buddy` with the venv active, `.env` has `ANTHROPIC_API_KEY`, README open on GitHub, `logs/nodes.jsonl` cleared or tailing in a second pane (`tail -f logs/nodes.jsonl`).

| Time | Show | Say |
|---|---|---|
| 0:00-0:45 | README, business flow diagram | "PMs get tickets in every shape. Backlog Buddy turns a messy report into a sprint-ready story, checks itself against the team rubric, and only files it after a person approves." |
| 0:45-1:30 | README, technical diagram | "It's a LangGraph StateGraph: typed state, five nodes, a reflect/revise loop capped at two rewrites, and an interrupt before the only step that touches GitHub." |
| 1:30-3:15 | `streamlit run app/graph_ui.py` (or `python run_graph.py`) | In the UI: click **Run the graph** and watch the diagram light up; open the first `reflect` step to show the failing rubric scores and critique, then the `revise` step with `revision_count = 1`; the graph **pauses** (orange node) and you click **Approve**. In the CLI: Point out: emails and phone numbers never reach the model; nodes print as they finish; the loop may revise; the graph **pauses** before `create_issue` and shows the story with its judge score. Type `e` to edit the estimate, then save: "the human's edit is what gets filed." |
| 3:15-3:45 | Second pane: `logs/nodes.jsonl` | "Every node writes a JSON line: time, tokens, score. Same data LangSmith would trace." |
| 3:45-4:30 | README eval table | "18 tickets, 7 checks each, a sample runs in CI on every PR. The first run was 60%: understanding was 10/10, but the revise loop kept adding acceptance criteria. I made revise tighten instead of grow and kept the best-scoring draft: 100%, with stories down from 8 to 4.5 criteria on average. Then I added 8 adversarial tickets: prompt injection, a pasted API key, Spanish, four requests in one. Every objective check passes; the judge is the noisy part." |
| 4:30-5:00 | `graph/build.py` | "This file is the whole orchestration: about 25 lines. Swapping the cap, adding a node or moving the approval is a one-line change." |

Backup if the API is slow: switch the UI sidebar to **Offline demo** (same graph, canned Claude answers, no cost), or run `python -m pytest -q tests` (10 tests in ~2 s) shows the loop cap, interrupt, approve, reject and edit paths with Claude faked.

Likely questions
- **Why not let the model decide when to stop looping?** Routing is plain Python on the judge's scores, so it's deterministic and unit-tested; the cap bounds cost and latency.
- **How do you know the judge is right?** The eval set checks the judge against objective traits (bug/feature, feature, labels, PII, size). Judge scores alone looked fine while stories were getting too big; the size check caught it.
- **What does a run cost?** About 8k input and 3k output tokens per ticket, roughly 10 cents on Opus 5.5 (see `logs/nodes.jsonl`). Setting `CLAUDE_MODEL=claude-sonnet-5-5` cuts the cost by about half.
- **What happens if it crashes mid-run?** Every step is checkpointed; with a persistent checkpointer (SQLite/Postgres instead of MemorySaver) a run resumes from the last step.
