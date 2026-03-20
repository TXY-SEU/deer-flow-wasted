"""PR review: sync /analyze and async /submit with callback. No deerflow agent/sandbox."""

import asyncio
import logging

import httpx
from fastapi import APIRouter, HTTPException

from app.pr_review.fetcher import fetch_pr_snapshot
from app.pr_review.job_store import add_job, get_job
from app.pr_review.report_generator import generate_test_report
from app.pr_review.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    JobStatusResponse,
    SubmitRequest,
    SubmitResponse,
)
from app.pr_review.worker import process_one_job

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/pr-review", tags=["pr-review"])


@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    summary="Analyze GitHub PR and return test suggestions",
    description=(
        "Fetches PR metadata and unified diff via GitHub REST API (same resources as pr_agent "
        "GithubProvider). Generates a Markdown report using the configured DeerFlow LLM."
    ),
)
async def analyze_pr(req: AnalyzeRequest) -> AnalyzeResponse:
    try:
        snapshot = await fetch_pr_snapshot(req.pr_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=502,
            detail=f"GitHub API error: {e.response.status_code} {e.response.text[:500]}",
        ) from e
    except Exception as e:
        logger.exception("fetch_pr_snapshot failed")
        raise HTTPException(status_code=502, detail=f"Failed to fetch PR: {e}") from e

    try:
        report = await asyncio.to_thread(generate_test_report, snapshot)
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    except Exception as e:
        logger.exception("generate_test_report failed")
        raise HTTPException(status_code=500, detail=f"Report generation failed: {e}") from e

    return AnalyzeResponse(
        ok=True,
        pr_url=snapshot.pr_url,
        report_markdown=report,
        meta={
            "provider": snapshot.provider,
            "base_sha": snapshot.base_sha,
            "head_sha": snapshot.head_sha,
            "diff_truncated": snapshot.diff_truncated,
        },
    )


@router.post(
    "/submit",
    response_model=SubmitResponse,
    summary="Submit PR URLs for async analysis, report POSTed to callback_url",
    description="Accepts multiple tasks (pr_url + callback_url). Each runs in background; on completion POSTs report to callback_url.",
)
async def submit_tasks(req: SubmitRequest) -> SubmitResponse:
    job_ids: list[str] = []
    for t in req.tasks:
        job_id = await add_job(pr_url=t.pr_url, callback_url=t.callback_url)
        job_ids.append(job_id)
        asyncio.create_task(process_one_job(job_id))
    return SubmitResponse(ok=True, job_ids=job_ids)


@router.get(
    "/jobs/{job_id}",
    response_model=JobStatusResponse,
    summary="Get job status and result",
)
async def get_job_status(job_id: str) -> JobStatusResponse:
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobStatusResponse(
        job_id=job.job_id,
        pr_url=job.pr_url,
        callback_url=job.callback_url,
        status=job.status,
        created_at=job.created_at,
        updated_at=job.updated_at,
        report_markdown=job.report_markdown,
        report_json=job.report_json,
        error=job.error,
    )
