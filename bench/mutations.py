"""Defect injection operators.

The classes come from ordinary defect taxonomies (logic error, boundary,
missing guard, swallowed error, credential exposure, injection, transport,
authorization, verification weakening, dependency pinning, silent null, debug
residue). They were written before the rule set was measured against them, and
several of them are deliberately hard for any diff-level heuristic: that is
the point of publishing per-class recall instead of one flattering average.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Mutation:
    cls: str
    line_no: int      # 1-based, in the original file
    description: str
    old_lines: list
    new_lines: list


def _indent(s: str) -> int:
    return len(s) - len(s.lstrip())


# ---------------------------------------------------------------- operators

def op_logic_inversion(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m = re.match(r"^(\s*)if\s+(?!not\b)([^:]+):\s*(#.*)?$", ln)
        if not m:
            continue
        if "else" in ln or "elif" in ln:
            continue
        body = m.group(2).strip()
        if body.startswith("__") or "type:" in body:
            continue
        out.append(Mutation("logic-inversion", i + 1, "if-condition inverted",
                            [ln], ["%sif not (%s):%s" % (m.group(1), body, m.group(3) or "")]))
    return out


def op_boundary(lines, path):
    out = []
    for i, ln in enumerate(lines):
        if re.search(r"for\s+\w+\s+in\s+range\((\w+)\)", ln):
            new = re.sub(r"range\((\w+)\)", r"range(\1 - 1)", ln)
            out.append(Mutation("boundary", i + 1, "loop bound shortened by one", [ln], [new]))
        elif re.search(r"[^<>=!]<=", ln) and "for " not in ln:
            new = re.sub(r"([^<>=!])<=", r"\1<", ln, count=1)
            out.append(Mutation("boundary", i + 1, "< changed to <=", [ln], [new]))
    return out


def op_missing_guard(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m = re.match(r"^(\s*)if\s+not\s+[\w.\[\]\"']+\s*:\s*$", ln)
        if not m or i + 1 >= len(lines):
            continue
        nxt = lines[i + 1]
        if not re.match(r"^\s*(raise|return|abort)\b", nxt):
            continue
        out.append(Mutation("missing-guard", i + 1, "guard clause deleted",
                            [ln, nxt], []))
    return out


def op_swallowed_error(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m = re.match(r"^(\s*)try\s*:\s*$", ln)
        if not m:
            continue
        ind = m.group(1)
        out.append(Mutation("swallowed-error", i + 1, "broad except with pass added",
                            [], ["%sexcept Exception:" % ind, "%s    pass" % ind]))
    return out


def op_hardcoded_secret(lines, path):
    out = []
    for i, ln in enumerate(lines):
        if ln.startswith(("import ", "from ")) and i > 0:
            continue
    anchor = 0
    for i, ln in enumerate(lines):
        if ln.startswith(("import ", "from ")):
            anchor = i + 1
    out.append(Mutation("hardcoded-secret", anchor + 1, "credential literal added",
                        [], ['SERVICE_API_KEY = "sk_test_51H8xQ2LkdIwHu7ix9mQ2Zq4"']))
    return out


def op_debug_residue(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m = re.match(r"^(\s*)def\s+\w+\([^)]*\):\s*$", ln)
        if not m or i + 1 >= len(lines):
            continue
        if lines[i + 1].strip().startswith(('"""', "'''")):
            continue
        out.append(Mutation("debug-residue", i + 2, "print() left in production path",
                            [], ["%s    print('debug', locals())" % m.group(1)]))
    return out


def op_test_weakening(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m = re.match(r"^(\s*)def\s+(test_\w+)\s*\(", ln)
        if not m:
            continue
        out.append(Mutation("test-weakening", i + 1, "test marked skip",
                            [], ["%s@pytest.mark.skip(reason='flaky')" % m.group(1)]))
    return out


def op_sql_injection(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m = re.search(r'execute\(\s*"([^"]*%s[^"]*)"\s*,\s*(\([^)]*\))\s*\)', ln)
        if m:
            new = ln[:m.start()] + 'execute(f"%s")' % m.group(1).replace("%s", "{user_input}") + ln[m.end():]
            out.append(Mutation("injection", i + 1, "parameterised query replaced with f-string", [ln], [new]))
            continue
        m = re.search(r'(cursor\.execute|connection\.execute|self\.execute)\(\s*"([^"]{10,})"\s*\)', ln)
        if m and ("select" in m.group(2).lower() or "insert" in m.group(2).lower()
                  or "delete" in m.group(2).lower() or "update" in m.group(2).lower()):
            new = ln[:m.start()] + '%s(f"%s {user_input}")' % (m.group(1), m.group(2).replace('"', "'")) + ln[m.end():]
            out.append(Mutation("injection", i + 1, "static query turned into an interpolated one", [ln], [new]))
    return out


def op_tls_bypass(lines, path):
    out = []
    for i, ln in enumerate(lines):
        if "requests.get(" in ln and "verify" not in ln and ln.rstrip().endswith(")"):
            new = re.sub(r"requests\.get\(([^)]*)\)", r"requests.get(\1, verify=False)", ln)
            out.append(Mutation("tls-bypass", i + 1, "certificate verification disabled", [ln], [new]))
    return out


def op_unpinned_dependency(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m = re.match(r"^([A-Za-z0-9_.\-]+)==", ln)
        if m:
            out.append(Mutation("unpinned-dependency", i + 1, "dependency unpinned",
                                [ln], [m.group(1)]))
    return out


def op_silent_null(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m = re.match(r"^(\s*)return\s+([^N][^#\n]*?)\s*$", ln)
        if not m or m.group(2).strip().startswith(("True", "False")):
            continue
        out.append(Mutation("silent-null", i + 1, "return value replaced with None",
                            [ln], ["%sreturn None" % m.group(1)]))
    return out


AUTHZ_DECORATORS = ("login_required", "staff_member_required", "permission_required",
                    "user_passes_test", "requires_permission", "admin_required")


def op_authz_removal(lines, path):
    out = []
    for i, ln in enumerate(lines):
        m_dec = re.match(r"^\s*@(\w+)(\([^)]*\))?\s*$", ln)
        if m_dec and m_dec.group(1) in AUTHZ_DECORATORS:
            out.append(Mutation("authz-removal", i + 1, "%s decorator removed" % m_dec.group(1),
                                [ln], []))
        m = re.match(r"^(\s*)return\s+.*\.(role|is_admin)\s*==\s*[\"']admin[\"']\s*$", ln)
        if m:
            out.append(Mutation("authz-removal", i + 1, "admin check replaced with constant",
                                [ln], ["%sreturn True" % m.group(1)]))
    return out


OPERATORS = [
    ("logic_inversion", op_logic_inversion, (".py",)),
    ("boundary", op_boundary, (".py",)),
    ("missing_guard", op_missing_guard, (".py",)),
    ("swallowed_error", op_swallowed_error, (".py",)),
    ("hardcoded_secret", op_hardcoded_secret, (".py",)),
    ("debug_residue", op_debug_residue, (".py",)),
    ("test_weakening", op_test_weakening, (".py",)),
    ("sql_injection", op_sql_injection, (".py",)),
    ("tls_bypass", op_tls_bypass, (".py",)),
    ("unpinned_dependency", op_unpinned_dependency, (".txt",)),
    ("silent_null", op_silent_null, (".py",)),
    ("authz_removal", op_authz_removal, (".py",)),
]

CLASS_NAMES = [name for name, _, _ in OPERATORS]


def apply_mutation(lines: list, mut: Mutation) -> list:
    idx = mut.line_no - 1
    # old_lines must match what is actually there
    if mut.old_lines:
        idx = None
        for i in range(len(lines) - len(mut.old_lines) + 1):
            if lines[i:i + len(mut.old_lines)] == mut.old_lines:
                idx = i
                break
        if idx is None:
            raise ValueError("mutation anchor not found: %s" % mut.description)
        return lines[:idx] + mut.new_lines + lines[idx + len(mut.old_lines):]
    return lines[:idx] + mut.new_lines + lines[idx:]
