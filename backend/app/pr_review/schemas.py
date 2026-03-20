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


# Async submit: multiple PR URLs, each with callback_url
class SubmitTaskItem(BaseModel):
    pr_url: str = Field(..., description="GitHub PR URL")
    callback_url: str = Field(..., description="URL to POST report when done (e.g. https://your-server/webhook)")


class SubmitRequest(BaseModel):
    tasks: list[SubmitTaskItem] = Field(..., min_length=1, max_length=50, description="List of PR URL + callback URL")


class SubmitResponse(BaseModel):
    ok: bool = True
    job_ids: list[str] = Field(..., description="Job IDs to query status or await callback")


class JobStatusResponse(BaseModel):
    job_id: str
    pr_url: str
    callback_url: str
    status: str = Field(..., description="pending | running | completed | failed")
    created_at: str = ""
    updated_at: str = ""
    report_markdown: str | None = None
    report_json: list | None = None
    error: str | None = None
