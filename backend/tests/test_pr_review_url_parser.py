"""Tests for PR review URL parsing."""

import pytest

from app.pr_review.url_parser import parse_github_pr_url


def test_parse_github_pr_ok():
    p = parse_github_pr_url("https://github.com/octocat/Hello-World/pull/123")
    assert p.owner == "octocat"
    assert p.repo == "Hello-World"
    assert p.pull_number == 123
    assert "pull/123" in p.canonical_url


def test_parse_without_scheme():
    p = parse_github_pr_url("github.com/foo/bar/pull/1")
    assert p.owner == "foo"
    assert p.repo == "bar"
    assert p.pull_number == 1


def test_reject_non_github():
    with pytest.raises(ValueError, match="not allowed"):
        parse_github_pr_url("https://evil.com/github.com/x/y/pull/1")


def test_reject_invalid():
    with pytest.raises(ValueError, match="Invalid"):
        parse_github_pr_url("https://github.com/a/b/issues/1")
