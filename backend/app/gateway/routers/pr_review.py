"""POST /api/pr-review/analyze — PR URL in, test-suggestions Markdown out."""

import asyncio
import logging

import httpx
from fastapi import APIRouter, HTTPException

from app.pr_review.fetcher import fetch_pr_snapshot
from app.pr_review.report_generator import generate_test_report
from app.pr_review.schemas import AnalyzeRequest, AnalyzeResponse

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
