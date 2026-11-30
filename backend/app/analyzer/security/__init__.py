"""Static security tests. One module per test; `run_security` runs them all.

Nothing here runs, imports, or installs the analyzed project. Results list every test with its
status (passed, N issues, or not run) and every finding with exact file and line ranges.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.analyzer.parser import SKIP_DIRS
from app.analyzer.security import (
    auth, bandit_check, client_web, containers, crypto, dependencies, deserialization, env_files, error_handling, file_paths,
    injection, insecure_config, secrets, taint,
)
from app.analyzer.security.base import (
    CONFIDENCE_ORDER, LANGUAGE_BY_EXT, SEVERITY_ORDER, NotRun, SecurityProject, SourceFile, TestInfo, split_lines,
)

TESTS: list[TestInfo] = [
    secrets.TEST,
    env_files.TEST,
    injection.TEST,
    deserialization.TEST,
    crypto.TEST,
    insecure_config.TEST,
    file_paths.TEST,
    client_web.TEST,
    auth.TEST,
    error_handling.TEST,
    dependencies.TEST_UNPINNED,
    dependencies.TEST_OSV,
    containers.TEST,
    taint.TEST,
]
STATIC_NOTE = "These are static checks. Results can include false positives and cannot find every issue."
MAX_CONFIG_FILES = 80
MAX_CONFIG_BYTES = 512 * 1024


SETTINGS_EXTENSIONS = (".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".conf", ".properties")


def is_config_file(path: str) -> bool:
    """Non-source files the security tests read: env and key files, .gitignore, dependency, container, and CI files,
    and settings files (YAML, JSON, TOML, INI, properties) that the secrets test scans."""
    name = path.rsplit("/", 1)[-1].lower()
    return (env_files.is_security_file(path) or dependencies.is_dependency_file(path) or containers.is_container_file(path)
            or name.endswith(SETTINGS_EXTENSIONS))


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def find_config_files(root: Path) -> list[str]:
    """Relative paths of config files under root (skipping vendor folders), capped."""
    out = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if any(part in SKIP_DIRS for part in rel.split("/")[:-1]) or path.is_symlink() or not path.is_file():
            continue
        if is_config_file(rel) and path.stat().st_size <= MAX_CONFIG_BYTES:
            out.append(rel)
            if len(out) >= MAX_CONFIG_FILES:
                break
    return out


def project_from_folder(root: Path, analysis: dict[str, Any]) -> SecurityProject:
    sources = []
    for f in analysis.get("files", []):
        ext = "." + f["path"].rsplit(".", 1)[-1].lower() if "." in f["path"] else ""
        sources.append(SourceFile(f["path"], _decode((root / f["path"]).read_bytes()), LANGUAGE_BY_EXT.get(ext, f.get("language") or "python")))
    configs = [SourceFile(p, _decode((root / p).read_bytes()), "config") for p in find_config_files(root)]
    return SecurityProject(sources, configs, analysis, config_checked=True)


def run_tests(project: SecurityProject, tests: list[TestInfo] | None = None) -> dict[str, Any]:
    results, findings = [], []
    for test in tests or TESTS:
        entry = {"id": test.id, "name": test.name, "checks": test.checks, "languages": test.languages, "note": test.note}
        try:
            found = test.run(project)
        except NotRun as exc:
            results.append({**entry, "status": "not_run", "issues": 0, "reason": str(exc)})
            continue
        except Exception as exc:  # one broken test must not hide the others
            results.append({**entry, "status": "not_run", "issues": 0, "reason": f"The test failed to run ({type(exc).__name__})."})
            continue
        found = _dedupe(found)
        findings += found
        results.append({**entry, "status": "issues" if found else "passed", "issues": len(found), "reason": None})
    _mark_cross_test_overlaps(findings)
    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], CONFIDENCE_ORDER[f["confidence"]], f["file"], f["start_line"], f["test_id"]))
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITY_ORDER}
    return {"tests": results, "findings": findings, "counts": counts, "note": STATIC_NOTE, "bandit": None}


def run_security(root: Path, analysis: dict[str, Any]) -> dict[str, Any]:
    """All tests on an extracted project folder, plus the optional Bandit cross-check."""
    project = project_from_folder(root, analysis)
    report = run_tests(project)
    report["config_files"] = [f.path for f in project.config_files]
    python_files = [f.path for f in project.sources if f.language == "python"]
    bandit = bandit_check.run_bandit(root, python_files)
    if bandit is not None:
        matched = bandit_check.mark_overlaps(report["findings"], bandit)
        report["bandit"] = {"results": len(bandit), "matched": matched}
    return report


def _dedupe(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen, out = set(), []
    for f in found:
        key = (f["file"], f["start_line"], f["end_line"], f["title"])
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def _mark_cross_test_overlaps(findings: list[dict[str, Any]]) -> None:
    """A finding whose lines another test also flags says so, so the same lines are not read as two separate problems."""
    for a in findings:
        for b in findings:
            if a is b or a["test_id"] == b["test_id"] or a["file"] != b["file"]:
                continue
            if a["start_line"] <= b["end_line"] and b["start_line"] <= a["end_line"] and b["test_name"] not in a["also_flagged_by"]:
                a["also_flagged_by"].append(b["test_name"])


__all__ = ["TESTS", "STATIC_NOTE", "run_security", "run_tests", "is_config_file", "SecurityProject", "SourceFile", "split_lines"]
