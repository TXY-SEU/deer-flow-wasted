"""Dispatch PR URL to provider fetcher."""

from app.pr_review.github_api_fetcher import fetch_github_pr
from app.pr_review.schemas import PrSnapshot
from app.pr_review.url_parser import parse_github_pr_url


async def fetch_pr_snapshot(pr_url: str) -> PrSnapshot:
    parsed = parse_github_pr_url(pr_url)
    return await fetch_github_pr(parsed)
