"""Background worker: fetch PR -> deerflow pr_analyzer_agent (SKILL) -> POST callback."""

from __future__ import annotations

import asyncio
import logging

from deerflow.agents.pr_analyzer import get_pr_analyzer_graph

from app.pr_review.callback_client import post_report
from app.pr_review.fetcher import fetch_pr_snapshot
from app.pr_review.job_store import (
    get_job,
    get_semaphore,
    set_job_completed,
    set_job_failed,
    set_job_running,
    STATUS_COMPLETED,
    STATUS_FAILED,
)

logger = logging.getLogger(__name__)


def _run_pr_analyzer(snapshot):
    """Sync: invoke deerflow pr_analyzer_agent graph (4 nodes per SKILL.md)."""
    import json

    graph = get_pr_analyzer_graph()
    initial = {
        "pr_url": snapshot.pr_url,
        "snapshot": snapshot.model_dump(),
        "change_points": [],
        "impact_text": "",
        "report_json": [],
        "error": "",
    }
    final = graph.invoke(initial)
    report_json = final.get("report_json") or []
    report_markdown = json.dumps(report_json, ensure_ascii=False, indent=2)
    return {"report_json": report_json, "report_markdown": report_markdown}


async def process_one_job(job_id: str) -> None:
    sem = get_semaphore()
    async with sem:
        job = await get_job(job_id)
        if not job or job.status not in ("pending",):
            return
        await set_job_running(job_id)
        pr_url = job.pr_url
        callback_url = job.callback_url
        try:
            snapshot = await fetch_pr_snapshot(pr_url)
        except Exception as e:
            logger.exception("fetch_pr_snapshot failed job_id=%s", job_id)
            await set_job_failed(job_id, str(e))
            await post_report(callback_url, job_id, pr_url, STATUS_FAILED, error=str(e))
            return
        try:
            result = await asyncio.to_thread(_run_pr_analyzer, snapshot)
        except Exception as e:
            logger.exception("pr_analyzer_agent failed job_id=%s", job_id)
            await set_job_failed(job_id, str(e))
            await post_report(callback_url, job_id, pr_url, STATUS_FAILED, error=str(e))
            return
        await set_job_completed(
            job_id,
            report_markdown=result.get("report_markdown"),
            report_json=result.get("report_json"),
        )
        await post_report(
            callback_url,
            job_id,
            pr_url,
            STATUS_COMPLETED,
            report_markdown=result.get("report_markdown"),
            report_json=result.get("report_json"),
        )
