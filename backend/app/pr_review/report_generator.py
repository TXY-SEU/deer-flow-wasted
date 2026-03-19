"""Generate Markdown test-suggestions report using DeerFlow-configured LLM."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from app.pr_review.schemas import PrSnapshot
from deerflow.config.app_config import get_app_config
from deerflow.models import create_chat_model

logger = logging.getLogger(__name__)

_DEFAULT_SYSTEM = """You are a senior engineer reviewing a pull request. Your job is to produce a concise, actionable **test suggestions report** in Markdown.

Follow this structure:
1. **Summary** — What the PR appears to do (2–4 sentences).
2. **Scope of change** — Bullet list of main areas (modules, APIs, DB, config, UI).
3. **Risk areas** — What could break (contracts, auth, concurrency, migrations).
4. **Test recommendations** — Numbered list:
   - Unit tests (specific behaviors/files)
   - Integration / API tests
   - E2E or manual regression checks
   - Edge cases worth covering
5. **Open questions** — Anything unclear from the diff alone.

Be specific. If the diff is truncated, state that recommendations may be incomplete. Write in the same language as the PR title/description when possible; otherwise use English."""


def _repo_root() -> Path:
    # backend/app/pr_review/report_generator.py -> parents[3] = repo root (deer-flow)
    return Path(__file__).resolve().parents[3]


def _load_output_template() -> str | None:
    p = _repo_root() / "skills/public/pr-diff-analysis/reference/OUTPUT_TEMPLATE.md"
    if p.is_file():
        try:
            return p.read_text(encoding="utf-8")
        except OSError:
            return None
    return None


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
    raise ValueError("No model configured in config.yaml for PR review.")


def generate_test_report(snapshot: PrSnapshot) -> str:
    """
    Synchronous LLM call (run from FastAPI via asyncio.to_thread if needed).
    """
    model_name = _resolve_model_name()
    model = create_chat_model(name=model_name, thinking_enabled=False)

    template = _load_output_template()
    system = _DEFAULT_SYSTEM
    if template and template.strip():
        system += "\n\n## Output shape hint (template)\n" + template.strip()[:8000]

    user_parts = [
        f"**PR URL:** {snapshot.pr_url}",
        f"**Title:** {snapshot.title}",
        f"**Base SHA:** {snapshot.base_sha}  **Head SHA:** {snapshot.head_sha}",
    ]
    if snapshot.merge_base_sha:
        user_parts.append(f"**Merge base SHA:** {snapshot.merge_base_sha}")
    if snapshot.body:
        user_parts.append(f"**Description:**\n{snapshot.body[:8000]}")
    user_parts.append("**Files (excerpts):**\n" + (snapshot.files_summary or "_none_"))
    user_parts.append(
        "**Unified diff:**\n```diff\n"
        + snapshot.diff_text
        + "\n```\n"
        + ("_Note: diff was truncated._\n" if snapshot.diff_truncated else "")
    )
    user_content = "\n\n".join(user_parts)
    # Hard cap user message size for API limits
    max_user = int(os.environ.get("PR_REVIEW_MAX_PROMPT_CHARS", "200000"))
    if len(user_content) > max_user:
        user_content = user_content[:max_user] + "\n\n[... user context truncated ...]"

    messages = [
        SystemMessage(content=system),
        HumanMessage(content=user_content),
    ]
    logger.info("PR review LLM invoke model=%s", model_name)
    out = model.invoke(messages)
    text = getattr(out, "content", None) or str(out)
    if isinstance(text, list):
        text = "".join(
            b.get("text", str(b)) if isinstance(b, dict) else str(b) for b in text
        )
    return str(text).strip()
