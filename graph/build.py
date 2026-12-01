"""Graph wiring. Day 1: parse -> draft. Reflect/revise loop and approval interrupt come next."""
from langgraph.graph import END, START, StateGraph

from graph.nodes import draft, parse
from graph.state import StoryState


def build_graph():
    g = StateGraph(StoryState)
    g.add_node("parse", parse)
    g.add_node("draft", draft)
    g.add_edge(START, "parse")
    g.add_edge("parse", "draft")
    g.add_edge("draft", END)
    return g.compile()
