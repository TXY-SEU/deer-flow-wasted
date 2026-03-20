"""LangGraph for pr_analyzer_agent: Parse diff -> Assess impact -> Generate tests -> Write output."""

from __future__ import annotations

from langgraph.graph import END, StateGraph
from langgraph.types import RunnableConfig

from .nodes import assess_impact_node, generate_tests_node, parse_diff_node, write_output_node
from .state import PrAnalyzerState


def build_graph():
    g = StateGraph(PrAnalyzerState)
    g.add_node("parse_diff", parse_diff_node)
    g.add_node("assess_impact", assess_impact_node)
    g.add_node("generate_tests", generate_tests_node)
    g.add_node("write_output", write_output_node)
    g.set_entry_point("parse_diff")
    g.add_edge("parse_diff", "assess_impact")
    g.add_edge("assess_impact", "generate_tests")
    g.add_edge("generate_tests", "write_output")
    g.add_edge("write_output", END)
    return g.compile()


def make_pr_analyzer_agent(config: RunnableConfig | None = None):
    """Entry point for langgraph.json. Returns compiled graph; config unused for this graph."""
    return build_graph()
