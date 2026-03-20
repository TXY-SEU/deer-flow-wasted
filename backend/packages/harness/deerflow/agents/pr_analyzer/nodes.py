"""Nodes for pr_analyzer_agent: Parse diff -> Assess impact -> Generate tests -> Write output (SKILL.md)."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from deerflow.config.app_config import get_app_config
from deerflow.models import create_chat_model
from deerflow.skills.loader import get_skills_root_path

from .state import PrAnalyzerState

logger = logging.getLogger(__name__)


def _skill_path() -> Path:
    return get_skills_root_path() / "public/pr-diff-analysis/SKILL.md"


def _load_skill() -> str:
    p = _skill_path()
    if p.is_file():
        try:
            return p.read_text(encoding="utf-8")
        except OSError:
            pass
    return ""


def _model_name() -> str:
    explicit = os.environ.get("PR_REVIEW_MODEL", "").strip()
    if explicit:
        return explicit
    cfg = get_app_config()
    dm = getattr(cfg, "default_model", None)
    if isinstance(dm, str) and dm and cfg.get_model_config(dm):
        return dm
    if cfg.models:
        return cfg.models[0].name
    raise ValueError("No model configured for PR review.")


def _invoke_llm(system: str, user: str) -> str:
    model = create_chat_model(name=_model_name(), thinking_enabled=False)
    out = model.invoke([SystemMessage(content=system), HumanMessage(content=user)])
    raw = getattr(out, "content", None) or str(out)
    if isinstance(raw, list):
        raw = "".join(b.get("text", str(b)) if isinstance(b, dict) else str(b) for b in raw)
    return str(raw).strip()


def _extract_json(text: str) -> list:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if m:
        text = m.group(1).strip()
    try:
        out = json.loads(text)
        return out if isinstance(out, list) else [out]
    except json.JSONDecodeError:
        pass
    start = text.find("[")
    if start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "[":
                depth += 1
            elif text[i] == "]":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break
    return []


def parse_diff_node(state: PrAnalyzerState) -> dict:
    """Step 1: Identify changed files, group into change points, classify (feature/bugfix/refactor/config)."""
    skill = _load_skill()
    snapshot = state["snapshot"]
    diff = (snapshot.get("diff_text") or "")[:60000]
    files = (snapshot.get("files_summary") or "")[:4000]
    system = (
        (skill[:14000] if skill else "")
        + "\n\nYou are doing **Step 1: Parse Diff**. Output a JSON array of change points. "
        "Each item: {\"path\": \"file path\", \"modification_type\": \"added|modified|removed\", \"classification\": \"feature|bugfix|refactor|config\"}. "
        "Group related changes. Output ONLY the JSON array, no markdown."
    )
    user = f"Diff:\n{diff}\n\nFiles summary:\n{files}"
    try:
        raw = _invoke_llm(system, user)
        change_points = _extract_json(raw)
        if not isinstance(change_points, list):
            change_points = []
    except Exception as e:
        logger.exception("parse_diff_node failed: %s", e)
        change_points = []
    return {"change_points": change_points}


def assess_impact_node(state: PrAnalyzerState) -> dict:
    """Step 2: Assess business impact per change point (user-facing, data, API, security)."""
    skill = _load_skill()
    snapshot = state["snapshot"]
    change_points = state.get("change_points") or []
    diff = (snapshot.get("diff_text") or "")[:50000]
    system = (
        (skill[:14000] if skill else "")
        + "\n\nYou are doing **Step 2: Analyze Changes**. For each change point, assess: "
        "User-facing impact, Data impact, API impact, Security impact. "
        "One change point = one business capability. Output a clear text report (not JSON) with sections per change point."
    )
    user = f"Change points: {json.dumps(change_points, ensure_ascii=False)}\n\nDiff (excerpt):\n{diff[:40000]}"
    try:
        impact_text = _invoke_llm(system, user)
    except Exception as e:
        logger.exception("assess_impact_node failed: %s", e)
        impact_text = ""
    return {"impact_text": impact_text}


def generate_tests_node(state: PrAnalyzerState) -> dict:
    """Step 3: Generate 8-10 test scenarios per change point. Step 4: Output format = JSON array."""
    skill = _load_skill()
    snapshot = state["snapshot"]
    change_points = state.get("change_points") or []
    impact_text = state.get("impact_text") or ""
    diff = (snapshot.get("diff_text") or "")[:40000]
    system = (
        (skill[:14000] if skill else "")
        + "\n\nYou are doing **Step 3 & 4: Generate Test Recommendations and Output Format**. "
        "For each change point output one object: {\"id\": \"1\", \"codeModification\": \"...\", \"impact\": \"...\", \"suggestion\": [\"...\", ...]}. "
        "8-10 suggestions per change point. Output ONLY a valid JSON array, no markdown, no explanation."
    )
    user = f"Change points: {json.dumps(change_points, ensure_ascii=False)}\n\nImpact:\n{impact_text[:8000]}\n\nDiff:\n{diff[:30000]}"
    try:
        raw = _invoke_llm(system, user)
        report_json = _extract_json(raw)
    except Exception as e:
        logger.exception("generate_tests_node failed: %s", e)
        report_json = []
    return {"report_json": report_json}


def write_output_node(state: PrAnalyzerState) -> dict:
    """Step 4: Validate and finalize report_json."""
    report_json = state.get("report_json") or []
    if not report_json and isinstance(report_json, list):
        return {}
    out = []
    for i, item in enumerate(report_json):
        if not isinstance(item, dict):
            continue
        out.append({
            "id": str(item.get("id", i + 1)),
            "codeModification": str(item.get("codeModification", ""))[:2000],
            "impact": str(item.get("impact", ""))[:2000],
            "suggestion": [str(s) for s in item.get("suggestion", [])][:15],
        })
    return {"report_json": out}
