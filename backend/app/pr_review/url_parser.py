"""Parse and validate PR URLs (SSRF-safe host allowlist)."""

import re
from dataclasses import dataclass
from urllib.parse import urlparse

# Align with typical GitHub PR links consumed by pr_agent GithubProvider._parse_pr_url
_GITHUB_PR_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/pull/(?P<num>\d+)(?:/|$|\?|#)",
    re.IGNORECASE,
)

_ALLOWED_NETLOCS = frozenset({"github.com", "www.github.com"})


@dataclass
class ParsedGitHubPR:
    owner: str
    repo: str
    pull_number: int
    canonical_url: str


def parse_github_pr_url(pr_url: str) -> ParsedGitHubPR:
    raw = (pr_url or "").strip()
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urlparse(raw)
    netloc = (parsed.netloc or "").lower().split("@")[-1]  # basic user:pass strip
    if ":" in netloc:
        netloc = netloc.split(":")[0]
    if netloc not in _ALLOWED_NETLOCS:
        raise ValueError(
            f"Host not allowed: {netloc}. Only github.com PR URLs are supported."
        )
    m = _GITHUB_PR_RE.match(raw.split("#")[0].split("?")[0] if "?" in raw else raw)
    if not m:
        m = _GITHUB_PR_RE.match(raw)
    if not m:
        raise ValueError(
            "Invalid GitHub PR URL. Expected: https://github.com/<owner>/<repo>/pull/<number>"
        )
    owner = m.group("owner")
    repo = m.group("repo")
    num = int(m.group("num"))
    canonical = f"https://github.com/{owner}/{repo}/pull/{num}"
    return ParsedGitHubPR(owner=owner, repo=repo, pull_number=num, canonical_url=canonical)
