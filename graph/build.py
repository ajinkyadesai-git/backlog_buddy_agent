r"""Graph wiring.

START -> parse -> draft -> reflect --(fail and revisions < 2)--> revise -> reflect
                                   \--(pass, or cap reached)--> END
Day 3 replaces END with an approval interrupt and create_issue.
"""
from langgraph.graph import END, START, StateGraph

from graph.nodes import draft, parse, reflect, revise, route_after_reflect
from graph.state import StoryState


def build_graph():
    g = StateGraph(StoryState)
    g.add_node("parse", parse)
    g.add_node("draft", draft)
    g.add_node("reflect", reflect)
    g.add_node("revise", revise)
    g.add_edge(START, "parse")
    g.add_edge("parse", "draft")
    g.add_edge("draft", "reflect")
    g.add_conditional_edges("reflect", route_after_reflect, {"revise": "revise", "done": END})
    g.add_edge("revise", "reflect")
    return g.compile()
