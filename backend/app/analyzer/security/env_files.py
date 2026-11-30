"""Test 2: committed environment and key files.

Flags .env files, private key files, and package-manager credential files that are present in the
upload and not excluded by a .gitignore in the project. Values are masked in the snippet.
"""

from __future__ import annotations

import fnmatch
import posixpath
import re
from typing import Any

from app.analyzer.security.base import NotRun, SecurityProject, SourceFile, TestInfo, entropy, is_placeholder, make_finding

ENV_NAME = re.compile(r"^(\.env(\..+)?|\.envrc|[\w.-]+\.env)$")
TEMPLATE = re.compile(r"(?i)\.(example|sample|template|dist|defaults?)$")
KEY_FILE = re.compile(r"^(id_(rsa|dsa|ecdsa|ed25519)|.+\.(pem|key|p12|pfx|jks|keystore))$")
CREDENTIAL_FILE = {".npmrc", ".pypirc", ".netrc", "credentials"}
ENV_LINE = re.compile(r"^\s*(?:export\s+)?(?P<name>[A-Za-z_][A-Za-z0-9_.]*)\s*[=:]\s*(?P<value>.*?)\s*$")
SENSITIVE = re.compile(r"(?i)(passw|pwd|secret|token|api[_-]?key|access[_-]?key|private|credential|auth)")


def is_security_file(path: str) -> bool:
    """Files this test reads (used by upload filtering too)."""
    name = path.rsplit("/", 1)[-1]
    return bool(ENV_NAME.match(name) or KEY_FILE.match(name) or name in CREDENTIAL_FILE or name == ".gitignore")


# ---- a small .gitignore matcher (enough for the usual patterns) --------------------------------


def _rules(project: SecurityProject) -> list[tuple[str, str, bool, bool]]:
    """(base dir, pattern, negated, dir_only) for every .gitignore in the project, shallowest first."""
    rules = []
    for f in sorted((g for g in project.config_files if g.name == ".gitignore"), key=lambda g: g.path.count("/")):
        base = posixpath.dirname(f.path)
        for raw in f.lines:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            negated = line.startswith("!")
            line = line[1:] if negated else line
            dir_only = line.endswith("/")
            rules.append((base, line.rstrip("/"), negated, dir_only))
    return rules


def _match(pattern: str, rel: str) -> bool:
    if "/" in pattern.strip("/"):  # anchored to the .gitignore's folder
        pat = pattern.lstrip("/")
        return fnmatch.fnmatchcase(rel, pat) or fnmatch.fnmatchcase(rel, pat.replace("**/", "")) or (
            pat.startswith("**/") and any(fnmatch.fnmatchcase("/".join(rel.split("/")[i:]), pat[3:]) for i in range(rel.count("/") + 1))
        )
    pat = pattern.lstrip("/")
    parts = rel.split("/")
    if pattern.startswith("/"):
        return fnmatch.fnmatchcase(parts[0], pat) if len(parts) == 1 else fnmatch.fnmatchcase(parts[0], pat)
    return any(fnmatch.fnmatchcase(p, pat) for p in parts)


def is_ignored(path: str, rules: list[tuple[str, str, bool, bool]]) -> bool:
    ignored = False
    for base, pattern, negated, dir_only in rules:
        if base and not path.startswith(base + "/"):
            continue
        rel = path[len(base) + 1 :] if base else path
        target = posixpath.dirname(rel) if dir_only else rel
        if not target:
            continue
        if _match(pattern, target) or (dir_only and any(_match(pattern, "/".join(target.split("/")[: i + 1])) for i in range(target.count("/") + 1))):
            ignored = not negated
    return ignored


# ---- the test -------------------------------------------------------------------------------------


def run(project: SecurityProject) -> list[dict[str, Any]]:
    if not project.config_checked:
        raise NotRun("This project was uploaded before configuration files were kept. Upload it again to run this test.")
    rules = _rules(project)
    out = []
    for f in project.config_files:
        if f.name == ".gitignore" or is_ignored(f.path, rules):
            continue
        if KEY_FILE.match(f.name):
            out.append(_key_file(f))
        elif ENV_NAME.match(f.name) or f.name in CREDENTIAL_FILE:
            finding = _env_file(f)
            if finding:
                out.append(finding)
    return out


def _key_file(f: SourceFile) -> dict[str, Any]:
    end = max(len(f.lines), 1)
    secret_lines = [ln.strip() for ln in f.lines if ln.strip() and not ln.startswith("-----")]
    return make_finding(
        TEST, f, 1, end, title="Key file in the project", severity="critical" if "PRIVATE" in f.text else "high",
        confidence="high" if "PRIVATE" in f.text else "medium", cwe="CWE-312", owasp="A05",
        explanation=f"{f.path} is a key or certificate file and no .gitignore rule excludes it.",
        why="A private key in the repository lets anyone with access impersonate the service or decrypt its traffic.",
        fix=f"Delete {f.name} from the repository, add it to .gitignore, and replace the key if it was ever pushed.",
        safe_example="# .gitignore\n*.pem\n*.key",
        secrets=secret_lines,
    )


def _env_file(f: SourceFile) -> dict[str, Any] | None:
    entries = []
    for n, line in enumerate(f.lines, start=1):
        m = ENV_LINE.match(line)
        if not m or line.lstrip().startswith("#"):
            continue
        value = m.group("value").strip().strip("'\"")
        entries.append((n, m.group("name"), value))
    filled = [(n, k, v) for n, k, v in entries if v and not is_placeholder(v)]
    if not filled:
        return None  # an empty template is fine to commit
    template = bool(TEMPLATE.search(f.name))
    sensitive = [(n, k, v) for n, k, v in filled if SENSITIVE.search(k) or (len(v) >= 16 and entropy(v) >= 3.5)]
    start, end = filled[0][0], filled[-1][0]
    names = ", ".join(k for _, k, _ in (sensitive or filled)[:5])
    if template:
        severity, confidence = ("medium", "medium") if sensitive else ("low", "low")
    else:
        severity, confidence = ("high", "high") if sensitive else ("medium", "medium")
    return make_finding(
        TEST, f, start, end, title="Environment file committed" if not template else "Template with real-looking values",
        severity=severity, confidence=confidence, cwe="CWE-538", owasp="A05",
        explanation=(f"{f.path} sets {len(filled)} value{'s' if len(filled) != 1 else ''} ({names}) and no .gitignore rule excludes it."
                     + (" It is named like a template, but its values are filled in." if template else "")),
        why="Environment files usually hold database passwords and API keys. Committed once, they are visible to everyone "
            "with repository access and remain in the git history.",
        fix=f"Remove {f.name} from the repository, add it to .gitignore, rotate the values it contained, and commit a "
            ".env.example with empty values instead.",
        safe_example="# .gitignore\n.env\n.env.*\n!.env.example\n\n# .env.example\nDATABASE_URL=\nAPI_KEY=",
        secrets=[v for _, _, v in filled],
    )


TEST = TestInfo(
    id="committed_env_files",
    name="Committed environment files",
    checks=".env files, key files (.pem, id_rsa), and credential files (.npmrc, .pypirc) in the upload that no .gitignore excludes.",
    languages="Project files of any language",
    run=run,
)
