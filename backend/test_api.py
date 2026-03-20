#!/usr/bin/env python3
"""Call POST /api/pr-review/submit (Plan B), poll until done, save report to report/."""

import json
import sys
import time
from pathlib import Path

import httpx

BASE = "http://localhost:8001"
PR_URL = "https://github.com/TXY-SEU/deer-flow/pull/1"  # 改成你要测的 PR
REPORT_DIR = Path(__file__).resolve().parent / "report"


def main() -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    # Plan B: submit -> worker 走 pr_analyzer_agent -> 结果可被 GET /jobs 拿到
    r = httpx.post(
        f"{BASE}/api/pr-review/submit",
        json={"tasks": [{"pr_url": PR_URL, "callback_url": "http://localhost:19999/callback"}]},
        timeout=30.0,
    )
    r.raise_for_status()
    data = r.json()
    job_ids = data.get("job_ids", [])
    if not job_ids:
        print("no job_ids")
        sys.exit(1)
    job_id = job_ids[0]
    print(f"job_id={job_id}, polling...")
    while True:
        r2 = httpx.get(f"{BASE}/api/pr-review/jobs/{job_id}", timeout=10.0)
        r2.raise_for_status()
        job = r2.json()
        status = job.get("status", "")
        print(f"  status={status}")
        if status == "completed":
            out = {
                "job_id": job_id,
                "pr_url": job.get("pr_url"),
                "status": status,
                "report_json": job.get("report_json"),
                "report_markdown": job.get("report_markdown"),
            }
            (REPORT_DIR / f"{job_id}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
            if job.get("report_markdown"):
                (REPORT_DIR / f"{job_id}.md").write_text(job["report_markdown"], encoding="utf-8")
            print(f"saved to {REPORT_DIR / job_id}.json and .md")
            break
        if status == "failed":
            print("job failed:", job.get("error"))
            (REPORT_DIR / f"{job_id}.json").write_text(
                json.dumps({"job_id": job_id, "status": status, "error": job.get("error")}, ensure_ascii=False),
                encoding="utf-8",
            )
            sys.exit(1)
        time.sleep(5)


if __name__ == "__main__":
    main()
