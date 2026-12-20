"""Render findings as Markdown, JSON or a GitHub review payload."""

from __future__ import annotations

import json
from collections import Counter

from .models import Finding

ICONS = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}
FOOTER = "\n\n<sub>🤖 ReviewBot: AI review. Verify before acting; it can be wrong.</sub>"


def comment_body(f: Finding) -> str:
    body = f"{ICONS.get(f.severity, '')} **{f.title}** ({f.severity} {f.category})\n\n{f.explanation}"
    if f.suggestion:
        fence = "```" if "\n" in f.suggestion or f.suggestion.strip().startswith(("def ", "return", "if ")) else ""
        body += f"\n\n**Suggested fix:** {f.suggestion}" if not fence else f"\n\n**Suggested fix:**\n{fence}\n{f.suggestion}\n{fence}"
    return body


def summary(findings: list[Finding], files_reviewed: int) -> str:
    if not findings:
        return f"✅ **ReviewBot** reviewed {files_reviewed} file(s) and found no blocking issues."
    counts = Counter(f.severity for f in findings)
    parts = ", ".join(f"{counts[s]} {s}" for s in ("critical", "high", "medium", "low") if counts[s])
    return f"**ReviewBot** reviewed {files_reviewed} file(s): {len(findings)} finding(s) ({parts})."


def markdown(findings: list[Finding], files_reviewed: int) -> str:
    lines = [summary(findings, files_reviewed), ""]
    for f in findings:
        lines.append(f"### `{f.path}:{f.line}`")
        lines.append(comment_body(f))
        lines.append("")
    return "\n".join(lines).rstrip() + FOOTER


def as_json(findings: list[Finding]) -> str:
    return json.dumps([f.to_dict() for f in findings], indent=2)


def github_review(findings: list[Finding], files_reviewed: int, commit_id: str | None = None) -> dict:
    """A payload for POST /repos/{owner}/{repo}/pulls/{n}/reviews.

    The event is always COMMENT: an AI reviewer should inform the human reviewer, never approve
    or block a merge on its own."""
    payload = {
        "event": "COMMENT",
        "body": summary(findings, files_reviewed) + FOOTER,
        "comments": [{"path": f.path, "line": f.line, "side": "RIGHT", "body": comment_body(f) + FOOTER}
                     for f in findings],
    }
    if commit_id:
        payload["commit_id"] = commit_id
    return payload
