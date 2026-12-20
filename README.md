# ReviewBot 🔍

**AI code review for GitHub pull requests, with a benchmark that shows how well it works.**

ReviewBot reads a pull request, sends each changed file to Claude with a reviewer prompt and a strict JSON schema, checks every finding, and posts the ones that survive as inline review comments. It's built to stay quiet when there's nothing wrong, because a reviewer that nags gets ignored.

```
PR diff ─▶ parse (exact new-side line numbers) ─▶ Claude, one request per file, structured output
                                                   + optional offline rule-based reviewer
        ─▶ validate: snap or drop wrong line numbers, confidence threshold, dedupe, rank
        ─▶ inline GitHub review comments (event: COMMENT, never APPROVE)
```

## Why it's different from "paste the diff into a chatbot"

- **Every comment lands on a real changed line.** The model sees the diff with new-side line numbers and must cite them. A finding up to 3 lines off is moved to the nearest changed line; anything further away is dropped as a made-up location.
- **Structured output, not prose.** Findings come back as schema-validated JSON (`severity`, `category`, `confidence`, `suggestion`), so they can be filtered, ranked and benchmarked.
- **It's measured.** `reviewbot bench` runs 17 realistic changes with **15 planted bugs** (off-by-one, missing `await`, an always-true auth check, a lock leak, SQL and shell injection...) and **4 clean changes** that must produce no comments. It reports precision, recall and F1.
- **It resists prompt injection.** The diff is attacker-controlled. The model is told the code is untrusted data, and instructions aimed at AI reviewers are reported as security findings instead of being followed. There's a benchmark case for exactly this.
- **It never approves or blocks on its own.** Reviews are posted as `COMMENT`. `--fail-on high` can fail a CI check if you opt in.
- **It works without a key.** PRs from forks don't get CI secrets, so the Action falls back to an offline rule-based reviewer instead of failing.

## Use it on your repo (GitHub Action)

```yaml
# .github/workflows/reviewbot.yml
name: ReviewBot
on:
  pull_request:
    types: [opened, synchronize, reopened]
permissions:
  contents: read
  pull-requests: write
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: NandiniBahirgonde/reviewbot@main
        with:
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
          # fail-on: high        # optional: fail the check on high/critical findings
```

Add `ANTHROPIC_API_KEY` under **Settings → Secrets and variables → Actions**. This repository reviews its own PRs with the same workflow.

## Use it locally

```bash
pip install -e .
export ANTHROPIC_API_KEY=...                        # or: ant auth login

reviewbot review --git main                          # review your branch against main
reviewbot review --diff examples/sample.diff         # review a diff file
reviewbot review --pr owner/repo#123                 # needs GITHUB_TOKEN
reviewbot review --pr owner/repo#123 --post          # ...and post it as a review
reviewbot review --diff examples/sample.diff --provider rules   # offline, no key
```

Options: `--provider claude|rules|both`, `--model` (default `claude-opus-5-5`), `--effort low…max`, `--min-confidence`, `--min-severity`, `--format markdown|json`, `--repo-root` (gives the model the whole file for context), `--fail-on`.

## Benchmark

```bash
reviewbot bench --provider rules     # offline baseline, runs in CI
reviewbot bench                      # Claude (needs an API key, about 17 requests)
```

| Reviewer | Recall (15 planted bugs) | Precision | F1 | Clean changes flagged |
|---|---|---|---|---|
| Offline rules | 40% (6/15): security 4/6, logic 2/9 | 100% | 0.57 | 0/4 |
| Claude Opus 5.5 | *run `reviewbot bench` to fill in* | | | |

The rules baseline finds what grep can find: hard-coded keys, `shell=True`, `eval`, mutable defaults. It misses every bug that needs you to understand the code: the loop that skips the last element, the missing `await`, `if role == "admin" or "owner"`, the lock that's never released when `validate()` throws, the `sort()` that orders numbers as strings. Those are the bugs the LLM reviewer is for, and the benchmark is how to check that it finds them without crying wolf on the clean changes.

A finding counts as a hit if it's within 2 lines of a planted bug. Anything else counts as a false alarm.

## Design

See [DECISIONS.md](DECISIONS.md) for the trade-offs: one request per file, why the line-number validation exists, refusal and fallback handling, fork and secret safety, and cost.

```
src/reviewbot/
  diff.py         unified-diff parser with exact new-side line numbers
  llm.py          Claude reviewer (structured outputs, per-file requests in parallel)
  heuristics.py   offline rule-based reviewer (baseline + fallback)
  review.py       orchestration: validate, anchor, dedupe, rank
  report.py       Markdown / JSON / GitHub review payload
  github.py       minimal GitHub REST client (stdlib only)
  bench.py        planted-bug benchmark (+ bench_cases.yaml)
  cli.py          `reviewbot` command
action.yml        the GitHub Action
```

## Development

```bash
pip install -e ".[dev]"
pytest          # uses a fake Claude client, so no API calls
ruff check .
```

## Limitations

- It reviews one file at a time, with optional whole-file context. Bugs that only show up across files (for example, a changed function signature in one file and its callers in another) may be missed.
- 17 benchmark cases is a small suite. It's useful for catching regressions and comparing settings, not for claiming general accuracy.
- Large PRs are capped with `--max-files` (default 50) to keep costs bounded.

## License

MIT
