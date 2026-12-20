"""``reviewbot`` command line."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import __version__, bench, github, report, review
from .diff import parse


def _load_diff(args: argparse.Namespace) -> tuple[str, dict | None]:
    if args.pr:
        repo, _, number = args.pr.partition("#")
        token = os.environ.get("GITHUB_TOKEN") or sys.exit("GITHUB_TOKEN is required for --pr")
        return github.get_pr_diff(repo, int(number), token), github.get_pr(repo, int(number), token)
    if args.git:
        out = subprocess.run(["git", "diff", "--no-color", f"{args.git}...HEAD"], capture_output=True,
                             text=True, check=True)
        return out.stdout, None
    if args.diff and args.diff != "-":
        return Path(args.diff).read_text(encoding="utf-8"), None
    return sys.stdin.read(), None


def _reviewer(args: argparse.Namespace):
    if args.provider == "rules":
        return None
    from .llm import ClaudeReviewer

    return ClaudeReviewer(model=args.model, effort=args.effort, repo_root=args.repo_root)


def cmd_review(args: argparse.Namespace) -> int:
    diff_text, pr = _load_diff(args)
    patches = parse(diff_text)
    reviewable = [p for p in patches if p.should_review]
    if len(reviewable) > args.max_files:
        print(f"[reviewbot] {len(reviewable)} files changed; reviewing the first {args.max_files}", file=sys.stderr)
        reviewable = reviewable[: args.max_files]
    reviewer = _reviewer(args)
    findings = review.run(reviewable, provider=args.provider, min_confidence=args.min_confidence,
                          min_severity=args.min_severity, reviewer=reviewer)

    if args.format == "json":
        print(report.as_json(findings))
    else:
        print(report.markdown(findings, len(reviewable)))
    if reviewer is not None:
        print(f"[reviewbot] usage: {json.dumps(reviewer.usage)}", file=sys.stderr)

    if args.post:
        if not pr:
            print("[reviewbot] --post needs --pr", file=sys.stderr)
            return 2
        repo, _, number = args.pr.partition("#")
        payload = report.github_review(findings, len(reviewable), commit_id=pr["head"]["sha"])
        result = github.post_review(repo, int(number), os.environ["GITHUB_TOKEN"], payload)
        print(f"[reviewbot] posted review: {result.get('html_url', '')}", file=sys.stderr)

    if args.fail_on:
        order = ["critical", "high", "medium", "low"]
        worst = order.index(args.fail_on)
        if any(order.index(f.severity) <= worst for f in findings):
            return 1
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    reviewer = _reviewer(args)
    scores = bench.run(args.provider, args.cases, reviewer=reviewer)
    print(bench.to_json(scores) if args.json else bench.render(scores, args.provider))
    if reviewer is not None:
        print(f"[reviewbot] usage: {json.dumps(reviewer.usage)}", file=sys.stderr)
    return 0


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--provider", choices=["claude", "rules", "both"], default="claude",
                   help="claude (LLM), rules (offline heuristics) or both")
    p.add_argument("--model", default="claude-opus-5-5")
    p.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--repo-root", help="checkout of the PR head, to give the model whole-file context")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reviewbot", description="AI code review for pull requests.")
    p.add_argument("--version", action="version", version=f"reviewbot {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("review", help="review a diff")
    src = r.add_mutually_exclusive_group()
    src.add_argument("--diff", help="unified diff file ('-' or omitted: stdin)")
    src.add_argument("--git", metavar="BASE", help="review `git diff BASE...HEAD`")
    src.add_argument("--pr", metavar="OWNER/REPO#N", help="fetch a GitHub pull request (needs GITHUB_TOKEN)")
    _common(r)
    r.add_argument("--format", choices=["markdown", "json"], default="markdown")
    r.add_argument("--min-confidence", type=float, default=0.6)
    r.add_argument("--min-severity", choices=["critical", "high", "medium", "low"], default="low")
    r.add_argument("--max-files", type=int, default=50)
    r.add_argument("--post", action="store_true", help="post the review on the PR (with --pr)")
    r.add_argument("--fail-on", choices=["critical", "high", "medium", "low"],
                   help="exit 1 if a finding at or above this severity exists")
    r.set_defaults(func=cmd_review)

    b = sub.add_parser("bench", help="run the planted-bug benchmark")
    _common(b)
    b.add_argument("--cases", help="custom cases YAML")
    b.add_argument("--json", action="store_true")
    b.set_defaults(func=cmd_bench)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
