"""Test 11: dependency risks.

Unpinned dependencies in requirements*.txt and package.json (npm version ranges only count when no
lock file sits next to package.json). The separate known-vulnerability test asks the OSV.dev API
about pinned versions. It sends ONLY package names, versions, and ecosystems (never source code),
has a timeout, and runs only when SECURITY_OSV_CHECK=1. Disabled or offline, it is "Not run".
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import urllib.error
import urllib.request
from typing import Any

from app.analyzer.security.base import NotRun, SecurityProject, SourceFile, TestInfo, make_finding

REQUIREMENTS = re.compile(r"^requirements[\w.-]*\.txt$|^requirements/.+\.txt$")
REQ_LINE = re.compile(r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?P<extras>\[[^\]]*\])?\s*(?P<spec>[^;#]*)")
LOCK_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json", "bun.lockb"}
OSV_URL = "https://api.osv.dev/v1/querybatch"
OSV_TIMEOUT = 8.0

UNPINNED_TEXT = dict(
    cwe="CWE-1104", owasp="A06",
    why="Without an exact version, every install can pull a different release, including a broken or compromised one, "
        "and nobody can say which version is running.",
    fix="Pin exact versions (or commit a lock file) and update them on purpose.",
)


def is_dependency_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return bool(REQUIREMENTS.match(name) or REQUIREMENTS.match("/".join(path.split("/")[-2:]))) or name == "package.json" or name in LOCK_FILES


def _requirements(project: SecurityProject) -> list[SourceFile]:
    return [f for f in project.config_files if REQUIREMENTS.match(f.name) or REQUIREMENTS.match("/".join(f.path.split("/")[-2:]))]


def _packages(project: SecurityProject) -> list[SourceFile]:
    return [f for f in project.config_files if f.name == "package.json" and "node_modules/" not in f.path]


def parse_requirements(f: SourceFile) -> list[tuple[int, str, str]]:
    """(line, name, spec) for each requirement line."""
    out = []
    for n, raw in enumerate(f.lines, start=1):
        line = raw.split(" #")[0].strip()
        if not line or line.startswith(("#", "-r", "-c", "--", "-f", "-i")):
            continue
        if line.startswith(("-e ", "git+", "http://", "https://")):
            out.append((n, line, "url"))
            continue
        m = REQ_LINE.match(line)
        if m:
            out.append((n, m.group("name"), m.group("spec").strip()))
    return out


def run_unpinned(project: SecurityProject) -> list[dict[str, Any]]:
    if not project.config_checked:
        raise NotRun("This project was uploaded before dependency files were kept. Upload it again to run this test.")
    out = []
    for f in _requirements(project):
        for n, name, spec in parse_requirements(f):
            if spec == "url":
                if not re.search(r"@[0-9a-f]{40}\b", name):
                    out.append(make_finding(
                        TEST_UNPINNED, f, n, n, title="Dependency from a URL without a fixed commit", severity="low", confidence="high",
                        explanation=f"Line {n} installs from a URL or branch, which can change at any time.",
                        safe_example="git+https://github.com/org/lib@3f2c1a9e0b7d4c6f8a1e2b3c4d5e6f7a8b9c0d1e#egg=lib", **UNPINNED_TEXT,
                    ))
                continue
            if re.fullmatch(r"===?\s*[\w.+!-]+", spec) and "*" not in spec:
                continue
            what = "no version" if not spec else f"the range {spec}"
            out.append(make_finding(
                TEST_UNPINNED, f, n, n, title=f"{name} is not pinned", severity="low", confidence="high",
                explanation=f"{name} on line {n} of {f.name} has {what}, so the installed version can change between installs.",
                safe_example=f"{name}==<exact version you tested>", **UNPINNED_TEXT,
            ))
    for f in _packages(project):
        folder = posixpath.dirname(f.path)
        locked = any(posixpath.dirname(c.path) == folder and c.name in LOCK_FILES for c in project.config_files)
        try:
            data = json.loads(f.text)
        except ValueError:
            continue
        for section in ("dependencies", "devDependencies"):
            deps = data.get(section) if isinstance(data, dict) else None
            if not isinstance(deps, dict):
                continue
            for name, spec in deps.items():
                if not isinstance(spec, str):
                    continue
                s = spec.strip()
                loose = s in ("", "*", "latest", "x", "next") or s.startswith((">", "git", "http", "github:")) or "x" in s.split(".") or " - " in s or "||" in s
                ranged = s.startswith(("^", "~"))
                if not loose and not (ranged and not locked):
                    continue
                n = _json_line(f, name, section)
                what = f'"{s}"' if s else "an empty version"
                out.append(make_finding(
                    TEST_UNPINNED, f, n, n, title=f"{name} is not pinned", severity="low", confidence="high" if loose else "medium",
                    explanation=f"{name} in {section} uses {what}" + ("" if loose else " and there is no lock file next to package.json")
                                + ", so installs can pull different versions.",
                    safe_example=f'"{name}": "<exact version>"  // or commit package-lock.json', **UNPINNED_TEXT,
                ))
    return out


def _json_line(f: SourceFile, name: str, section: str) -> int:
    in_section = False
    for n, line in enumerate(f.lines, start=1):
        if re.search(rf'"{re.escape(section)}"\s*:', line):
            in_section = True
        if in_section and re.search(rf'^\s*"{re.escape(name)}"\s*:', line):
            return n
    return 1


# ---- known vulnerabilities (OSV.dev, opt-in) -----------------------------------------------------


def osv_enabled() -> bool:
    return os.getenv("SECURITY_OSV_CHECK", "0").strip().lower() in ("1", "true", "yes", "on")


def pinned_packages(project: SecurityProject) -> list[tuple[SourceFile, int, str, str, str]]:
    """(file, line, ecosystem, name, version) for exactly pinned dependencies."""
    out = []
    for f in _requirements(project):
        for n, name, spec in parse_requirements(f):
            m = re.fullmatch(r"===?\s*([\w.+!-]+)", spec)
            if m and spec != "url":
                out.append((f, n, "PyPI", name, m.group(1)))
    for f in _packages(project):
        try:
            data = json.loads(f.text)
        except ValueError:
            continue
        for section in ("dependencies", "devDependencies"):
            for name, spec in (data.get(section) or {}).items() if isinstance(data, dict) else []:
                if isinstance(spec, str) and re.fullmatch(r"\d+\.\d+\.\d+[\w.-]*", spec.strip()):
                    out.append((f, _json_line(f, name, section), "npm", name, spec.strip()))
    return out


def query_osv(packages: list[tuple[str, str, str]], opener=None) -> list[list[str]]:
    """Vulnerability IDs per (ecosystem, name, version). Sends only those three values."""
    body = json.dumps({"queries": [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in packages]}).encode()
    request = urllib.request.Request(OSV_URL, data=body, headers={"Content-Type": "application/json", "User-Agent": "vibe-decoded"})
    with (opener or urllib.request.urlopen)(request, timeout=OSV_TIMEOUT) as response:
        data = json.loads(response.read().decode("utf-8"))
    return [[v["id"] for v in (r.get("vulns") or [])] for r in data.get("results", [])]


def run_known_vulnerabilities(project: SecurityProject, opener=None) -> list[dict[str, Any]]:
    if not osv_enabled():
        raise NotRun("Turned off. It uses the external OSV.dev service; set SECURITY_OSV_CHECK=1 to send package names and versions (never code) to it.")
    if not project.config_checked:
        raise NotRun("This project was uploaded before dependency files were kept. Upload it again to run this test.")
    packages = pinned_packages(project)
    if not packages:
        raise NotRun("No exactly pinned dependencies to look up.")
    try:
        results = query_osv([(e, n, v) for _, _, e, n, v in packages[:500]], opener)
    except (urllib.error.URLError, OSError, ValueError, KeyError, TimeoutError):
        raise NotRun("OSV.dev could not be reached, so known vulnerabilities were not checked.")
    out = []
    for (f, n, ecosystem, name, version), ids in zip(packages, results):
        if not ids:
            continue
        shown = ", ".join(ids[:5]) + (f" and {len(ids) - 5} more" if len(ids) > 5 else "")
        out.append(make_finding(
            TEST_OSV, f, n, n, title=f"{name} {version} has known vulnerabilities", severity="high", confidence="high",
            cwe="CWE-1395", owasp="A06",
            explanation=f"OSV.dev lists {len(ids)} known vulnerabilit{'y' if len(ids) == 1 else 'ies'} for {name} {version} ({ecosystem}): {shown}.",
            why="Published vulnerabilities come with public details, and attackers scan for exactly these versions.",
            fix=f"Upgrade {name} to a version without these advisories (see each ID on osv.dev) and run your tests.",
            safe_example=f"{name}==<patched version>",
        ))
    return out


TEST_UNPINNED = TestInfo(
    id="unpinned_dependencies",
    name="Dependency pinning",
    checks="Dependencies in requirements*.txt or package.json without an exact version (npm ranges count only when no lock file is committed).",
    languages="requirements*.txt (Python), package.json (JavaScript, TypeScript)",
    run=run_unpinned,
)
TEST_OSV = TestInfo(
    id="known_vulnerabilities",
    name="Known vulnerabilities (OSV.dev)",
    checks="Looks up exactly pinned dependency versions in the OSV.dev vulnerability database.",
    languages="requirements*.txt (PyPI), package.json (npm)",
    run=run_known_vulnerabilities,
    note="Uses the external OSV.dev service. Only package names, versions, and ecosystems are sent, never source code. Off unless SECURITY_OSV_CHECK=1.",
)
