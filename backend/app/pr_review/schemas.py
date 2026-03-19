"""Pydantic models for PR review API."""

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    pr_url: str = Field(..., description="GitHub pull request URL, e.g. https://github.com/org/repo/pull/1")


class PrSnapshot(BaseModel):
    pr_url: str
    title: str = ""
    body: str = ""
    base_sha: str = ""
    head_sha: str = ""
    merge_base_sha: str | None = None
    diff_text: str = ""
    diff_truncated: bool = False
    files_summary: str = ""
    provider: str = "github"


class AnalyzeResponse(BaseModel):
    ok: bool = True
    pr_url: str
    report_markdown: str
    meta: dict = Field(default_factory=dict)
