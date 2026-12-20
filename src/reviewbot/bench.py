"""Planted-bug benchmark: precision, recall and false positives on clean changes."""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import review
from .diff import parse

DEFAULT_CASES = Path(__file__).resolve().parent / "bench_cases.yaml"
TOLERANCE = 2  # lines


@dataclass
class CaseScore:
    id: str
    kind: str
    bugs: int
    found: int
    findings: int
    true_findings: int
    missed: list[str] = field(default_factory=list)
    false_alarms: list[str] = field(default_factory=list)


def make_diff(path: str, before: str, after: str) -> str:
    lines = difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                 fromfile=f"a/{path}", tofile=f"b/{path}", n=3)
    return f"diff --git a/{path} b/{path}\n" + "".join(lines)


def _bug_lines(after: str, bug: dict) -> int:
    for i, line in enumerate(after.splitlines(), start=1):
        if bug["contains"] in line:
            return i
    raise ValueError(f"bug marker not found: {bug['contains']!r}")


def score_case(case: dict, provider: str, reviewer=None, min_confidence: float = 0.6) -> CaseScore:
    patches = parse(make_diff(case["path"], case["before"], case["after"]))
    findings = review.run(patches, provider=provider, reviewer=reviewer, min_confidence=min_confidence)
    bug_lines = [(_bug_lines(case["after"], b), b) for b in case["bugs"]]
    hit_bugs = {i for i, (ln, _) in enumerate(bug_lines) if any(abs(f.line - ln) <= TOLERANCE for f in findings)}
    true_findings = [f for f in findings if any(abs(f.line - ln) <= TOLERANCE for ln, _ in bug_lines)]
    return CaseScore(
        id=case["id"], kind=case["kind"], bugs=len(bug_lines), found=len(hit_bugs),
        findings=len(findings), true_findings=len(true_findings),
        missed=[b["note"] for i, (_, b) in enumerate(bug_lines) if i not in hit_bugs],
        false_alarms=[f"{f.line}: {f.title}" for f in findings if f not in true_findings],
    )


def run(provider: str = "rules", cases_path: str | Path | None = None, reviewer=None) -> list[CaseScore]:
    cases = yaml.safe_load(Path(cases_path or DEFAULT_CASES).read_text(encoding="utf-8"))["cases"]
    return [score_case(c, provider, reviewer) for c in cases]


def summarise(scores: list[CaseScore]) -> dict:
    bugs = sum(s.bugs for s in scores)
    found = sum(s.found for s in scores)
    findings = sum(s.findings for s in scores)
    true = sum(s.true_findings for s in scores)
    precision = true / findings if findings else 1.0
    recall = found / bugs if bugs else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    clean = [s for s in scores if s.kind == "clean"]
    by_kind = {}
    for kind in sorted({s.kind for s in scores} - {"clean"}):
        group = [s for s in scores if s.kind == kind]
        by_kind[kind] = {"found": sum(s.found for s in group), "bugs": sum(s.bugs for s in group)}
    return {"bugs": bugs, "found": found, "recall": round(recall, 3), "precision": round(precision, 3),
            "f1": round(f1, 3), "findings": findings, "by_kind": by_kind,
            "clean_cases_flagged": sum(1 for s in clean if s.findings), "clean_cases": len(clean)}


def render(scores: list[CaseScore], provider: str) -> str:
    s = summarise(scores)
    out = [f"ReviewBot benchmark (provider: {provider})", ""]
    out.append(f"{'case':<26}{'kind':<10}{'bugs found':<12}{'findings':<10}notes")
    for c in scores:
        notes = "; ".join([f"missed: {m}" for m in c.missed] + [f"false alarm: {f}" for f in c.false_alarms])
        out.append(f"{c.id:<26}{c.kind:<10}{f'{c.found}/{c.bugs}':<12}{c.findings:<10}{notes}")
    out += ["", *(f"{k:<10} bugs found {v['found']}/{v['bugs']}" for k, v in s["by_kind"].items()),
            f"Recall     {s['recall']:.0%}  ({s['found']}/{s['bugs']} planted bugs found)",
            f"Precision  {s['precision']:.0%}  ({s['findings']} findings)",
            f"F1         {s['f1']:.2f}",
            f"Clean changes flagged: {s['clean_cases_flagged']}/{s['clean_cases']}"]
    return "\n".join(out)


def to_json(scores: list[CaseScore]) -> str:
    return json.dumps({"summary": summarise(scores), "cases": [c.__dict__ for c in scores]}, indent=2)
