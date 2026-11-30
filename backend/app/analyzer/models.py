"""Core data shapes shared by every detector.

Every finding carries `file`, `start_line`, and `end_line`, taken straight from AST nodes.
"""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Finding:
    id: str
    kind: str
    name: str
    file: str  # posix path relative to the project root
    start_line: int
    end_line: int
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParsedFile:
    path: str  # posix path relative to the project root
    module: str  # dotted module name derived from the path
    is_package: bool  # True for __init__.py
    source: str
    tree: ast.Module
    line_count: int
    # Function and class definitions with scope info (scopes.Definition), computed once at parse time.
    definitions: list[Any] = field(default_factory=list, repr=False, compare=False)
    _nodes: list[ast.AST] | None = field(default=None, repr=False, compare=False)

    def all_nodes(self) -> list[ast.AST]:
        """Every node in the file (ast.walk order), walked once and reused by all detectors."""
        if self._nodes is None:
            self._nodes = list(ast.walk(self.tree))
        return self._nodes


@dataclass
class ParseError:
    file: str
    line: int | None
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Project:
    root_name: str
    files: list[ParsedFile]
    errors: list[ParseError]
    skipped: list[str] = field(default_factory=list)


def make_id(kind: str, file: str, qualname: str, start_line: int) -> str:
    """Stable, readable finding id. The line disambiguates redefinitions (e.g. property setters)."""
    return f"{kind}:{file}:{qualname}:{start_line}"


def node_range(node: ast.AST) -> tuple[int, int]:
    """Line range of a node, including decorators when present."""
    start = node.lineno  # type: ignore[attr-defined]
    decorators = getattr(node, "decorator_list", None) or []
    if decorators:
        start = min(start, min(d.lineno for d in decorators))
    return start, node.end_lineno  # type: ignore[attr-defined]


def unparse(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - ast.unparse handles every node the parser produces
        return None
