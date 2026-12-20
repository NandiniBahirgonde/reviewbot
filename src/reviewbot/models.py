from __future__ import annotations

from dataclasses import asdict, dataclass

SEVERITIES = ("critical", "high", "medium", "low")
CATEGORIES = ("bug", "security", "performance", "reliability", "maintainability")


@dataclass
class Finding:
    path: str
    line: int
    severity: str  # critical | high | medium | low
    category: str  # bug | security | performance | reliability | maintainability
    title: str
    explanation: str
    suggestion: str = ""
    confidence: float = 0.8
    source: str = "claude"  # which reviewer produced it

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def rank(self) -> tuple[int, float]:
        return (SEVERITIES.index(self.severity) if self.severity in SEVERITIES else 9, -self.confidence)
