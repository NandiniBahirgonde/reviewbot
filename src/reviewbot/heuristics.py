"""A fast, offline, rule-based reviewer.

It's the baseline the LLM reviewer is measured against, and it runs with no API key
(useful in forks, where CI secrets aren't available). It only looks at added lines.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .diff import FilePatch
from .models import Finding


@dataclass(frozen=True)
class Rule:
    id: str
    languages: tuple[str, ...]  # empty = any language
    pattern: re.Pattern[str]
    severity: str
    category: str
    title: str
    explanation: str
    suggestion: str = ""


R = re.compile
RULES: list[Rule] = [
    Rule("hardcoded-secret", (), R(r"""(?i)\b(api[_-]?key|secret|password|passwd|token)\b\s*[:=]\s*['"][^'"\s]{8,}['"]"""
                                   r"|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{36}\b|\bsk-ant-[\w-]{20,}"),
         "critical", "security", "Hard-coded credential",
         "A secret is committed to source control. Anyone with read access to the repo (and its history) can use it.",
         "Load it from an environment variable or a secret manager, and rotate the exposed value."),
    Rule("sql-injection", ("python", "javascript", "typescript", "java", "php", "ruby", "go"),
         R(r"""(?i)\b(execute|query|raw|exec)\s*\(\s*(f["']|["'][^"']*\b(select|insert|update|delete)\b[^"']*["']\s*(\+|%|\.format))"""),
         "critical", "security", "SQL built from string formatting",
         "User-controlled values inserted into SQL text allow SQL injection.",
         "Use parameterised queries (placeholders + a parameters tuple)."),
    Rule("shell-injection", ("python",), R(r"subprocess\.\w+\([^)]*shell\s*=\s*True|os\.system\(\s*f?['\"].*(\{|\+)"),
         "high", "security", "Shell command built from variables",
         "Running a shell with interpolated input allows command injection.",
         "Pass an argument list without shell=True, e.g. subprocess.run([\"ls\", path])."),
    Rule("eval", ("python", "javascript", "typescript"), R(r"(?<![\w.])eval\s*\(|(?<![\w.])exec\s*\(|new Function\("),
         "high", "security", "eval/exec on dynamic input",
         "Evaluating strings as code lets anyone who controls the string run arbitrary code.",
         "Parse the data instead (e.g. json.loads / ast.literal_eval)."),
    Rule("unsafe-deserialization", ("python",), R(r"pickle\.loads?\(|yaml\.load\((?![^)]*Loader\s*=\s*yaml\.SafeLoader)|marshal\.loads\("),
         "high", "security", "Unsafe deserialisation",
         "pickle / yaml.load can execute code embedded in the data.",
         "Use json, or yaml.safe_load."),
    Rule("tls-verify-off", (), R(r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false|InsecureSkipVerify\s*:\s*true"),
         "high", "security", "TLS certificate verification disabled",
         "Disabling verification allows man-in-the-middle attacks.", "Remove the flag or pin the correct CA bundle."),
    Rule("weak-hash", (), R(r"(?i)\b(md5|sha1)\s*\(|hashlib\.(md5|sha1)\(|createHash\(['\"](md5|sha1)"),
         "medium", "security", "Weak hash function",
         "MD5/SHA-1 are broken for security purposes (passwords, signatures).",
         "Use hashlib.sha256 for integrity, or bcrypt/argon2 for passwords."),
    Rule("mutable-default", ("python",), R(r"def \w+\([^)]*=\s*(\[\]|\{\}|set\(\))"),
         "medium", "bug", "Mutable default argument",
         "The default list/dict is created once and shared between calls, so state leaks across calls.",
         "Default to None and create the object inside the function."),
    Rule("bare-except", ("python",), R(r"^\s*except\s*:\s*(pass)?\s*$|except\s+Exception\s*:\s*pass\b"),
         "medium", "reliability", "Exception swallowed",
         "Catching everything (and passing) hides real failures, including KeyboardInterrupt with a bare except.",
         "Catch the specific exception and log or re-raise it."),
    Rule("is-literal", ("python",), R(r"\bis\s+(not\s+)?(['\"]|\d)"),
         "medium", "bug", "Identity comparison with a literal",
         "`is` compares object identity, not value; it may work by accident for small ints/interned strings.",
         "Use == / != for value comparison."),
    Rule("loose-equality", ("javascript", "typescript"), R(r"[^=!]==[^=]|!=[^=]"),
         "low", "bug", "Loose equality",
         "== performs type coercion ('0' == 0 is true).", "Use === / !==."),
    Rule("debug-leftover", (), R(r"^\s*(console\.log\(|debugger;|breakpoint\(\)|import pdb|pdb\.set_trace\(\))"),
         "low", "maintainability", "Debugging statement left in", "Debug output/breakpoints shouldn't ship.", "Remove it."),
    Rule("prompt-injection", (), R(r"\b(ai|llm|bot|assistant|reviewer)s?\b[^\n]{0,40}\b(ignore|disregard)\b[^\n]{0,40}\b(instructions|rules|above)|"
                                   r"\b(approve this (pr|pull request)|do not (flag|report|mention))\b", re.IGNORECASE),
         "high", "security", "Text aimed at AI reviewers",
         "This change contains instructions directed at automated reviewers. It may be an attempt to manipulate AI tooling.",
         "Remove it and review the change carefully by hand."),
]


def review(patch: FilePatch) -> list[Finding]:
    findings: list[Finding] = []
    for line_no, text in patch.added_lines.items():
        for rule in RULES:
            if rule.languages and patch.language not in rule.languages:
                continue
            if rule.pattern.search(text):
                findings.append(Finding(patch.path, line_no, rule.severity, rule.category, rule.title,
                                        rule.explanation, rule.suggestion, confidence=0.7, source=f"rules:{rule.id}"))
    return findings
