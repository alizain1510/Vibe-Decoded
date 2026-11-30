"""Shared state handed to every concept detector, plus small helpers they all use."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any

from app.analyzer.models import Finding, ParsedFile, make_id, node_range
from app.analyzer.scopes import dotted_name
from app.analyzer.symbols import SymbolIndex


@dataclass
class AnalysisContext:
    files: list[ParsedFile]
    index: SymbolIndex
    functions: list[Finding]
    classes: list[Finding]
    by_id: dict[str, Finding] = field(init=False)
    class_by_key: dict[tuple[str, str], Finding] = field(init=False)

    def __post_init__(self) -> None:
        self.by_id = {f.id: f for f in self.functions + self.classes}
        self.class_by_key = {(c.details["module"], c.details["qualname"]): c for c in self.classes}

    def canonical(self, module: str, node: ast.AST) -> str | None:
        """Fully qualified name of an imported or builtin callable, e.g. `deque` -> `collections.deque`.

        Returns None for names defined in the project (they shadow builtins) and for
        expressions that are not plain dotted names.
        """
        parts = dotted_name(node)
        if not parts or parts[0] == "super()":
            return None
        head = parts[0]
        ref = self.index.imports.get(module, {}).get(head)
        if ref is not None:
            if ref.kind == "module":
                base = ref.target
            elif ref.level == 0 and ref.target:
                base = f"{ref.target}.{ref.name}"
            else:
                return None  # relative import: project code, not a library
            return ".".join([base, *parts[1:]])
        if (module, head) in self.index.functions or (module, head) in self.index.classes:
            return None
        return ".".join(parts)

    def function_for(self, f: ParsedFile, qualname: str, start_line: int) -> Finding | None:
        return self.by_id.get(make_id("function", f.path, qualname, start_line))

    def owner_at(self, f: ParsedFile, line: int) -> str | None:
        """Qualname of the innermost function or class whose range contains the line."""
        best: tuple[int, str] | None = None
        for d in f.definitions:
            start, end = node_range(d.node)
            if start <= line <= end and (best is None or start >= best[0]):
                best = (start, d.qualname)
        return best[1] if best else None


def concept_finding(
    kind: str,
    concept: str,
    f: ParsedFile,
    start_line: int,
    end_line: int,
    name: str,
    evidence: str,
    **details: Any,
) -> Finding:
    """Build a concept finding. Ids are made unique later by `ensure_unique_ids`."""
    return Finding(
        id=make_id(kind, f.path, f"{concept}.{name}", start_line),
        kind=kind,
        name=name,
        file=f.path,
        start_line=start_line,
        end_line=end_line,
        details={"concept": concept, "evidence": evidence, **details},
    )


def ensure_unique_ids(findings: list[Finding]) -> None:
    seen: dict[str, int] = {}
    for f in findings:
        if f.id in seen:
            seen[f.id] += 1
            f.id = f"{f.id}#{seen[f.id]}"
        else:
            seen[f.id] = 1


def stmt_range(node: ast.AST) -> tuple[int, int]:
    return node.lineno, node.end_lineno or node.lineno  # type: ignore[attr-defined]
