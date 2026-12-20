"""Unified-diff parsing.

Review comments must point at a line that exists in the *new* version of the file and
was changed by the PR, otherwise GitHub rejects them (and humans ignore them). So we
keep exact new-side line numbers for every added line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")

SKIP_SUFFIXES = (".lock", ".min.js", ".min.css", ".map", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".pdf",
                 ".ico", ".woff", ".woff2", ".ttf")
SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Cargo.lock", "go.sum", "uv.lock"}


@dataclass
class Line:
    kind: str  # "+", "-" or " "
    text: str
    new_no: int | None  # line number in the new file (None for deletions)
    old_no: int | None


@dataclass
class Hunk:
    header: str
    lines: list[Line] = field(default_factory=list)


@dataclass
class FilePatch:
    path: str
    old_path: str | None = None
    hunks: list[Hunk] = field(default_factory=list)
    is_binary: bool = False
    is_deleted: bool = False

    @property
    def added_lines(self) -> dict[int, str]:
        return {ln.new_no: ln.text for h in self.hunks for ln in h.lines if ln.kind == "+" and ln.new_no}

    @property
    def commentable_lines(self) -> set[int]:
        """Lines GitHub accepts review comments on: anything visible on the new side of the diff."""
        return {ln.new_no for h in self.hunks for ln in h.lines if ln.new_no is not None}

    @property
    def language(self) -> str:
        ext = self.path.rsplit(".", 1)[-1].lower() if "." in self.path else ""
        return {"py": "python", "js": "javascript", "jsx": "javascript", "ts": "typescript", "tsx": "typescript",
                "go": "go", "java": "java", "rb": "ruby", "rs": "rust", "php": "php", "cs": "csharp",
                "c": "c", "cpp": "cpp", "h": "c", "sql": "sql", "sh": "shell", "yml": "yaml",
                "yaml": "yaml"}.get(ext, ext or "text")

    @property
    def should_review(self) -> bool:
        name = self.path.rsplit("/", 1)[-1]
        return not (self.is_binary or self.is_deleted or name in SKIP_NAMES
                    or self.path.endswith(SKIP_SUFFIXES) or not self.added_lines)

    def render(self) -> str:
        """The patch with new-side line numbers, the format the model is asked to cite."""
        out = [f"File: {self.path}"]
        for h in self.hunks:
            out.append(h.header)
            for ln in h.lines:
                num = f"{ln.new_no:>5}" if ln.new_no is not None else "     "
                out.append(f"{num} {ln.kind}{ln.text}")
        return "\n".join(out)


def parse(diff_text: str) -> list[FilePatch]:
    """Parse git-style or plain ``diff -u`` output. Hunk line counts decide where a hunk
    ends, so content lines that happen to start with ``---`` or ``+++`` are handled correctly."""
    files: list[FilePatch] = []
    current: FilePatch | None = None
    hunk: Hunk | None = None
    old_no = new_no = old_left = new_left = 0

    for raw in diff_text.splitlines():
        in_hunk = hunk is not None and (old_left > 0 or new_left > 0)

        if in_hunk:
            assert hunk is not None
            if raw.startswith("\\"):  # "\ No newline at end of file"
                continue
            kind, text = (raw[:1] or " "), raw[1:]
            if kind == "+":
                hunk.lines.append(Line("+", text, new_no, None))
                new_no += 1
                new_left -= 1
            elif kind == "-":
                hunk.lines.append(Line("-", text, None, old_no))
                old_no += 1
                old_left -= 1
            else:
                hunk.lines.append(Line(" ", text, new_no, old_no))
                new_no += 1
                old_no += 1
                new_left -= 1
                old_left -= 1
            continue

        if raw.startswith("diff --git "):
            match = re.match(r"diff --git a/(.+?) b/(.+)$", raw)
            current = FilePatch(path=match.group(2) if match else raw.split()[-1])
            files.append(current)
            hunk = None
        elif raw.startswith("--- "):
            if current is None or current.hunks:  # plain diff -u: a new file starts
                current = FilePatch(path="")
                files.append(current)
                hunk = None
            path = raw[4:].strip()
            current.old_path = None if path.split("\t")[0] == "/dev/null" else _strip_prefix(path)
        elif raw.startswith("+++ ") and current is not None:
            path = raw[4:].strip()
            if path.split("\t")[0] == "/dev/null":
                current.is_deleted = True
                current.path = current.path or (current.old_path or "")
            else:
                current.path = _strip_prefix(path)
        elif raw.startswith(("Binary files", "GIT binary patch")) and current is not None:
            current.is_binary = True
        elif (m := _HUNK.match(raw)) and current is not None:
            old_no, new_no = int(m.group(1)), int(m.group(3))
            old_left = int(m.group(2)) if m.group(2) is not None else 1
            new_left = int(m.group(4)) if m.group(4) is not None else 1
            hunk = Hunk(header=raw)
            current.hunks.append(hunk)
    return files


def _strip_prefix(path: str) -> str:
    path = path.split("\t", 1)[0]
    return path[2:] if path.startswith(("a/", "b/")) else path
