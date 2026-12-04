"""Backlog Buddy demo UI: runs the LangGraph graph and shows it working.

    streamlit run app/graph_ui.py

What you see:
  * the compiled graph as a diagram, with each node lit up as it runs
  * every node step as it finishes: parsed ticket, judge scores, critique, revision count
  * the human-in-the-loop interrupt: the graph pauses before create_issue until you approve
  * the checkpoint history and the per-node JSON log lines for the run

Offline mode (the default) swaps only the Claude call for canned answers, so the demo is
free and works without an API key. Live mode calls Claude. Issue creation is a dry run
unless you untick it in the sidebar.
"""
import json
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so `streamlit run app/graph_ui.py` finds graph/ and tools/

import streamlit as st
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import graph.llm as llm
import graph.nodes as nodes
import graph.obs as obs
from app.offline_llm import fake_structured
from graph.build import build_graph
from graph.state import RUBRIC_CRITERIA, PASS_THRESHOLD
from run_graph import SAMPLE

st.set_page_config(page_title="Backlog Buddy: LangGraph demo", layout="wide")

NODE_TITLES = {
    "parse": "extract facts, find similar tickets and metrics",
    "draft": "write the first user story",
    "reflect": "LLM-as-judge scores it against the rubric",
    "revise": "rewrite it using the critique",
    "create_issue": "file the GitHub issue (after approval)",
}

ss = st.session_state
ss.setdefault("events", [])      # [(node, update, seconds)]
ss.setdefault("stage", "idle")   # idle -> paused -> done
ss.setdefault("graph", None)
ss.setdefault("config", None)


# ---------- sidebar ----------
with st.sidebar:
    st.header("Settings")
    # Live mode needs ANTHROPIC_API_KEY. If LIVE_MODE_PASSWORD is also set (do this on any
    # public deployment), visitors must type it first, so nobody else spends your credits.
    has_key = bool(os.getenv("ANTHROPIC_API_KEY"))
    live_password = os.getenv("LIVE_MODE_PASSWORD", "")
    options = ["Offline demo (canned answers, free)"]
    if has_key:
        options.append("Live Claude API")
    mode = st.radio(
        "Claude calls",
        options,
        help="Offline swaps only the Claude call. The LangGraph graph, routing, "
             "checkpointer and interrupt are the real ones.",
    )
    live = mode.startswith("Live")
    if not has_key:
        st.caption("Live mode appears when ANTHROPIC_API_KEY is set (in .env locally).")
    if live and live_password:
        if st.text_input("Live mode password", type="password") != live_password:
            st.info("Enter the password to use live mode. Running offline until then.")
            live = False
    if live:
        st.caption(f"Model: {llm.MODEL}. About 10 cents per ticket.")
    can_create = bool(os.getenv("GITHUB_TOKEN"))
    dry_run = st.checkbox("Dry run (don't create a real GitHub issue)", value=True,
                          disabled=not can_create)
    if not can_create:
        dry_run = True
        st.caption("Real issue creation needs GITHUB_TOKEN, GH_OWNER and GH_REPO in .env.")
    st.divider()
    st.caption(f"Loop cap: {nodes.MAX_REVISIONS} revisions. Pass bar: every criterion ≥ {PASS_THRESHOLD}/5.")


# ---------- diagram ----------
COLORS = {"visited": ("#c9f2d0", "#2f9e44"), "active": ("#fff3bf", "#f08c00"),
          "paused": ("#ffd8a8", "#e8590c"), None: ("#f2f0ff", "#7048e8")}


def diagram(graph, visited, active=None, paused=None):
    """Draw the compiled graph itself (nodes, edges, interrupt) with run state painted on.

    Built from graph.get_graph(), so the picture can't drift from the code. Rendered with
    st.graphviz_chart, which works offline (no CDN, no Graphviz install).
    """
    g = graph.get_graph()
    visits = {n: visited.count(n) for n in set(visited)}
    lines = ['digraph G {', 'rankdir=TB; nodesep=0.5; ranksep=0.35; bgcolor="transparent";',
             'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=12, height=0.4];',
             'edge [fontname="Helvetica", fontsize=11, color="#868e96"];']
    for n in g.nodes:
        if n in ("__start__", "__end__"):
            lines.append(f'"{n}" [label="{n.strip("_")}", shape=oval, fillcolor="#e9ecef", color="#adb5bd"];')
            continue
        state = "paused" if n == paused else "active" if n == active else "visited" if n in visits else None
        fill, line = COLORS[state]
        label = n + (f" (x{visits[n]})" if visits.get(n, 0) > 1 else "")
        if n in graph.interrupt_before_nodes:
            label = "⏸ human approval\\n" + label
        style = ',dashed' if n in graph.interrupt_before_nodes else ''
        lines.append(f'"{n}" [label="{label}", fillcolor="{fill}", color="{line}", '
                     f'penwidth={3 if state else 1.5}, style="rounded,filled{style}"];')
    for e in g.edges:
        attrs = ['style=dashed'] if e.conditional else []
        if e.conditional:
            attrs.append(f'label=" {e.data or e.target} "')
        lines.append(f'"{e.source}" -> "{e.target}" [{", ".join(attrs)}];')
    lines.append("}")
    st.graphviz_chart("\n".join(lines), use_container_width=False)
    return g.draw_mermaid()


def graph_for_display():
    return ss.graph or build_graph()


# ---------- step rendering ----------
def render_step(i, node, update, secs):
    rev = sum(n == "revise" for n, _, _ in ss.events[:i])  # revisions done before this step
    title = f"Step {i} · {node}: {NODE_TITLES.get(node, node)} · {secs:.1f}s"
    with st.expander(title, expanded=node in ("reflect", "revise")):
        if node == "parse":
            p = update["parsed"]
            st.write(f"**{p['summary']}**")
            st.write(f"User: {p['user_type']} · Feature: {p['feature']} · Bug: {p['is_bug']}")
            st.caption("Tool context gathered in this node: similar past tickets (TF-IDF) and feature metrics.")
            st.json({"similar_tickets": update.get("similar_tickets"), "metrics": update.get("metrics")},
                    expanded=False)
        elif node in ("draft", "revise"):
            s = update["draft_story"]
            if node == "revise":
                st.info(f"revision_count = {update['revision_count']} of {nodes.MAX_REVISIONS}")
            render_story(s)
        elif node == "reflect":
            verdict = "PASS" if update["passed"] else "FAIL"
            c1, c2 = st.columns([1, 2])
            c1.metric("Average score", f"{update['score']} / 5")
            c1.markdown(f"**:{'green' if update['passed'] else 'red'}[{verdict}]**  ·  "
                        f"revision_count = {rev}")
            scores = update["rubric_scores"]
            c2.bar_chart({"score": scores}, height=260, horizontal=True)
            low = [f"{c} = {v}" for c, v in scores.items() if v < PASS_THRESHOLD]
            if low:
                st.write("Below the bar: " + ", ".join(low))
                st.write(f"**Critique:** {update['critique']}")
        elif node == "create_issue":
            st.success(f"issue_url = {update.get('issue_url')}")


def render_story(s):
    st.write(f"**{s['title']}**  ·  {s['estimate']} pts  ·  labels: {', '.join(s['labels'])}")
    st.write(s["description"])
    for c in s["acceptance_criteria"]:
        st.write(f"- {c}")


def route_note(events):
    """Plain-words trace of the path the conditional edge took."""
    parts = []
    for node, update, _ in events:
        if node == "reflect":
            parts.append(f"reflect ({update['score']}, {'pass' if update['passed'] else 'fail'})")
        else:
            parts.append(node)
    return " → ".join(parts)


# ---------- run / resume ----------
def use_claude(live_mode: bool):
    nodes.structured = llm.structured if live_mode else fake_structured


def start_run(report, steps_box, diagram_box):
    use_claude(live)
    ss.graph = build_graph()
    ss.config = {"configurable": {"thread_id": uuid.uuid4().hex[:8], "dry_run": dry_run}}
    ss.events, ss.stage = [], "running"
    visited = []
    t = time.perf_counter()
    with diagram_box.container():
        diagram(ss.graph, visited, active="parse")
    for step in ss.graph.stream({"raw_report": report, "area": "", "tags": ""}, ss.config,
                                stream_mode="updates"):
        for node, update in step.items():
            if node == "__interrupt__":
                continue
            secs = time.perf_counter() - t
            t = time.perf_counter()
            ss.events.append((node, update, secs))
            visited.append(node)
            nxt = ss.graph.get_state(ss.config).next
            with diagram_box.container():
                diagram(ss.graph, visited, active=nxt[0] if nxt and nxt[0] != "create_issue" else None)
            with steps_box:
                render_step(len(ss.events), node, update, secs)
    ss.stage = "paused"
    st.rerun()


def resume(decision):
    use_claude(live)
    ss.graph.update_state(ss.config, decision)
    t = time.perf_counter()
    final = ss.graph.invoke(None, ss.config)  # resume from the checkpoint
    if decision.get("approved"):
        ss.events.append(("create_issue", {"issue_url": final.get("issue_url")}, time.perf_counter() - t))
    ss.stage = "done" if decision.get("approved") else "rejected"
    st.rerun()


# ---------- page ----------
st.title("Backlog Buddy: messy ticket → approved user story")
st.caption("A LangGraph StateGraph: parse → draft → reflect ⇄ revise (max 2) → ⏸ human approval → create_issue")

left, right = st.columns([1, 1])
with left:
    report = st.text_area("Messy issue report", SAMPLE, height=160)
    if not live:
        st.caption("Offline mode's canned answers are written for this sample ticket.")
    run_clicked = st.button("▶ Run the graph", type="primary", disabled=ss.stage == "running")
    steps_box = st.container()
with right:
    st.subheader("The graph")
    diagram_box = st.empty()
    st.caption("Drawn from the compiled graph. Green: ran (xN = loop count). Yellow: running. "
               "Orange: paused for a human. Dashed edges: the conditional edge after reflect.")

if run_clicked:
    try:
        start_run(report, steps_box, diagram_box)
    except Exception as e:  # e.g. missing API key in live mode
        ss.stage = "idle"
        st.error(f"Run failed: {type(e).__name__}: {e}")

visited = [n for n, _, _ in ss.events]
paused = "create_issue" if ss.stage == "paused" else None
with diagram_box.container():
    mermaid_src = diagram(graph_for_display(), visited, paused=paused)

with steps_box:
    if ss.events:
        st.write(f"**Path taken:** {route_note(ss.events)}")
    for i, (node, update, secs) in enumerate(ss.events, 1):
        render_step(i, node, update, secs)

# ---------- human-in-the-loop ----------
if ss.stage == "paused":
    snap = ss.graph.get_state(ss.config)
    v = snap.values
    st.divider()
    st.warning(f"⏸ The graph is paused before `{snap.next[0]}` (interrupt_before). "
               "Nothing has been sent to GitHub. A person decides.")
    st.write(f"Judge: **{v.get('score')} / 5** ({'pass' if v.get('passed') else 'below the bar'}) "
             f"after {v.get('revision_count', 0)} revision(s).")
    s = v["draft_story"]
    c1, c2 = st.columns([3, 1])
    title = c1.text_input("Title (you can edit before approving)", s["title"])
    estimate = c2.selectbox("Estimate", [1, 2, 3, 5, 8, 13], index=[1, 2, 3, 5, 8, 13].index(s["estimate"]))
    render_story({**s, "title": title, "estimate": estimate})
    a, r, _ = st.columns([1, 1, 3])
    label = "✅ Approve (dry run)" if ss.config["configurable"]["dry_run"] else "✅ Approve and create the issue"
    if a.button(label, type="primary"):
        resume({"draft_story": {**s, "title": title, "estimate": estimate}, "approved": True})
    if r.button("❌ Reject"):
        resume({"approved": False})

if ss.stage == "done":
    st.success(f"Approved. Issue: {ss.graph.get_state(ss.config).values.get('issue_url')}")
if ss.stage == "rejected":
    st.info("Rejected. create_issue ran with approved=False and sent nothing to GitHub.")

# ---------- under the hood ----------
if ss.config:
    st.divider()
    st.subheader("Under the hood")
    t1, t2, t3, t4 = st.tabs(["Checkpoints", "State", "Node logs", "Mermaid source"])
    with t1:
        st.caption("Every step is checkpointed (MemorySaver). This is what lets the graph pause and resume.")
        rows = [{"step": h.metadata.get("step"), "next": ", ".join(h.next) or "END",
                 "revision_count": h.values.get("revision_count"), "score": h.values.get("score")}
                for h in ss.graph.get_state_history(ss.config)]
        st.dataframe(list(reversed(rows)), use_container_width=True)
    with t2:
        st.json(ss.graph.get_state(ss.config).values, expanded=False)
    with t3:
        run_id = ss.config["configurable"]["thread_id"]
        log = obs.LOG_DIR / "nodes.jsonl"
        lines = [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []
        st.caption("One JSON line per node run, from logs/nodes.jsonl (timing, tokens, score).")
        st.dataframe([l for l in lines if l.get("run_id") == run_id], use_container_width=True)
    with t4:
        st.code(mermaid_src, language="text")
