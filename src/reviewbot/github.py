"""Minimal GitHub REST client (standard library only)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

API = os.environ.get("GITHUB_API_URL", "https://api.github.com")


class GitHubError(RuntimeError):
    pass


def _request(method: str, path: str, token: str, accept: str = "application/vnd.github+json",
             body: dict | None = None) -> bytes:
    req = urllib.request.Request(
        f"{API}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": accept,
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "reviewbot"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise GitHubError(f"{method} {path} -> {exc.code}: {exc.read().decode(errors='replace')[:300]}") from exc


def get_pr(repo: str, number: int, token: str) -> dict:
    return json.loads(_request("GET", f"/repos/{repo}/pulls/{number}", token))


def get_pr_diff(repo: str, number: int, token: str) -> str:
    return _request("GET", f"/repos/{repo}/pulls/{number}", token, accept="application/vnd.github.diff").decode()


def post_review(repo: str, number: int, token: str, payload: dict) -> dict:
    try:
        return json.loads(_request("POST", f"/repos/{repo}/pulls/{number}/reviews", token, body=payload))
    except GitHubError as exc:
        if "422" not in str(exc) or not payload.get("comments"):
            raise
        # A comment GitHub couldn't place (e.g. the PR moved on): fold everything into the review body.
        fallback = {k: v for k, v in payload.items() if k != "comments"}
        details = "\n\n".join(f"**`{c['path']}:{c['line']}`**\n{c['body']}" for c in payload["comments"])
        fallback["body"] = payload["body"] + "\n\n---\n\n" + details
        return json.loads(_request("POST", f"/repos/{repo}/pulls/{number}/reviews", token, body=fallback))
