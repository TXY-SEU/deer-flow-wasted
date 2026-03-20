"""POST report to callback_url. Isolated from deerflow core."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


async def post_report(
    callback_url: str,
    job_id: str,
    pr_url: str,
    status: str,
    report_markdown: str | None = None,
    report_json: list | None = None,
    error: str | None = None,
) -> bool:
    payload: dict[str, Any] = {
        "job_id": job_id,
        "pr_url": pr_url,
        "status": status,
    }
    if report_markdown is not None:
        payload["report_markdown"] = report_markdown
    if report_json is not None:
        payload["report_json"] = report_json
    if error is not None:
        payload["error"] = error
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(callback_url, json=payload)
            r.raise_for_status()
            logger.info("Callback POST %s job_id=%s status=%s", callback_url, job_id, r.status_code)
            return True
    except Exception as e:
        logger.exception("Callback POST failed %s job_id=%s: %s", callback_url, job_id, e)
        return False
