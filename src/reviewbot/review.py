"""Orchestration: pick files, run reviewers, validate and rank what they report."""

from __future__ import annotations

from collections.abc import Iterable

from . import heuristics
from .diff import FilePatch
from .models import SEVERITIES, Finding

SNAP_DISTANCE = 3  # how far a reported line may be moved to land on a changed line


def anchor(finding: Finding, patch: FilePatch) -> Finding | None:
    """Make sure a finding points at a line GitHub will accept, or drop it.

    Models sometimes cite a line a little off. We snap to the nearest added line within a few lines;
    anything further away is likely a hallucinated location, and a wrong location is worse than none."""
    if finding.line in patch.commentable_lines:
        return finding
    added = sorted(patch.added_lines)
    if not added:
        return None
    nearest = min(added, key=lambda n: abs(n - finding.line))
    if abs(nearest - finding.line) <= SNAP_DISTANCE:
        finding.line = nearest
        return finding
    return None


def dedupe(findings: Iterable[Finding]) -> list[Finding]:
    best: dict[tuple[str, int, str], Finding] = {}
    for f in findings:
        key = (f.path, f.line, f.category)
        if key not in best or f.rank < best[key].rank:
            if key in best and best[key].source != f.source:
                f.source = f"{f.source}+{best[key].source}"
            best[key] = f
    return sorted(best.values(), key=lambda f: (f.rank, f.path, f.line))


def run(patches: list[FilePatch], provider: str = "claude", min_confidence: float = 0.6,
        min_severity: str = "low", reviewer=None) -> list[Finding]:
    """provider: 'claude', 'rules' or 'both'."""
    targets = [p for p in patches if p.should_review]
    by_path = {p.path: p for p in targets}
    raw: list[Finding] = []
    if provider in ("rules", "both"):
        for p in targets:
            raw.extend(heuristics.review(p))
    if provider in ("claude", "both"):
        if reviewer is None:
            from .llm import ClaudeReviewer

            reviewer = ClaudeReviewer()
        raw.extend(reviewer.review_all(targets))

    cutoff = SEVERITIES.index(min_severity)
    kept = []
    for f in raw:
        if f.path not in by_path or f.confidence < min_confidence:
            continue
        if f.severity not in SEVERITIES or SEVERITIES.index(f.severity) > cutoff:
            continue
        anchored = anchor(f, by_path[f.path])
        if anchored:
            kept.append(anchored)
    return dedupe(kept)
