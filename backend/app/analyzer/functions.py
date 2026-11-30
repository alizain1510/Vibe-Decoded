"""Functions and methods, including async and nested functions.

Each finding records params (with defaults and annotations), return annotation, size in
lines, cyclomatic complexity (radon), docstring presence, calls made, and callers resolved
within the project.
"""

from __future__ import annotations

import ast
from typing import Any

from radon.visitors import ComplexityVisitor

from app.analyzer.models import Finding, ParsedFile, make_id, node_range, unparse
from app.analyzer.scopes import Definition, dotted_name, iter_scope_nodes
from app.analyzer.symbols import SymbolIndex


def extract_params(args: ast.arguments) -> list[dict[str, Any]]:
    """Parameters in declaration order with kind, annotation, and default (as source text)."""
    params: list[dict[str, Any]] = []
    positional = [*args.posonlyargs, *args.args]
    # Defaults align with the last N positional parameters.
    first_default = len(positional) - len(args.defaults)
    for i, a in enumerate(positional):
        default = args.defaults[i - first_default] if i >= first_default else None
        params.append(
            {
                "name": a.arg,
                "kind": "positional_only" if i < len(args.posonlyargs) else "positional_or_keyword",
                "annotation": unparse(a.annotation),
                "default": unparse(default),
            }
        )
    if args.vararg:
        params.append(
            {"name": args.vararg.arg, "kind": "var_positional",
             "annotation": unparse(args.vararg.annotation), "default": None}
        )
    for a, default in zip(args.kwonlyargs, args.kw_defaults):
        params.append(
            {"name": a.arg, "kind": "keyword_only",
             "annotation": unparse(a.annotation), "default": unparse(default)}
        )
    if args.kwarg:
        params.append(
            {"name": args.kwarg.arg, "kind": "var_keyword",
             "annotation": unparse(args.kwarg.annotation), "default": None}
        )
    return params


def compute_complexity(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int | None:
    """Cyclomatic complexity of the function itself (nested functions are counted separately)."""
    try:
        visitor = ComplexityVisitor.from_ast(node)
        return visitor.functions[0].complexity if visitor.functions else None
    except Exception:
        return None


def call_site_line(call: ast.Call) -> int:
    """Line where the called name appears; for `a\\n.b()` that is the `.b` line."""
    if isinstance(call.func, ast.Attribute):
        return call.func.end_lineno or call.lineno
    return call.lineno


def extract_calls(body: list[ast.stmt]) -> list[dict[str, Any]]:
    """Calls executed in this scope, in source order. Unnamed callees (e.g. `f()()`) are skipped."""
    calls = []
    for node in iter_scope_nodes(body):
        if isinstance(node, ast.Call):
            parts = dotted_name(node.func)
            if parts:
                calls.append({"name": ".".join(parts), "parts": parts, "line": call_site_line(node)})
    calls.sort(key=lambda c: c["line"])
    return calls


def function_scopes(d: Definition) -> tuple[str, ...]:
    """This function and its enclosing functions, innermost first (class scopes are not visible)."""
    scopes = [d.qualname]
    for scope in reversed(d.parents):
        if scope.kind == "function":
            scopes.append(scope.qualname)
        else:
            break
    return tuple(scopes)


def build_function_finding(f: ParsedFile, d: Definition) -> Finding:
    node = d.node
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    start, end = node_range(node)
    return Finding(
        id=make_id("function", f.path, d.qualname, start),
        kind="function",
        name=node.name,
        file=f.path,
        start_line=start,
        end_line=end,
        details={
            "qualname": d.qualname,
            "module": f.module,
            "def_line": node.lineno,
            "is_async": isinstance(node, ast.AsyncFunctionDef),
            "is_method": d.enclosing_class is not None,
            "parent_class": d.enclosing_class,
            "parent_function": d.enclosing_function,
            "is_nested": d.enclosing_function is not None,
            "decorators": [unparse(x) for x in node.decorator_list],
            "params": extract_params(node.args),
            "return_annotation": unparse(node.returns),
            "size_lines": end - start + 1,
            "complexity": compute_complexity(node),
            "has_docstring": ast.get_docstring(node, clean=False) is not None,
            "calls": [],
            "callers": [],
        },
    )


def detect_functions(files: list[ParsedFile]) -> list[Finding]:
    """Every function and method in every file, without call resolution."""
    findings = []
    for f in files:
        for d in f.definitions:
            if isinstance(d.node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                findings.append(build_function_finding(f, d))
    return findings


def resolve_calls(files: list[ParsedFile], functions: list[Finding], index: SymbolIndex) -> None:
    """Fill `calls` (with resolved targets) and `callers` on each function finding in place.

    Calls at module level or in a class body appear as callers with `id: None` and the
    name `<module>`, so a function used only from `if __name__ == "__main__"` still has a caller.
    """
    by_id = {fn.id: fn for fn in functions}

    def record(caller: Finding | None, f: ParsedFile, call: dict[str, Any], target: str | None) -> None:
        if target is None or target not in by_id:
            return
        callers = by_id[target].details["callers"]
        entry = {
            "id": caller.id if caller else None,
            "name": caller.details["qualname"] if caller else "<module>",
            "file": f.path,
            "start_line": caller.start_line if caller else call["line"],
            "end_line": caller.end_line if caller else call["line"],
            "call_line": call["line"],
        }
        if entry not in callers:
            callers.append(entry)

    for f in files:
        for d in f.definitions:
            if not isinstance(d.node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            start, _ = node_range(d.node)
            fn = by_id[make_id("function", f.path, d.qualname, start)]
            calls = []
            for call in extract_calls(d.node.body):
                target = index.resolve_call(f.module, call["parts"], d.enclosing_class, function_scopes(d))
                calls.append({"name": call["name"], "line": call["line"], "target": target})
                record(fn, f, call, target)
            fn.details["calls"] = calls

        for call in extract_calls(f.tree.body):
            record(None, f, call, index.resolve_call(f.module, call["parts"]))

    for fn in functions:
        fn.details["callers"].sort(key=lambda c: (c["file"], c["call_line"]))
