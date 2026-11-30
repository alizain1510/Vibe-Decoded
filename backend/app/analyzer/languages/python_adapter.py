"""The "python" adapter: the existing ast analyzer, unchanged, behind the common interface.

The pipeline below is the same sequence of detectors the runner used before languages were
added; only its output is packaged as a LanguageResult.
"""

from __future__ import annotations

from pathlib import Path

from app.analyzer.algorithms import detect_algorithms
from app.analyzer.classes import detect_classes
from app.analyzer.context import AnalysisContext, ensure_unique_ids
from app.analyzer.entrypoints import detect_entry_points
from app.analyzer.functions import detect_functions, resolve_calls
from app.analyzer.graph import build_call_graph, build_import_graph, graph_to_json
from app.analyzer.health import detect_health
from app.analyzer.languages.base import FileRecord, LanguageResult
from app.analyzer.oop import detect_oop
from app.analyzer.parser import parse_project
from app.analyzer.structures import detect_structures
from app.analyzer.symbols import SymbolIndex


class PythonAdapter:
    name = "python"
    label = "Python"
    extensions = (".py",)

    def missing_grammars(self) -> set[str]:
        return set()  # uses the standard library's ast module

    def analyze(self, root: Path, paths: list[str] | None = None) -> LanguageResult:
        # The ast pipeline discovers .py files itself (same skip rules as before).
        project = parse_project(root)
        index = SymbolIndex(project.files)

        functions = detect_functions(project.files)
        resolve_calls(project.files, functions, index)
        classes = detect_classes(project.files)
        ctx = AnalysisContext(project.files, index, functions, classes)

        concepts = (
            detect_entry_points(ctx) + detect_oop(ctx) + detect_structures(ctx) + detect_algorithms(ctx) + detect_health(ctx)
        )
        ensure_unique_ids(concepts)

        import_graph, external_libraries = build_import_graph(ctx)
        call_graph = build_call_graph(ctx)
        graph = graph_to_json(ctx, import_graph, call_graph)

        return LanguageResult(
            language=self.name,
            label=self.label,
            files=[FileRecord(f.path, f.line_count, self.name, f.module) for f in project.files],
            errors=list(project.errors),
            findings=functions + classes + concepts,
            graph_nodes=graph["nodes"],
            graph_edges=graph["edges"],
            external_libraries=external_libraries,
            skipped_dirs=project.skipped,
        )
