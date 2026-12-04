r"""Graph wiring.

START -> parse -> draft -> reflect --(fail and revisions < 2)--> revise -> reflect
                                   \--(pass, or cap reached)--> [pause for human] -> create_issue -> END

The graph is compiled with a checkpointer and interrupt_before=["create_issue"], so it
stops before the only step that writes to GitHub. The caller shows the story to a person,
records approve / edit / reject in the state, then resumes.
"""
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from graph.nodes import create_issue, draft, parse, reflect, revise, route_after_reflect
from graph.obs import logged
from graph.state import StoryState


def build_graph(checkpointer=None):
    g = StateGraph(StoryState)
    for name, fn in [("parse", parse), ("draft", draft), ("reflect", reflect),
                     ("revise", revise), ("create_issue", create_issue)]:
        g.add_node(name, logged(name, fn))
    g.add_edge(START, "parse")
    g.add_edge("parse", "draft")
    g.add_edge("draft", "reflect")
    g.add_conditional_edges("reflect", route_after_reflect,
                            {"revise": "revise", "done": "create_issue"})
    g.add_edge("revise", "reflect")
    g.add_edge("create_issue", END)
    return g.compile(checkpointer=checkpointer or MemorySaver(), interrupt_before=["create_issue"])
