"""Skill-based pipeline: load SKILL.md, run LLM, return JSON report. No deerflow agent/sandbox."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from app.pr_review.schemas import PrSnapshot
from deerflow.config.app_config import get_app_config
from deerflow.models import create_chat_model

logger = logging.getLogger(__name__)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def load_skill_content() -> str:
    p = _repo_root() / "skills/public/pr-diff-analysis/SKILL.md"
    if p.is_file():
        try:
            return p.read_text(encoding="utf-8")
        except OSError:
            pass
    return ""


def _resolve_model_name() -> str:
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


def _extract_json(text: str) -> list:
    text = text.strip()
    # Strip markdown code fence
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if m:
        text = m.group(1).strip()
    try:
        out = json.loads(text)
        return out if isinstance(out, list) else [out]
    except json.JSONDecodeError:
        pass
    # Try find first [ ... ]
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


def generate_skill_based_report(snapshot: PrSnapshot) -> dict:
    """
    Single LLM call with Skill content as system prompt; force JSON array output.
    Returns {"report_json": [...], "report_markdown": str}.
    """
    skill_content = load_skill_content()
    system = (
        "You are a PR test-suggestion engine. Follow the workflow and output format below exactly.\n\n"
        + (skill_content[:18000] if skill_content else "")
        + "\n\n**CRITICAL:** Respond with ONLY a valid JSON array (no markdown, no explanation). "
        "Each element: {\"id\": \"1\", \"codeModification\": \"...\", \"impact\": \"...\", \"suggestion\": [\"...\", ...]}. "
        "8-10 suggestions per change point. Business impact only."
    )
    user_parts = [
        f"PR: {snapshot.pr_url}",
        f"Title: {snapshot.title}",
        f"Description:\n{snapshot.body[:6000]}" if snapshot.body else "",
        "Files:\n" + (snapshot.files_summary or "_none_")[:8000],
        "Diff:\n" + snapshot.diff_text[:80000],
    ]
    if snapshot.diff_truncated:
        user_parts.append("(Diff was truncated.)")
    user_content = "\n\n".join(p for p in user_parts if p)
    max_user = int(os.environ.get("PR_REVIEW_MAX_PROMPT_CHARS", "150000"))
    if len(user_content) > max_user:
        user_content = user_content[:max_user] + "\n\n[... truncated ...]"

    model_name = _resolve_model_name()
    model = create_chat_model(name=model_name, thinking_enabled=False)
    messages = [SystemMessage(content=system), HumanMessage(content=user_content)]
    logger.info("Skill-based PR report model=%s", model_name)
    out = model.invoke(messages)
    raw = getattr(out, "content", None) or str(out)
    if isinstance(raw, list):
        raw = "".join(b.get("text", str(b)) if isinstance(b, dict) else str(b) for b in raw)
    raw = str(raw).strip()
    report_json = _extract_json(raw)
    report_markdown = raw if not report_json else f"```json\n{json.dumps(report_json, ensure_ascii=False, indent=2)}\n```"
    return {"report_json": report_json, "report_markdown": report_markdown}
