"""Test 1: hardcoded secrets.

Text patterns, so it covers every source language and config file (YAML, JSON, properties, CI).
.env-style files are left to the committed environment files test. Values are always masked to
their first 3 characters.
"""

from __future__ import annotations

import re
from typing import Any

from app.analyzer.security.base import (
    SecurityProject, SourceFile, TestInfo, entropy, is_placeholder, is_test_path, lower, make_finding,
)

PRIVATE_KEY = re.compile(r"-----BEGIN ((RSA|EC|DSA|OPENSSH|PGP|ENCRYPTED) )?PRIVATE KEY( BLOCK)?-----")
PRIVATE_KEY_END = re.compile(r"-----END ((RSA|EC|DSA|OPENSSH|PGP|ENCRYPTED) )?PRIVATE KEY( BLOCK)?-----")

TOKEN_FORMATS = [
    ("an AWS access key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("a GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b")),
    ("a Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("a Stripe live key", re.compile(r"\b[rs]k_live_[A-Za-z0-9]{20,}\b")),
    ("a Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("an AI provider API key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{32,}\b")),
    ("a JSON Web Token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
]
CONNECTION_STRING = re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@'\"]+:([^@\s/'\"]{3,})@[^\s'\"]+", re.IGNORECASE)

SENSITIVE = r"(?:passw(?:or)?d|pwd|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|client[_-]?secret|auth[_-]?key|credential)"
# NAME = "value", "name": "value", name: 'value', name => "value", String password = "value";
ASSIGNMENT = re.compile(
    r"(?P<name>[A-Za-z_$][\w$.\-]*" + SENSITIVE + r"[\w$\-]*|" + SENSITIVE + r")"
    r"[\"']?\s*(?::\s*[\w\[\]., |]+?)?\s*(?:=|:|=>|:=)\s*(?:[bru]{0,2})(?P<q>[\"'`])(?P<value>[^\"'`\n]{4,200})(?P=q)",
    re.IGNORECASE,
)
NOT_A_SECRET_NAME = re.compile(
    r"(?i)(_?(url|uri|endpoint|path|file|dir|name|field|label|prompt|message|msg|placeholder|type|header|length|len|count"
    r"|hash|hashed|pattern|regex|format|env|var|key_id|id|policy|min|max|limit|expires?|ttl|scope|kind|mode)$|^token_?type|forgot|reset_url)"
)
ENV_LIKE = {".env"}


def _is_env_file(f: SourceFile) -> bool:
    return f.name == ".env" or f.name.startswith(".env.") or f.name == ".envrc"


def _value_looks_real(value: str) -> bool:
    v = value.strip()
    if " " in v or v.startswith(("http://", "https://", "/", "./", "$", "%", "{", "#")):
        return False
    return len(v) >= 4


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.all_text_files():
        if _is_env_file(f) or f.name.endswith((".lock", "-lock.json", ".lock.json")) or f.name in ("package-lock.json", "yarn.lock"):
            continue
        in_tests = is_test_path(f.path)
        lines = f.lines
        skip_until = 0
        for n, line in enumerate(lines, start=1):
            if n <= skip_until or len(line) > 1000:  # minified bundles are not hand-written secrets
                continue
            finding = _private_key(f, n, lines) or _token(f, n, line) or _connection(f, n, line) or _assignment(f, n, line)
            if finding is None:
                continue
            if in_tests:
                finding["confidence"] = lower(finding["confidence"])
                finding["explanation"] += " The file looks like a test or fixture, so confidence is lower."
            skip_until = finding["end_line"]
            out.append(finding)
    return out


def _private_key(f: SourceFile, n: int, lines: list[str]) -> dict[str, Any] | None:
    if not PRIVATE_KEY.search(lines[n - 1]):
        return None
    end = n
    for m in range(n, min(len(lines), n + 100) + 1):
        if PRIVATE_KEY_END.search(lines[m - 1]):
            end = m
            break
    body = [ln for ln in lines[n : end - 1]]
    return make_finding(
        TEST, f, n, end, title="Private key in the code", severity="critical", confidence="high", cwe="CWE-321", owasp="A02",
        explanation=f"{f.path} contains a private key block starting at line {n}.",
        why="Anyone who can read the repository can use this key to impersonate the server or decrypt traffic. "
            "Once committed it stays in the git history even after it is deleted.",
        fix="Remove the key from the repository, revoke and replace it, and load it at runtime from a secrets manager or a file outside the project.",
        safe_example='key_path = os.environ["TLS_KEY_PATH"]  # the key file lives outside the repository',
        secrets=[ln.strip() for ln in body if len(ln.strip()) > 8],
    )


def _token(f: SourceFile, n: int, line: str) -> dict[str, Any] | None:
    for what, pattern in TOKEN_FORMATS:
        m = pattern.search(line)
        if not m:
            continue
        value = m.group(0)
        placeholder = is_placeholder(value) or "EXAMPLE" in value
        return make_finding(
            TEST, f, n, n, title=f"Hardcoded {what.split(' ', 1)[1]}", severity="critical" if not placeholder else "medium",
            confidence="low" if placeholder else "high", cwe="CWE-798", owasp="A07",
            explanation=f"Line {n} contains a value in the format of {what} ({value[:3]}...)."
                        + (" It looks like a documentation example, so confidence is low." if placeholder else ""),
            why="Keys in source code are copied with every clone, fork, and backup. Attackers scan public repositories for these formats within minutes.",
            fix="Revoke this key now, create a new one, and read it from an environment variable or a secrets manager.",
            safe_example='api_key = os.environ["SERVICE_API_KEY"]',
            secrets=[value],
        )
    return None


def _connection(f: SourceFile, n: int, line: str) -> dict[str, Any] | None:
    m = CONNECTION_STRING.search(line)
    if not m or is_placeholder(m.group(1)) or m.group(1).startswith("$"):
        return None
    return make_finding(
        TEST, f, n, n, title="Password in a connection string", severity="high", confidence="high", cwe="CWE-798", owasp="A07",
        explanation=f"Line {n} has a connection URL with a password embedded in it.",
        why="The database password travels with the code, so everyone with repository access can connect to the database.",
        fix="Keep the connection URL in an environment variable and leave only the variable name in code.",
        safe_example='DATABASE_URL = os.environ["DATABASE_URL"]',
        secrets=[m.group(1)],
    )


def _assignment(f: SourceFile, n: int, line: str) -> dict[str, Any] | None:
    stripped = line.lstrip()
    if stripped.startswith(("#", "//", "*", "/*", "--")):
        return None
    for m in ASSIGNMENT.finditer(line):
        name, value = m.group("name"), m.group("value")
        if NOT_A_SECRET_NAME.search(name) or not _value_looks_real(value):
            continue
        placeholder = is_placeholder(value)
        bits = entropy(value)
        if placeholder:
            confidence = "low"
        elif bits >= 3.0 and len(value) >= 8:
            confidence = "high"
        else:
            confidence = "medium"
        detail = (
            " The value looks like a placeholder, so confidence is low." if placeholder
            else f" The value is {len(value)} characters with high randomness ({bits:.1f} bits per character), like a real key."
            if confidence == "high" else " The value is short or simple, so it may be a weak password rather than a generated key."
        )
        short = name.split(".")[-1]
        env_name = re.sub(r"[^A-Za-z0-9]", "_", short).upper()
        return make_finding(
            TEST, f, n, n, title="Hardcoded secret", severity="high", confidence=confidence, cwe="CWE-798", owasp="A07",
            explanation=f"`{name}` on line {n} is set to a literal value ({value[:3]}...).{detail}",
            why="A secret in source code is shared with everyone who can read the repository and stays in its history after it is removed.",
            fix="Move the value to an environment variable or a secrets manager, then revoke and replace the exposed one.",
            safe_example=f'{short} = os.environ["{env_name}"]',
            secrets=[value],
        )
    return None


TEST = TestInfo(
    id="hardcoded_secrets",
    name="Hardcoded secrets",
    checks="Keys, tokens, private keys, connection-string passwords, and password-like values written into the code, "
           "with a randomness check; placeholders get low confidence.",
    languages="All source files and config files (Python, JavaScript, TypeScript, Java, C, C++, YAML, JSON)",
    run=run,
)
