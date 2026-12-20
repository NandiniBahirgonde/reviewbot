import json
from types import SimpleNamespace


class FakeClient:
    """Stands in for anthropic.Anthropic(): returns canned findings per file path."""

    def __init__(self, by_path, stop_reason="end_turn"):
        self.by_path = by_path
        self.stop_reason = stop_reason
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        prompt = kwargs["messages"][0]["content"]
        findings = next((v for k, v in self.by_path.items() if f"File: {k}" in prompt), [])
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            usage=SimpleNamespace(input_tokens=100, output_tokens=20),
            content=[SimpleNamespace(type="text", text=json.dumps({"findings": findings}))],
        )


def finding(line, severity="high", category="bug", confidence=0.9, title="Problem"):
    return {"line": line, "severity": severity, "category": category, "title": title,
            "explanation": "Explained.", "suggestion": "Fix it.", "confidence": confidence}
