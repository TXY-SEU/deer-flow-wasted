"""PR analyzer agent: 4-node graph per skills/public/pr-diff-analysis/SKILL.md."""

from .graph import build_graph, make_pr_analyzer_agent
from .state import PrAnalyzerState

_compiled_graph = None


def get_pr_analyzer_graph():
    """Cached compiled graph for in-process invocation (e.g. Gateway worker)."""
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_graph()
    return _compiled_graph


__all__ = [
    "PrAnalyzerState",
    "build_graph",
    "get_pr_analyzer_graph",
    "make_pr_analyzer_agent",
]
