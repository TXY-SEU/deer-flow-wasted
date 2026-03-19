"""
Fetch PR metadata and unified diff via GitHub REST API.

Uses the same HTTP resources as pr_agent's GithubProvider (PyGithub):
  - GET /repos/{owner}/{repo}/pulls/{pull_number}  (JSON for title, body, base/head)
  - GET /repos/{owner}/{repo}/pulls/{pull_number}  Accept: application/vnd.github.diff
  - GET /repos/{owner}/{repo}/pulls/{pull_number}/files  (paginated file list + per-file patches)
  - GET /repos/{owner}/{repo}/compare/{base}...{head}  for merge-base (optional)

No dependency on pr_agent package (avoids config.toml / starlette_context).
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from app.pr_review.schemas import PrSnapshot
from app.pr_review.url_parser import ParsedGitHubPR

logger = logging.getLogger(__name__)

GITHUB_API_VERSION = "2022-11-28"
DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_MAX_DIFF_CHARS = 120_000
DEFAULT_MAX_FILES_LIST = 200


def _headers(token: str | None) -> dict[str, str]:
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
    }
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _diff_headers(token: str | None) -> dict[str, str]:
    h = {
        "Accept": "application/vnd.github.diff",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
    }
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


async def fetch_github_pr(parsed: ParsedGitHubPR) -> PrSnapshot:
    """
    Pull PR title/body, file list, and unified diff text.

    Token: GITHUB_TOKEN or GH_TOKEN (optional for public repos; raises on 401/404 for private).
    """
    api_base = os.environ.get("GITHUB_API_BASE", DEFAULT_API_BASE).rstrip("/")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or None
    max_diff = int(os.environ.get("PR_REVIEW_MAX_DIFF_CHARS", str(DEFAULT_MAX_DIFF_CHARS)))
    max_files = int(os.environ.get("PR_REVIEW_MAX_FILES_LIST", str(DEFAULT_MAX_FILES_LIST)))

    owner, repo, num = parsed.owner, parsed.repo, parsed.pull_number
    pull_path = f"{api_base}/repos/{owner}/{repo}/pulls/{num}"

    async with httpx.AsyncClient(timeout=120.0) as client:
        r = await client.get(pull_path, headers=_headers(token))
        if r.status_code == 401:
            raise RuntimeError("GitHub API returned 401. Set GITHUB_TOKEN for private repos.")
        r.raise_for_status()
        pr: dict[str, Any] = r.json()

        title = pr.get("title") or ""
        body = pr.get("body") or ""
        base_sha = (pr.get("base") or {}).get("sha") or ""
        head_sha = (pr.get("head") or {}).get("sha") or ""

        merge_base_sha: str | None = None
        if base_sha and head_sha:
            try:
                cmp_url = f"{api_base}/repos/{owner}/{repo}/compare/{base_sha}...{head_sha}"
                cr = await client.get(cmp_url, headers=_headers(token))
                if cr.is_success:
                    merge_base_sha = (cr.json().get("merge_base_commit") or {}).get("sha")
            except Exception as e:
                logger.debug("merge_base fetch skipped: %s", e)

        # Unified diff (same as pr_agent underlying GET pull with diff accept)
        dr = await client.get(pull_path, headers=_diff_headers(token))
        dr.raise_for_status()
        diff_text = dr.text or ""
        diff_truncated = False
        if len(diff_text) > max_diff:
            diff_text = diff_text[:max_diff] + "\n\n[... diff truncated by PR_REVIEW_MAX_DIFF_CHARS ...]\n"
            diff_truncated = True

        # File list (paginated) — mirrors pr.get_files()
        files_parts: list[str] = []
        page = 1
        per_page = 100
        total = 0
        while total < max_files:
            fr = await client.get(
                f"{pull_path}/files",
                headers=_headers(token),
                params={"page": page, "per_page": per_page},
            )
            fr.raise_for_status()
            batch: list[dict[str, Any]] = fr.json()
            if not batch:
                break
            for f in batch:
                if total >= max_files:
                    break
                fn = f.get("filename", "")
                st = f.get("status", "")
                ad = f.get("additions")
                dl = f.get("deletions")
                patch = f.get("patch") or ""
                patch_preview = (patch[:800] + "…") if len(patch) > 800 else patch
                files_parts.append(
                    f"- **{fn}** ({st}) +{ad}/-{dl}\n```diff\n{patch_preview}\n```\n"
                    if patch_preview
                    else f"- **{fn}** ({st}) +{ad}/-{dl}\n"
                )
                total += 1
            if len(batch) < per_page:
                break
            page += 1

        if total >= max_files:
            files_parts.append(f"\n_(Listed first {max_files} files; PR may have more.)_\n")

    return PrSnapshot(
        pr_url=parsed.canonical_url,
        title=title,
        body=body,
        base_sha=base_sha,
        head_sha=head_sha,
        merge_base_sha=merge_base_sha,
        diff_text=diff_text,
        diff_truncated=diff_truncated,
        files_summary="\n".join(files_parts),
        provider="github",
    )
