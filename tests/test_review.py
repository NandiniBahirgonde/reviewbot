from fakes import FakeClient, finding

from reviewbot import report, review
from reviewbot.bench import make_diff
from reviewbot.diff import parse
from reviewbot.llm import ClaudeReviewer

BEFORE = "def f(xs):\n    if not xs:\n        return 0\n    return sum(xs) / len(xs)\n"
AFTER = "def f(xs):\n    total = sum(xs)\n    return total / len(xs)\n"


def patches():
    return parse(make_diff("m.py", BEFORE, AFTER))


def test_llm_findings_are_validated():
    client = FakeClient({"m.py": [
        finding(3),                       # good
        finding(4),                       # 1 line off: snapped to line 3, then deduped with the first
        finding(40),                      # far away: hallucinated location, dropped
        finding(2, confidence=0.3),       # below confidence threshold
    ]})
    out = review.run(patches(), reviewer=ClaudeReviewer(client=client))
    assert [(f.line, f.confidence) for f in out] == [(3, 0.9)]


def test_request_shape():
    client = FakeClient({})
    ClaudeReviewer(client=client, effort="medium").review(patches()[0])
    req = client.requests[0]
    assert req["model"] == "claude-opus-5-5"
    assert req["output_config"]["effort"] == "medium"
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert "<diff" in req["messages"][0]["content"]
    assert "untrusted" in req["system"]


def test_refusal_yields_no_findings():
    client = FakeClient({"m.py": [finding(3)]}, stop_reason="refusal")
    assert ClaudeReviewer(client=client).review(patches()[0]) == []


def test_both_providers_merge():
    p = parse(make_diff("k.py", "x = 1\n", "x = 1\npassword = 'hunter2hunter2'\n"))
    client = FakeClient({"k.py": [finding(2, severity="critical", category="security")]})
    out = review.run(p, provider="both", reviewer=ClaudeReviewer(client=client))
    assert len(out) == 1 and "claude" in out[0].source and "rules" in out[0].source


def test_whole_file_context(tmp_path):
    (tmp_path / "m.py").write_text(AFTER)
    client = FakeClient({})
    ClaudeReviewer(client=client, repo_root=str(tmp_path)).review(patches()[0])
    assert "<file_after_change" in client.requests[0]["messages"][0]["content"]


def test_context_cannot_escape_repo_root(tmp_path):
    p = parse(make_diff("../../etc/passwd", "a\n", "b\n"))[0]
    client = FakeClient({})
    ClaudeReviewer(client=client, repo_root=str(tmp_path)).review(p)
    assert "<file_after_change" not in client.requests[0]["messages"][0]["content"]


def test_github_payload_never_approves():
    out = review.run(patches(), reviewer=ClaudeReviewer(client=FakeClient({"m.py": [finding(3)]})))
    payload = report.github_review(out, 1, commit_id="abc")
    assert payload["event"] == "COMMENT"
    assert payload["comments"][0] == {**payload["comments"][0], "path": "m.py", "line": 3, "side": "RIGHT"}
    assert payload["commit_id"] == "abc"
