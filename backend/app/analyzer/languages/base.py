"""The common shape every language adapter returns, plus byte-offset line mapping."""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from app.analyzer.models import Finding, ParseError


@dataclass
class FileRecord:
    """One analyzed source file. `path` is posix and relative to the project root."""

    path: str
    line_count: int
    language: str
    module: str | None = None  # Python dotted module name; None for other languages


@dataclass
class LanguageResult:
    language: str
    label: str
    files: list[FileRecord] = field(default_factory=list)
    errors: list[ParseError] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    graph_nodes: list[dict[str, Any]] = field(default_factory=list)
    graph_edges: list[dict[str, Any]] = field(default_factory=list)
    external_libraries: list[dict[str, Any]] = field(default_factory=list)
    skipped_dirs: list[str] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)  # language id -> label for files this adapter reports


class LanguageAdapter(Protocol):
    name: str  # stable id, e.g. "python", "javascript"
    label: str  # display name, e.g. "Python"
    extensions: tuple[str, ...]  # lower-case, with the dot

    def missing_grammars(self) -> set[str]:
        """Grammars this adapter needs that are not installed (empty when ready)."""
        ...

    def analyze(self, root: Path, paths: list[str]) -> LanguageResult:
        """Analyze the given files (relative posix paths under root). Never executes code."""
        ...


_NEWLINE = re.compile(rb"\r\n|\r|\n")


class LineMap:
    """1-based line numbers from byte offsets, splitting on \\r\\n, \\r, and \\n exactly like the
    Python analyzer and the code viewer. tree-sitter rows are not used: they ignore a lone \\r."""

    def __init__(self, data: bytes):
        self.starts = [0] + [m.end() for m in _NEWLINE.finditer(data)]
        self.size = len(data)
        ends_with_newline = data.endswith((b"\n", b"\r"))
        self.line_count = 0 if not data else len(self.starts) - (1 if ends_with_newline else 0)

    def line(self, offset: int) -> int:
        return bisect.bisect_right(self.starts, max(0, offset)) if self.size else 1

    def span(self, start_byte: int, end_byte: int) -> tuple[int, int]:
        """Inclusive line range for bytes [start_byte, end_byte)."""
        start = self.line(start_byte)
        end = self.line(max(start_byte, end_byte - 1))
        return start, max(start, end)
