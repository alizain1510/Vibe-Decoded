"""Totals per kind and per file, computed only from findings (never estimated)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.analyzer.models import Finding, Project

CONCEPT_KINDS = {
    "entry_point": "entry_points",
    "oop": "oop_concepts",
    "structure": "data_structures",
    "algorithm": "algorithms",
    "health": "health_issues",
    "component": "components",
}


def build_summary(
    project: Project, findings: list[Finding], external_libraries: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    kinds = Counter(f.kind for f in findings)
    functions = [f for f in findings if f.kind == "function"]
    classes = [f for f in findings if f.kind == "class"]

    totals: dict[str, int] = {
        "files": len(project.files),
        "lines": sum(f.line_count for f in project.files),
        "parse_errors": len(project.errors),
        "functions": kinds.get("function", 0),
        "methods": sum(1 for f in functions if f.details.get("is_method")),
        "async_functions": sum(1 for f in functions if f.details.get("is_async")),
        "nested_functions": sum(1 for f in functions if f.details.get("is_nested")),
        "classes": kinds.get("class", 0),
        "dataclasses": sum(1 for c in classes if c.details.get("is_dataclass")),
    }
    for kind, label in CONCEPT_KINDS.items():
        totals[label] = kinds.get(kind, 0)
    if external_libraries is not None:
        totals["external_libraries"] = sum(1 for lib in external_libraries if not lib["stdlib"])
        totals["stdlib_modules"] = sum(1 for lib in external_libraries if lib["stdlib"])

    # Per concept, e.g. concepts["structure"]["dict"] == 3; roles counted separately.
    concepts: dict[str, dict[str, int]] = {kind: {} for kind in CONCEPT_KINDS}
    roles: dict[str, int] = {}
    for f in findings:
        if f.kind in concepts:
            name = f.details.get("concept", "")
            concepts[f.kind][name] = concepts[f.kind].get(name, 0) + 1
            role = f.details.get("role")
            if f.kind == "structure" and role:
                roles[role] = roles.get(role, 0) + 1
    concepts = {k: dict(sorted(v.items())) for k, v in concepts.items()}

    per_file: dict[str, dict[str, int]] = {}
    for pf in project.files:
        per_file[pf.path] = {"lines": pf.line_count, "function": 0, "class": 0}
    for f in findings:
        counts = per_file.setdefault(f.file, {"function": 0, "class": 0})
        counts[f.kind] = counts.get(f.kind, 0) + 1

    severity: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
    for f in findings:
        if f.kind == "health":
            severity[f.details["severity"]] += 1

    return {
        "totals": totals,
        "health": severity,
        "concepts": concepts,
        "structure_roles": dict(sorted(roles.items())),
        "per_file": per_file,
    }
