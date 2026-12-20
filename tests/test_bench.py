from fakes import FakeClient, finding

from reviewbot import bench
from reviewbot.llm import ClaudeReviewer


def test_rules_baseline_is_stable():
    s = bench.summarise(bench.run("rules"))
    assert s["bugs"] == 15
    assert s["clean_cases_flagged"] == 0
    assert s["recall"] >= 0.4 and s["precision"] == 1.0


def test_scoring_counts_hits_and_false_alarms():
    case = {"id": "t", "kind": "logic", "path": "a.py", "before": "a = 1\n",
            "after": "a = 1\nb = a / 0\nc = 2\n", "bugs": [{"contains": "b = a / 0", "note": "div by zero"}]}
    hit = bench.score_case(case, "claude", ClaudeReviewer(client=FakeClient({"a.py": [finding(2)]})))
    assert (hit.found, hit.true_findings, hit.false_alarms) == (1, 1, [])
    miss = bench.score_case({**case, "after": "a = 1\nb = a / 0\n" + "x\n" * 10 + "c = 2\n"}, "claude",
                            ClaudeReviewer(client=FakeClient({"a.py": [finding(13)]})))
    assert miss.found == 0 and len(miss.false_alarms) == 1
