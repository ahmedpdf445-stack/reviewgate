"""Unified diff parsing.

Only the parts a triage system needs: files, hunks, per-line old/new numbers,
added and removed text. Works on `git diff`, `git format-patch` output and
plain `diff -u` output.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


@dataclass
class Line:
    kind: str  # "add" | "del" | "ctx"
    text: str
    old_no: int | None = None
    new_no: int | None = None


@dataclass
class Hunk:
    old_start: int
    old_len: int
    new_start: int
    new_len: int
    section: str = ""
    lines: list[Line] = field(default_factory=list)

    def added(self) -> list[Line]:
        return [ln for ln in self.lines if ln.kind == "add"]

    def removed(self) -> list[Line]:
        return [ln for ln in self.lines if ln.kind == "del"]


@dataclass
class FileDiff:
    old_path: str | None = None
    new_path: str | None = None
    status: str = "modified"  # modified | added | deleted | renamed
    hunks: list[Hunk] = field(default_factory=list)
    is_binary: bool = False

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""

    def added(self) -> list[Line]:
        return [ln for h in self.hunks for ln in h.added()]

    def removed(self) -> list[Line]:
        return [ln for h in self.hunks for ln in h.removed()]

    @property
    def added_count(self) -> int:
        return len(self.added())

    @property
    def removed_count(self) -> int:
        return len(self.removed())

    @property
    def churn(self) -> int:
        return self.added_count + self.removed_count

    def added_text(self) -> str:
        return "\n".join(ln.text for ln in self.added())

    def removed_text(self) -> str:
        return "\n".join(ln.text for ln in self.removed())

    def all_text(self) -> str:
        return "\n".join(ln.text for h in self.hunks for ln in h.lines)


@dataclass
class DiffSet:
    files: list[FileDiff] = field(default_factory=list)
    source: str = ""

    @property
    def churn(self) -> int:
        return sum(f.churn for f in self.files)

    @property
    def paths(self) -> list[str]:
        return [f.path for f in self.files]

    def sha256(self) -> str:
        """Content hash of the parsed diff. An approval is bound to this."""
        h = hashlib.sha256()
        for f in self.files:
            h.update(("F:" + f.path + ":" + f.status + "\n").encode())
            for hk in f.hunks:
                h.update(("H:%d,%d,%d,%d\n" % (hk.old_start, hk.old_len, hk.new_start, hk.new_len)).encode())
                for ln in hk.lines:
                    h.update((ln.kind + ":" + ln.text + "\n").encode())
        return h.hexdigest()


def _strip_prefix(p: str) -> str:
    p = p.strip()
    if p.startswith("a/") or p.startswith("b/"):
        return p[2:]
    if p == "/dev/null":
        return ""
    return p


def parse(text: str) -> DiffSet:
    """Parse unified diff text into a DiffSet."""
    ds = DiffSet()
    cur: FileDiff | None = None
    hunk: Hunk | None = None
    old_no = new_no = 0
    old_left = new_left = 0

    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            cur = FileDiff()
            ds.files.append(cur)
            hunk = None
            m = re.match(r"diff --git a/(.*) b/(.*)$", raw)
            if m:
                cur.old_path, cur.new_path = m.group(1), m.group(2)
            continue

        if raw.startswith("--- "):
            if cur is None:
                cur = FileDiff()
                ds.files.append(cur)
            p = _strip_prefix(raw[4:].split("\t")[0])
            if p:
                cur.old_path = p
            else:
                cur.status = "added"
            continue

        if raw.startswith("+++ "):
            if cur is None:
                cur = FileDiff()
                ds.files.append(cur)
            p = _strip_prefix(raw[4:].split("\t")[0])
            if p:
                cur.new_path = p
            else:
                cur.status = "deleted"
            continue

        if raw.startswith("new file mode"):
            if cur is not None:
                cur.status = "added"
            continue
        if raw.startswith("deleted file mode"):
            if cur is not None:
                cur.status = "deleted"
            continue
        if raw.startswith("rename from "):
            if cur is not None:
                cur.old_path = raw[len("rename from "):].strip()
                cur.status = "renamed"
            continue
        if raw.startswith("rename to "):
            if cur is not None:
                cur.new_path = raw[len("rename to "):].strip()
                cur.status = "renamed"
            continue
        if raw.startswith("Binary files") or raw.startswith("GIT binary patch"):
            if cur is not None:
                cur.is_binary = True
            continue

        m = HUNK_RE.match(raw)
        if m:
            if cur is None:
                cur = FileDiff()
                ds.files.append(cur)
            old_start = int(m.group(1))
            old_len = int(m.group(2)) if m.group(2) is not None else 1
            new_start = int(m.group(3))
            new_len = int(m.group(4)) if m.group(4) is not None else 1
            hunk = Hunk(old_start, old_len, new_start, new_len, (m.group(5) or "").strip())
            cur.hunks.append(hunk)
            old_no, new_no = old_start, new_start
            old_left, new_left = old_len, new_len
            continue

        if hunk is None:
            continue

        if raw.startswith("\\"):
            continue  # "\ No newline at end of file"

        if raw.startswith("+"):
            hunk.lines.append(Line("add", raw[1:], None, new_no))
            new_no += 1
            new_left -= 1
        elif raw.startswith("-"):
            hunk.lines.append(Line("del", raw[1:], old_no, None))
            old_no += 1
            old_left -= 1
        else:
            txt = raw[1:] if raw.startswith(" ") else raw
            hunk.lines.append(Line("ctx", txt, old_no, new_no))
            old_no += 1
            new_no += 1
            old_left -= 1
            new_left -= 1
            if old_left <= 0 and new_left <= 0:
                pass  # keep hunk open; a following hunk header closes it naturally

    return ds
