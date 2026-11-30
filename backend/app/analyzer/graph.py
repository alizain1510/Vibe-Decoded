"""File dependency graph (project-internal imports), function call graph, and external libraries.

Graphs are networkx DiGraphs. `graph_to_json` flattens them, plus the file / class / function
containment, into the node and edge lists the Map view draws.
"""

from __future__ import annotations

import ast
import sys
from typing import Any

import networkx as nx

from app.analyzer.context import AnalysisContext

STDLIB = set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}


def file_node_id(path: str) -> str:
    return f"file:{path}"


def build_import_graph(ctx: AnalysisContext) -> tuple[nx.DiGraph, list[dict[str, Any]]]:
    """Edges importer -> imported file, with import lines. Unresolved absolute imports are external."""
    g = nx.DiGraph()
    path_of = {f.module: f.path for f in ctx.files}
    externals: dict[str, dict[str, Any]] = {}

    def edge(src: str, module: str, line: int) -> None:
        dst = path_of[module]
        if dst == src:
            return
        if g.has_edge(src, dst):
            if line not in g[src][dst]["lines"]:
                g[src][dst]["lines"].append(line)
        else:
            g.add_edge(src, dst, lines=[line])

    def external(name: str, path: str, line: int) -> None:
        top = name.split(".")[0]
        entry = externals.setdefault(
            top, {"name": top, "stdlib": top in STDLIB, "files": set(), "occurrences": []}
        )
        entry["files"].add(path)
        entry["occurrences"].append({"file": path, "line": line})

    for f in ctx.files:
        g.add_node(f.path)
        for n in f.all_nodes():
            if isinstance(n, ast.Import):
                for a in n.names:
                    mod = ctx.index.resolve_module(f.module, a.name)
                    if mod:
                        edge(f.path, mod, n.lineno)
                    else:
                        external(a.name, f.path, n.lineno)
            elif isinstance(n, ast.ImportFrom):
                base_name = n.module or ""
                base = ctx.index.resolve_module(f.module, base_name, n.level) if (base_name or n.level) else None
                targets = set()
                for a in n.names:
                    if a.name != "*":
                        sub_name = f"{base_name}.{a.name}" if base_name else a.name
                        sub = ctx.index.resolve_module(f.module, sub_name, n.level)
                        if sub:
                            targets.add(sub)
                            continue
                    if base:
                        targets.add(base)
                for t in sorted(targets):
                    edge(f.path, t, n.lineno)
                if not targets and n.level == 0 and base_name:
                    external(base_name, f.path, n.lineno)

    for _, _, data in g.edges(data=True):
        data["lines"].sort()
    libs = []
    for entry in sorted(externals.values(), key=lambda e: e["name"]):
        entry["files"] = sorted(entry["files"])
        entry["occurrences"].sort(key=lambda o: (o["file"], o["line"]))
        libs.append(entry)
    return g, libs


def build_call_graph(ctx: AnalysisContext) -> nx.DiGraph:
    """Function -> function edges for every call resolved within the project, with call lines."""
    g = nx.DiGraph()
    for fn in ctx.functions:
        g.add_node(fn.id)
    for fn in ctx.functions:
        for call in fn.details["calls"]:
            target = call["target"]
            if not target:
                continue
            if g.has_edge(fn.id, target):
                if call["line"] not in g[fn.id][target]["lines"]:
                    g[fn.id][target]["lines"].append(call["line"])
            else:
                g.add_edge(fn.id, target, lines=[call["line"]])
    return g


def graph_to_json(ctx: AnalysisContext, imports: nx.DiGraph, calls: nx.DiGraph) -> dict[str, list]:
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    for f in ctx.files:
        nodes.append({
            "id": file_node_id(f.path), "kind": "file", "label": f.path, "file": f.path,
            "start_line": 1, "end_line": max(f.line_count, 1), "parent": None,
        })

    def parent_id(details: dict[str, Any], file: str) -> str:
        module = details["module"]
        if details.get("parent_class") and (module, details["parent_class"]) in ctx.class_by_key:
            return ctx.class_by_key[(module, details["parent_class"])].id
        if details.get("parent_function"):
            fid = ctx.index.functions.get((module, details["parent_function"]))
            if fid:
                return fid
        return file_node_id(file)

    for c in ctx.classes:
        nodes.append({
            "id": c.id, "kind": "class", "label": c.details["qualname"], "file": c.file,
            "start_line": c.start_line, "end_line": c.end_line, "parent": parent_id(c.details, c.file),
        })
        for base in ctx.index.base_classes((c.details["module"], c.details["qualname"])):
            edges.append({
                "id": f"inherits:{c.id}->{ctx.index.classes[base].id}", "kind": "inherits",
                "source": c.id, "target": ctx.index.classes[base].id,
                "file": c.file, "lines": [c.details["def_line"]],
            })
    for fn in ctx.functions:
        nodes.append({
            "id": fn.id, "kind": "function", "label": fn.details["qualname"], "file": fn.file,
            "start_line": fn.start_line, "end_line": fn.end_line, "parent": parent_id(fn.details, fn.file),
        })

    for src, dst, data in imports.edges(data=True):
        edges.append({
            "id": f"imports:{src}->{dst}", "kind": "imports",
            "source": file_node_id(src), "target": file_node_id(dst), "file": src, "lines": data["lines"],
        })
    by_id = {fn.id: fn for fn in ctx.functions}
    for src, dst, data in calls.edges(data=True):
        edges.append({
            "id": f"calls:{src}->{dst}", "kind": "calls",
            "source": src, "target": dst, "file": by_id[src].file, "lines": sorted(data["lines"]),
        })
    # Calls made at module level (e.g. in `if __name__ == "__main__":`) come from the file itself.
    module_calls: dict[tuple[str, str], list[int]] = {}
    for fn in ctx.functions:
        for caller in fn.details["callers"]:
            if caller["id"] is None:
                module_calls.setdefault((caller["file"], fn.id), []).append(caller["call_line"])
    for (file, target), lines in sorted(module_calls.items()):
        edges.append({
            "id": f"calls:{file_node_id(file)}->{target}", "kind": "calls",
            "source": file_node_id(file), "target": target, "file": file, "lines": sorted(lines),
        })
    return {"nodes": nodes, "edges": edges}
