"""In-memory job store for async PR review tasks. Isolated from deerflow core."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"


@dataclass
class Job:
    job_id: str
    pr_url: str
    callback_url: str
    status: str = STATUS_PENDING
    created_at: str = ""
    updated_at: str = ""
    report_markdown: str | None = None
    report_json: list | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat()
        if not self.updated_at:
            self.updated_at = self.created_at


_store: dict[str, Job] = {}
_lock = asyncio.Lock()
_max_concurrent = 3
_semaphore: asyncio.Semaphore | None = None


def _sem() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(_max_concurrent)
    return _semaphore


async def add_job(pr_url: str, callback_url: str) -> str:
    job_id = str(uuid.uuid4())[:12]
    job = Job(job_id=job_id, pr_url=pr_url, callback_url=callback_url)
    async with _lock:
        _store[job_id] = job
    return job_id


async def get_job(job_id: str) -> Job | None:
    async with _lock:
        return _store.get(job_id)


async def set_job_running(job_id: str) -> None:
    async with _lock:
        j = _store.get(job_id)
        if j:
            j.status = STATUS_RUNNING
            j.updated_at = datetime.now(timezone.utc).isoformat()


async def set_job_completed(
    job_id: str,
    report_markdown: str | None = None,
    report_json: list | None = None,
) -> None:
    async with _lock:
        j = _store.get(job_id)
        if j:
            j.status = STATUS_COMPLETED
            j.report_markdown = report_markdown
            j.report_json = report_json
            j.updated_at = datetime.now(timezone.utc).isoformat()


async def set_job_failed(job_id: str, error: str) -> None:
    async with _lock:
        j = _store.get(job_id)
        if j:
            j.status = STATUS_FAILED
            j.error = error
            j.updated_at = datetime.now(timezone.utc).isoformat()


def get_semaphore() -> asyncio.Semaphore:
    return _sem()
