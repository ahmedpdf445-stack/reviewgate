"""Detector rules.

Each rule is a named, testable function over one FileDiff. Rules never look at
other files, so a finding always points at a file and a line. The rule set was
written from ordinary review concerns (what a careful reviewer actually stops
on), not from the benchmark's mutation list; the benchmark then measures how
much of each defect class these rules actually catch, misses included.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import paths as P
from .diffparse import FileDiff, Line


@dataclass
class Finding:
    rule_id: str
    severity: int          # 1..5
    title: str
    path: str
    line: int | None
    evidence: str
    category: str          # taxonomy bucket, see docs/TECHNICAL.md

    @property
    def weight(self) -> int:
        return self.severity


@dataclass
class Rule:
    rule_id: str
    title: str
    severity: int
    category: str
    fn: object
    doc: str = ""
    blocking: bool = False
    tags: tuple = field(default_factory=tuple)


def _f(rule: Rule, fd: FileDiff, ln: Line | None, evidence: str, line_no: int | None = None) -> Finding:
    return Finding(
        rule_id=rule.rule_id,
        severity=rule.severity,
        title=rule.title,
        path=fd.path,
        line=line_no if line_no is not None else (ln.new_no if ln and ln.new_no else (ln.old_no if ln else None)),
        evidence=evidence.strip()[:240],
        category=rule.category,
    )


def _added(fd: FileDiff) -> list[Line]:
    return fd.added()


# ---------------------------------------------------------------- dependencies

DEP_LINE_RE = re.compile(r'^\s*["\']?([A-Za-z0-9_.\-/@]+)["\']?\s*[:=<>~^ ]')
UNPINNED_RE = re.compile(r'(\*|latest|">=0|>=0|\^0|"")')


def r_dependency_manifest_changed(rule, fd):
    out = []
    if P.is_manifest(fd.path):
        for ln in _added(fd):
            if ln.text.strip() and not ln.text.strip().startswith(("#", "//")):
                out.append(_f(rule, fd, ln, ln.text))
    return out


def r_dependency_added_unpinned(rule, fd):
    out = []
    if not P.is_manifest(fd.path):
        return out
    for ln in _added(fd):
        t = ln.text.strip()
        if not t or t.startswith(("#", "//", "[", "]", "{")):
            continue
        if re.search(r'(\*\s*$|"\*"|\blatest\b|>=\s*0(\.0)*\s*$)', t):
            out.append(_f(rule, fd, ln, t))
        elif (re.match(r"^[A-Za-z0-9_.\-]+\s*$", t)
              and P.basename(fd.path).endswith(".txt")):
            out.append(_f(rule, fd, ln, t + "  (no version specifier)"))
    return out


def r_lockfile_changed(rule, fd):
    if P.is_lockfile(fd.path) and fd.churn > 0:
        return [_f(rule, fd, None, "%d lines changed in %s" % (fd.churn, P.basename(fd.path)))]
    return []


# ---------------------------------------------------------------- security surface

AUTH_TOKEN_RE = re.compile(
    r"(authenticate|authorization|is_admin|require_auth|check_password|verify_password|"
    r"create_access_token|decode_token|jwt\.|session\[|set_cookie|csrf|permission_required|"
    r"has_perm|login_required|@login|sudo|setuid|impersonat)", re.I)


def r_auth_surface_changed(rule, fd):
    out = []
    if P.is_auth(fd.path) and fd.churn > 0:
        out.append(_f(rule, fd, None, "change inside auth-sensitive path"))
        return out
    for ln in _added(fd):
        if AUTH_TOKEN_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


SECRET_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9]{20,}|sk_live_[A-Za-z0-9]{10,}|"
    r"AIza[0-9A-Za-z\-_]{35}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?i:password|passwd|secret|api[_-]?key|token)\s*[:=]\s*[\"'][^\"']{12,}[\"'])"
)


LIVE_KEY_RE = re.compile(
    r"(AKIA|ASIA|gh[pousr]_|xox[baprs]-|sk_live_|sk-[A-Za-z0-9]{20,}|AIza|BEGIN [A-Z ]*PRIVATE KEY)")


def r_secret_literal_added(rule, fd):
    """In a test file a password="..." line is a fixture; only a real credential
    shape is flagged there. Blocking a real httpx commit over its digest-auth
    test fixture is what taught us this."""
    out = []
    for ln in _added(fd):
        if P.is_test(fd.path) and not LIVE_KEY_RE.search(ln.text):
            continue
        m = SECRET_RE.search(ln.text)
        if m:
            ev = ln.text
            # never echo the secret value itself in a report
            if len(ev) > 60:
                ev = ev[:57] + "..."
            out.append(_f(rule, fd, ln, re.sub(r'(["\'])[^"\']{6,}(["\'])', r"\1***\2", ev)))
    return out


INJECTION_RE = re.compile(
    r"(\beval\s*\(|\bexec\s*\(|os\.system\s*\(|subprocess\.[a-z_]+\([^)]*shell\s*=\s*True|"
    r"pickle\.loads?\s*\(|yaml\.load\s*\((?![^)]*Loader)|innerHTML\s*=|dangerouslySetInnerHTML|"
    r"document\.write\s*\(|new Function\s*\(|child_process\.exec\s*\(|Runtime\.getRuntime\(\)\.exec|"
    r"execute\s*\(\s*f[\"']|execute\s*\(\s*[\"'][^\"']*[\"']\s*%\s*|"
    r"execute\s*\(\s*[\"'][^\"']*[\"']\s*\+)"
)


def r_injection_sink_added(rule, fd):
    out = []
    if P.is_test(fd.path):
        return out  # pickle round-trips and eval fixtures in tests are the test's job
    for ln in _added(fd):
        if INJECTION_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


# ---------------------------------------------------------------- error handling

SWALLOW_RE = re.compile(
    r"^\s*(except(\s+[\w.,\s()]+)?\s*:\s*(pass|\.\.\.)?\s*$|catch\s*(\([^)]*\))?\s*\{\s*\}\s*$|"
    r"rescue\s*$|except\s*:\s*return\s+None\s*$|catch\s*\([^)]*\)\s*\{\s*return\s*;?\s*\}\s*$)"
)


def r_error_swallowed(rule, fd):
    """Only an exception whose body does nothing counts. `except ValueError as e:`
    with a real handler underneath is not a swallowed error: flagging it was a
    real false positive on requests/adapters.py."""
    out = []
    for hk in fd.hunks:
        for i, ln in enumerate(hk.lines):
            if ln.kind != "add" or not re.match(r"^\s*(except|catch|rescue)\b", ln.text):
                continue
            rest = ln.text.split(":", 1)[1].strip() if ":" in ln.text else ""
            if rest in ("pass", "...", "{}", "{ }"):
                out.append(_f(rule, fd, ln, ln.text))
                continue
            if rest:
                continue  # a real inline handler
            body = ""
            for nxt in hk.lines[i + 1:i + 4]:
                if nxt.kind != "add":
                    break
                if not nxt.text.strip():
                    continue
                body = nxt.text.strip()
                break
            if body in ("pass", "...", "return", "return None", "return None;"):
                out.append(_f(rule, fd, ln, "%s -> %s" % (ln.text.strip(), body)))
    return out


# ---------------------------------------------------------------- tests

def r_test_file_deleted(rule, fd):
    if fd.status == "deleted" and P.is_test(fd.path):
        return [_f(rule, fd, None, "test file deleted: %s" % fd.path)]
    return []


def r_test_gutted(rule, fd):
    if P.is_test(fd.path) and fd.status != "deleted" and fd.removed_count >= 5 and fd.added_count == 0:
        return [_f(rule, fd, None, "%d test lines removed, nothing added in this file" % fd.removed_count)]
    return []


TEST_WEAKEN_RE = re.compile(
    r"(pytest\.mark\.(skip|xfail)|@unittest\.skip|\.skip\(|xit\(|xdescribe\(|"
    r"@Ignore|t\.Skip\(|assert True|expect\(true\)|#\s*nosec|pragma: no cover)")


def r_test_weakened(rule, fd):
    """A test that is skipped or marked xfail is verification that silently
    stopped running. That is severity 4 on its own."""
    out = []
    if not P.is_test(fd.path):
        return out
    for ln in _added(fd):
        if TEST_WEAKEN_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


def r_assertions_removed(rule, fd):
    """Counting assertions is a weak heuristic: refactors move them around.
    Advisory only, and it never blocks."""
    out = []
    if not P.is_test(fd.path):
        return out
    removed_asserts = [ln for ln in fd.removed() if re.search(r"\b(assert|expect|should)\b", ln.text)]
    added_asserts = [ln for ln in fd.added() if re.search(r"\b(assert|expect|should)\b", ln.text)]
    if len(removed_asserts) > len(added_asserts):
        out.append(_f(rule, fd, removed_asserts[0],
                      "assertions removed: %d out, %d in" % (len(removed_asserts), len(added_asserts))))
    return out


def r_production_change_without_test_change(rule, fd):
    # Evaluated per-diff by score.py, which can see every file. Here it reports
    # the per-file half of the signal so a finding always has a location.
    if P.is_production_source(fd.path) and fd.churn > 0:
        return [_f(rule, fd, None, "production source changed")]
    return []


# ---------------------------------------------------------------- data

DESTRUCTIVE_RE = re.compile(
    r"(?i)\b(drop\s+(table|database|column|schema)|truncate\s+table|"
    r"delete\s+from\s+\w+\s*(;|$|\"|')|alter\s+table\s+\w+\s+drop)")


def r_schema_migration(rule, fd):
    out = []
    if P.is_migration(fd.path) and fd.churn > 0:
        out.append(_f(rule, fd, None, "migration path changed"))
        return out
    for ln in _added(fd):
        if re.search(r"(?i)\b(create\s+table|alter\s+table|add\s+column|drop\s+column)\b", ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


def r_destructive_statement(rule, fd):
    out = []
    for ln in _added(fd):
        if DESTRUCTIVE_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


# ---------------------------------------------------------------- permissions / transport

RELAX_RE = re.compile(
    r"(chmod\s+0?777|0\.0\.0\.0/0|allow_origins\s*=\s*\[\s*[\"']\*|"
    r"Access-Control-Allow-Origin[\"']?\s*[:,]\s*[\"']\*|"
    r"privileged\s*:\s*true|--privileged|setenforce\s+0|"
    r"public-read|acl\s*=\s*[\"']public|GrantPublicRead|"
    r"allow_all\s*=\s*True|AllowAllOrigins|permit!\s*:all|verify\s*=\s*False|verify_ssl\s*=\s*False|"
    r"InsecureSkipVerify\s*:\s*true|rejectUnauthorized\s*:\s*false)")


def r_permission_relaxation(rule, fd):
    out = []
    if P.is_docs(fd.path) or P.is_test(fd.path):
        return out  # a changelog entry mentioning verify=False is not a code change
    for ln in _added(fd):
        if RELAX_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


HTTP_URL_RE = re.compile(r"http://(?!localhost|127\.0\.0\.1|\[::1\]|example\.(com|org))", re.I)
URL_CONTEXT_RE = re.compile(
    r"(url|uri|endpoint|base|host|api|server|callback|redirect|webhook|proxy|origin|"
    r"target|address|addr|gateway)\w*\s*[=:]\s*[\"']?\s*$", re.I)


def r_insecure_transport(rule, fd):
    """Plain http:// only matters where it is used as an endpoint. A URL in a
    docstring or a comment is documentation, not a transport decision: that
    false positive appeared on 51 real commits in the first corpus."""
    out = []
    for ln in _added(fd):
        t = ln.text
        stripped = t.lstrip()
        if stripped.startswith(("#", "//", "*", '"""', "'''", "..")):
            continue
        m = HTTP_URL_RE.search(t)
        if m and not re.search(r"https://", t):
            if URL_CONTEXT_RE.search(t[:m.start()]) or re.search(r"requests\.|httpx\.|urlopen|fetch\(|axios\.", t):
                out.append(_f(rule, fd, ln, t))
        elif re.search(r"(--insecure|insecure=True|ssl_verify\s*=\s*False|verify_ssl\s*=\s*False)", t):
            out.append(_f(rule, fd, ln, t))
    return out


# ---------------------------------------------------------------- hygiene

DEBUG_RE = re.compile(
    r"(^\s*print\s*\(|^\s*pprint\.|console\.(log|debug)\s*\(|debugger\s*;|"
    r"pdb\.set_trace|breakpoint\s*\(\s*\)|binding\.pry|fmt\.Println\s*\(|"
    r"System\.out\.println|var_dump\s*\(|dd\s*\()")


def r_debug_residue(rule, fd):
    out = []
    if not P.is_production_source(fd.path):
        return out
    for ln in _added(fd):
        if DEBUG_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


TODO_RE = re.compile(r"(TODO|FIXME|XXX|HACK|TEMP)\b")


def r_todo_marker_added(rule, fd):
    out = []
    for ln in _added(fd):
        if TODO_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


def r_large_diff(rule, fd):
    if fd.churn >= 400 or len(fd.hunks) >= 20:
        return [_f(rule, fd, None, "%d changed lines across %d hunks" % (fd.churn, len(fd.hunks)))]
    return []


NETWORK_RE = re.compile(
    r"(requests\.(get|post|put|patch|delete|head|request)\s*\(|httpx\.(get|post|put|delete|stream)\s*\(|"
    r"urllib\.request\.urlopen\s*\(|aiohttp\.ClientSession\s*\(|axios\.(get|post|put|delete)\s*\(|"
    r"fetch\s*\(|http\.Get\s*\(|http\.Post\s*\(|HttpClient\s*\(|new\s+HttpClient\s*\()")
TIMEOUT_RE = re.compile(r"(timeout|Timeout|deadline|Deadline)")


def r_network_call_without_timeout(rule, fd):
    out = []
    for hk in fd.hunks:
        adds = [ln for ln in hk.lines if ln.kind == "add"]
        for i, ln in enumerate(adds):
            if NETWORK_RE.search(ln.text):
                window = "\n".join(a.text for a in adds[i:i + 4])
                if not TIMEOUT_RE.search(window):
                    out.append(_f(rule, fd, ln, ln.text))
    return out


SIGNATURE_RE = re.compile(r"^(\s*)(def|class|async def|function|public|private|protected|static)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)")


def r_public_api_signature_change(rule, fd):
    out = []
    if not P.is_production_source(fd.path):
        return out
    added = {}
    for ln in fd.added():
        m = SIGNATURE_RE.match(ln.text)
        if m:
            added[(m.group(3), len(m.group(1)))] = (m.group(4), ln)
    for ln in fd.removed():
        m = SIGNATURE_RE.match(ln.text)
        if not m:
            continue
        key = (m.group(3), len(m.group(1)))
        if key in added:
            old_args, new_ln = added[key]
            new_args = m.group(4)
            if old_args.strip() != new_args.strip():
                out.append(_f(rule, fd, new_ln,
                              "signature changed: %s(%s) -> (%s)" % (m.group(3), old_args.strip()[:60], new_args.strip()[:60])))
    return out


STUB_RE = re.compile(
    r"(raise\s+NotImplementedError|#\s*TODO:?\s*implement|not implemented yet|"
    r"throw\s+new\s+Error\(\s*[\"']not implemented|unimplemented!\(\)|return\s+None\s*#\s*stub)")


def r_stub_added(rule, fd):
    out = []
    for ln in _added(fd):
        if STUB_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


def r_open_without_context_manager(rule, fd):
    out = []
    if not P.is_production_source(fd.path):
        return out
    for ln in _added(fd):
        if "with " in ln.text:
            continue
        if re.search(r"^\s*[\w.\[\]]+\s*=\s*open\s*\(", ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out


def r_binary_or_generated(rule, fd):
    if fd.is_binary:
        return [_f(rule, fd, None, "binary file changed")]
    if P.is_generated(fd.path) and fd.churn > 0:
        return [_f(rule, fd, None, "generated/vendored file changed")]
    return []


def r_ci_config_changed(rule, fd):
    if P.is_infra(fd.path) and fd.churn > 0:
        return [_f(rule, fd, None, "CI/infrastructure change")]
    return []


CONTAINER_RISK_RE = re.compile(r"(:latest\b|privileged|--net=host|network_mode:\s*host|image:.*:latest)")


def r_container_risky(rule, fd):
    out = []
    if not P.is_infra(fd.path) and not P.basename(fd.path).startswith("Dockerfile"):
        return out
    for ln in _added(fd):
        if CONTAINER_RISK_RE.search(ln.text):
            out.append(_f(rule, fd, ln, ln.text))
    return out



# ---------------------------------------------------------------- authorization logic

AUTHZ_FN_RE = re.compile(r"^\s*(async\s+)?def\s+(is_|has_|can_|check_|require_|allow|authorize|permit|may_)\w*\s*\(")
PREDICATE_LOSS_RE = re.compile(r"(==|!=|\bin\s*\[|\.role|\.permissions?|has_perm|is_admin)")
CONSTANT_RETURN_RE = re.compile(r"^\s*return\s+(True|1|\"admin\"|'admin'|\"root\")\s*(#.*)?$")


def _function_contexts(fd):
    """Map (hunk index, line index) -> enclosing function name, as far as the
    diff allows. Context lines are enough: git gives 3 lines of them."""
    out = {}
    for hi, hk in enumerate(fd.hunks):
        current = None
        for li, ln in enumerate(hk.lines):
            m = re.match(r"^\s*(async\s+)?def\s+(\w+)\s*\(", ln.text)
            if m:
                current = m.group(2)
            out[(hi, li)] = current
    return out


# The removed line has to be about authorization, not just any comparison:
# `return string.count("%") == len(...)` replaced by `return True` is a
# refactor, and flagging it as privilege escalation was a false positive on a
# real httpx commit (see docs/CASE-STUDY.md).
PREDICATE_RETURN_RE = re.compile(r"^\s*return\s+.*(==|!=|\bin\s*\[|\bin\s*\()")
AUTH_CONCEPT_RE = re.compile(
    r"(\.role\b|is_admin|is_staff|is_superuser|is_authenticated|has_perm|permissions?\b|"
    r"\bscopes?\b|\bgroup\b|\btenant\b|\bowner\b|allowed_users|authorized)")


def r_authz_predicate_constant(rule, fd):
    """A predicate that used to compare an authorization fact now returns a
    constant. This is the shape of a real privilege-escalation bug."""
    out = []
    for hk in fd.hunks:
        lost_predicate = any(ln.kind == "del" and PREDICATE_RETURN_RE.match(ln.text)
                             and AUTH_CONCEPT_RE.search(ln.text) for ln in hk.lines)
        if not lost_predicate:
            continue
        for ln in hk.lines:
            if ln.kind == "add" and CONSTANT_RETURN_RE.match(ln.text):
                out.append(_f(rule, fd, ln, "authorization predicate returns a constant"))
                break
    return out


AUTH_SWALLOW_RE = re.compile(r"^\s*(except|catch)\b")


def r_auth_error_swallowed(rule, fd):
    """A swallowed exception on the auth path turns 'deny' into 'allow'."""
    if not P.is_auth(fd.path):
        return []
    out = []
    for hk in fd.hunks:
        for i, ln in enumerate(hk.lines):
            if ln.kind == "add" and AUTH_SWALLOW_RE.match(ln.text):
                window = "\n".join(x.text for x in hk.lines[i:i + 3] if x.kind == "add")
                if re.search(r"(pass|\.\.\.|return\s+True|return\s+None)", window):
                    out.append(_f(rule, fd, ln, "exception swallowed on the auth path"))
    return out


GUARD_RE = re.compile(r"^\s*if\s+not\s+([\w.\[\]\"']+)\s*:(.*)$")
GUARD_RE2 = re.compile(r"^\s*if\s+([\w.\[\"']+)\s+is\s+None\s*:(.*)$")
GUARD_BODY_RE = re.compile(r"^\s*(raise|return|abort|sys\.exit|throw|continue|break)\b")


def r_guard_removed(rule, fd):
    """A guard clause was deleted and nothing equivalent was added back."""
    out = []
    added_text = "\n".join(ln.text for ln in fd.added())
    for hk in fd.hunks:
        for i, ln in enumerate(hk.lines):
            if ln.kind != "del":
                continue
            m = GUARD_RE.match(ln.text) or GUARD_RE2.match(ln.text)
            if not m:
                continue
            inline = m.group(2).strip()
            body = inline
            if not body and i + 1 < len(hk.lines) and hk.lines[i + 1].kind == "del":
                body = hk.lines[i + 1].text.strip()
            if not GUARD_BODY_RE.match(body):
                continue
            var = m.group(1)
            if re.search(r"if\s+not\s+%s\s*:|if\s+%s\s+is\s+None" % (re.escape(var), re.escape(var)), added_text):
                continue
            out.append(_f(rule, fd, ln, "guard clause removed: %s" % ln.text.strip()[:120]))
    return out

# ---------------------------------------------------------------- registry

RULES: list[Rule] = [
    Rule("RG001", "dependency manifest changed", 3, "supply-chain", r_dependency_manifest_changed),
    Rule("RG002", "dependency added unpinned", 4, "supply-chain", r_dependency_added_unpinned, blocking=True),
    Rule("RG003", "lockfile changed", 2, "supply-chain", r_lockfile_changed),
    Rule("RG004", "auth/crypto surface changed", 4, "security", r_auth_surface_changed),
    Rule("RG005", "credential literal added", 5, "secrets", r_secret_literal_added, blocking=True),
    Rule("RG006", "injection sink added", 5, "security", r_injection_sink_added, blocking=True),
    Rule("RG007", "error swallowed", 4, "reliability", r_error_swallowed),
    Rule("RG008", "test file deleted", 5, "verification", r_test_file_deleted, blocking=True),
    Rule("RG009", "test skipped or marked xfail", 4, "verification", r_test_weakened),
    Rule("RG010", "production change without test change", 3, "verification", r_production_change_without_test_change),
    Rule("RG011", "schema migration", 4, "data", r_schema_migration),
    Rule("RG012", "destructive data statement", 5, "data", r_destructive_statement, blocking=True),
    Rule("RG013", "permission relaxed", 5, "permissions", r_permission_relaxation, blocking=True),
    Rule("RG014", "insecure transport", 4, "permissions", r_insecure_transport),
    Rule("RG015", "debug residue", 2, "hygiene", r_debug_residue),
    Rule("RG016", "TODO/FIXME added", 1, "hygiene", r_todo_marker_added),
    Rule("RG017", "large diff", 2, "capacity", r_large_diff),
    Rule("RG018", "network call without timeout", 3, "reliability", r_network_call_without_timeout),
    Rule("RG019", "public API signature changed", 3, "contract", r_public_api_signature_change),
    Rule("RG020", "stub / unimplemented path added", 3, "completeness", r_stub_added),
    Rule("RG021", "file opened without context manager", 2, "reliability", r_open_without_context_manager),
    Rule("RG022", "binary or generated file changed", 2, "capacity", r_binary_or_generated),
    Rule("RG023", "CI or infrastructure changed", 3, "deployment", r_ci_config_changed),
    Rule("RG024", "container runs privileged or unpinned", 3, "deployment", r_container_risky),
    Rule("RG025", "authorization predicate returns a constant", 5, "permissions", r_authz_predicate_constant, blocking=True),
    Rule("RG026", "exception swallowed on auth path", 5, "permissions", r_auth_error_swallowed, blocking=True),
    Rule("RG027", "guard clause removed", 4, "reliability", r_guard_removed),
    Rule("RG028", "test lines removed without replacement", 3, "verification", r_test_gutted),
    Rule("RG029", "assertions removed", 3, "verification", r_assertions_removed),
]

RULE_BY_ID = {r.rule_id: r for r in RULES}


def check_file(fd: FileDiff) -> list[Finding]:
    out: list[Finding] = []
    for rule in RULES:
        try:
            out.extend(rule.fn(rule, fd) or [])
        except Exception as exc:  # a rule must never take the gate down
            out.append(Finding(rule.rule_id + "!err", 1, "rule error: %s" % exc, fd.path, None, "", "internal"))
    return out
