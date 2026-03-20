"""State for pr_analyzer_agent graph. Aligns with SKILL.md workflow."""

from typing import TypedDict


class PrAnalyzerState(TypedDict):
    pr_url: str
    snapshot: dict
    change_points: list
    impact_text: str
    report_json: list
    error: str
