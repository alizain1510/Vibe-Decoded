"""Run the full analysis on a project folder and return JSON-ready results.

Files are routed to a language adapter by extension (see languages/registry.py). Python goes
through the original ast analyzer unchanged; other languages go through the generic
tree-sitter extractor. Results are merged into one set of findings, one graph, and one summary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.analyzer.files import decode, describe_files
from app.analyzer.security import run_security
from app.analyzer.languages.base import FileRecord, LanguageResult
from app.analyzer.languages.registry import SETUP_COMMAND, Registry, discover, get_registry, skip
from app.analyzer.models import ParseError
from app.analyzer.summary import build_summary

MOVED_TO_SECURITY = {"hardcoded_secret", "empty_catch"}
KIND_ORDER = {"function": 0, "class": 1, "entry_point": 2, "oop": 3, "structure": 4, "algorithm": 5, "health": 6}


@dataclass
class _ProjectView:
    """What build_summary reads: files (path, line_count) and errors."""

    files: list[FileRecord]
    errors: list[ParseError] = field(default_factory=list)


def analyze_project(root: Path | str, registry: Registry | None = None) -> dict[str, Any]:
    root = Path(root).resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Project root is not a folder: {root}")
    registry = registry or get_registry()
    found = discover(root, registry)

    results: list[LanguageResult] = []
    python = registry.get("python")
    if python is not None:
        results.append(python.analyze(root, found.by_adapter.get("python", [])))
    for adapter in registry.adapters:
        if adapter.name == "python":
            continue
        paths = found.by_adapter.get(adapter.name, [])
        if not paths:
            continue
        missing = adapter.missing_grammars()
        if missing:
            for path in paths:
                skip(found, path, f"The {adapter.label} grammar is not installed. Run: {SETUP_COMMAND}")
            continue
        results.append(adapter.analyze(root, paths))

    files: list[FileRecord] = sorted((f for r in results for f in r.files), key=lambda f: f.path)
    errors: list[ParseError] = [e for r in results for e in r.errors]
    findings = []
    libraries: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for r in results:
        for f in r.findings:
            f.details.setdefault("language", r.language)
            findings.append(f)
        for lib in r.external_libraries:
            libraries.append({**lib, "language": lib.get("language", r.language)})
        nodes.extend({**n, "language": n.get("language", r.language)} for n in r.graph_nodes)
        edges.extend(r.graph_edges)
    # Secrets and swallowed errors are reported by the Security tab (tests 1 and 10), not Health, so the
    # same lines are never listed twice. The detectors stay; their results are simply not Health findings.
    findings = [f for f in findings if not (f.kind == "health" and f.details.get("concept") in MOVED_TO_SECURITY)]
    findings.sort(key=lambda f: (f.file, f.start_line, KIND_ORDER.get(f.kind, 9), f.name))

    summary = build_summary(_ProjectView(files, errors), findings, libraries)
    summary["languages"] = _language_summary(results, findings)
    summary["approximate_calls"] = any(r.language != "python" for r in results if r.files)

    skipped_dirs = sorted({*found.skipped_dirs, *(d for r in results for d in r.skipped_dirs)})
    result = {
        "root": root.name,
        "files": [{"path": f.path, "module": f.module, "lines": f.line_count, "language": f.language} for f in files],
        "parse_errors": [e.to_dict() for e in errors],
        "skipped_dirs": skipped_dirs,
        "skipped_files": found.skipped_files,
        "skipped_file_count": found.skipped_count,
        "findings": [f.to_dict() for f in findings],
        "graph": {"nodes": nodes, "edges": edges},
        "external_libraries": libraries,
        "summary": summary,
    }
    # Roles and links per file, from the findings above plus each file's own text (never run).
    result["file_info"] = describe_files(result, lambda path: decode((root / path).read_bytes()))
    # Static security tests over the same files plus config files (.env, Dockerfile, requirements, CI).
    result["security"] = run_security(root, result)
    checked = set(result["security"].get("config_files", []))
    if checked:  # read by the security tests, so not "skipped"
        kept = [f for f in result["skipped_files"] if f["path"] not in checked]
        result["skipped_file_count"] -= len(result["skipped_files"]) - len(kept)
        result["skipped_files"] = kept
    return result


def _language_summary(results: list[LanguageResult], findings: list) -> dict[str, dict[str, Any]]:
    """Files, lines, functions, and classes per language. One adapter can report several
    languages (JavaScript and TypeScript), so this groups by each file's own language."""
    labels: dict[str, str] = {}
    files_by_language: dict[str, list[FileRecord]] = {}
    for r in results:
        labels.setdefault(r.language, r.label)
        labels.update(r.labels)
        for f in r.files:
            files_by_language.setdefault(f.language, []).append(f)
    if not files_by_language and any(r.language == "python" for r in results):
        files_by_language["python"] = []  # an empty project still reports Python
    out: dict[str, dict[str, Any]] = {}
    for language, files in files_by_language.items():
        mine = [f for f in findings if f.details.get("language") == language]
        out[language] = {
            "label": labels.get(language, language),
            "files": len(files),
            "lines": sum(f.line_count for f in files),
            "functions": sum(1 for f in mine if f.kind == "function"),
            "classes": sum(1 for f in mine if f.kind == "class"),
        }
    return out
