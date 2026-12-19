"""Path classification.

Every rule that cares about *where* a change lands uses these helpers, so the
classification lives in one auditable place instead of being re-guessed inside
each rule.
"""
from __future__ import annotations

import re

MANIFESTS = {
    "package.json", "requirements.txt", "requirements-dev.txt", "pyproject.toml",
    "setup.py", "setup.cfg", "Pipfile", "go.mod", "Cargo.toml", "Gemfile",
    "composer.json", "pom.xml", "build.gradle", "build.gradle.kts", "packages.config",
}
LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock",
    "go.sum", "Cargo.lock", "Gemfile.lock", "composer.lock", "requirements.lock",
}
TEST_DIRS = {"test", "tests", "spec", "specs", "__tests__", "testing", "e2e", "cypress"}
TEST_PREFIXES = ("test_", "tests_")
TEST_SUFFIXES = ("_test.py", "_test.go", "_spec.rb", ".test.js", ".test.ts", ".spec.js",
                 ".spec.ts", ".test.jsx", ".test.tsx")
MIGRATION_RE = re.compile(r"(^|/)(migrations?|alembic|db/migrate|schema)(/|$)", re.I)
# Narrow on purpose. "sessions", "keys" and "tokens" alone are ambiguous in real
# code: requests/sessions.py is an HTTP session, not an authentication session.
# Those words only count next to an auth word. Found by inspecting false
# positives on real commits, not by fitting to the benchmark labels.
AUTH_RE = re.compile(
    r"(^|/)(auth|authn|authz|authentication|authorization|login|logout|oauth2?|oidc|saml|jwt|"
    r"credentials?|passwords?|permissions?|rbac|acl|crypto|signing|secrets?|"
    r"auth[_-]?tokens?|session[_-]?auth)(/|\.|$)",
    re.I,
)
INFRA_RE = re.compile(
    r"(^|/)(Dockerfile|docker-compose[^/]*\.ya?ml|\.github/workflows/[^/]+\.ya?ml|"
    r"\.gitlab-ci\.ya?ml|Jenkinsfile|k8s|kubernetes|helm|terraform|tf|ansible)(/|\.|$)",
    re.I,
)
DOCS_RE = re.compile(r"(^|/)(docs?|documentation|README[^/]*|CHANGELOG[^/]*|CHANGES[^/]*|"
                     r"HISTORY[^/]*|NEWS[^/]*|RELEASE[^/]*|LICEN[CS]E[^/]*|AUTHORS[^/]*|"
                     r"\.github/ISSUE_TEMPLATE)(/|\.|$)", re.I)
GENERATED_RE = re.compile(r"(\.min\.(js|css)$|\.map$|_pb2\.py$|\.pb\.go$|/vendor/|/dist/|"
                          r"/build/|node_modules/|\.generated\.|\.g\.dart$)", re.I)
SOURCE_EXT = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rb", ".java", ".kt", ".php", ".cs",
    ".rs", ".c", ".h", ".cc", ".cpp", ".swift", ".scala", ".sql", ".sh", ".m", ".ex",
}


def basename(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def is_manifest(path: str) -> bool:
    b = basename(path)
    if b in MANIFESTS:
        return True
    # requirements/*.txt is the same thing under a different name
    parts = path.lower().split("/")
    return b.endswith(".txt") and any(p in ("requirements", "reqs") for p in parts[:-1])


def is_lockfile(path: str) -> bool:
    return basename(path) in LOCKFILES


def is_test(path: str) -> bool:
    p = path.lower()
    parts = p.split("/")
    if any(part in TEST_DIRS for part in parts[:-1]):
        return True
    b = basename(p)
    return b.startswith(TEST_PREFIXES) or b.endswith(TEST_SUFFIXES)


def is_migration(path: str) -> bool:
    return bool(MIGRATION_RE.search(path))


def is_auth(path: str) -> bool:
    return bool(AUTH_RE.search(path))


def is_infra(path: str) -> bool:
    return bool(INFRA_RE.search(path))


def is_docs(path: str) -> bool:
    return bool(DOCS_RE.search(path))


def is_generated(path: str) -> bool:
    return bool(GENERATED_RE.search(path))


def is_source(path: str) -> bool:
    b = basename(path)
    return ("." + b.rsplit(".", 1)[-1]) in SOURCE_EXT if "." in b else False


def is_production_source(path: str) -> bool:
    return is_source(path) and not is_test(path) and not is_generated(path) and not is_docs(path)
