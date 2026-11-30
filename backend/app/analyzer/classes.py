"""Classes with bases, methods, class and instance attributes, decorators, and dataclass usage."""

from __future__ import annotations

import ast
from typing import Any, Iterator

from app.analyzer.models import Finding, ParsedFile, make_id, node_range, unparse
from app.analyzer.scopes import Definition

DATACLASS_NAMES = {"dataclass", "dataclasses.dataclass"}


def is_dataclass_decorator(dec: ast.expr) -> bool:
    target = dec.func if isinstance(dec, ast.Call) else dec
    return unparse(target) in DATACLASS_NAMES


def _assigned_names(target: ast.expr) -> Iterator[ast.Name]:
    if isinstance(target, ast.Name):
        yield target
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            yield from _assigned_names(elt)
    elif isinstance(target, ast.Starred):
        yield from _assigned_names(target.value)


def _assigned_attributes(target: ast.expr, owner: str) -> Iterator[ast.Attribute]:
    """`self.x`, including inside tuple targets like `self.a, self.b = ...`."""
    if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == owner:
        yield target
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            yield from _assigned_attributes(elt, owner)
    elif isinstance(target, ast.Starred):
        yield from _assigned_attributes(target.value, owner)


def _targets(stmt: ast.AST) -> list[ast.expr]:
    if isinstance(stmt, ast.Assign):
        return list(stmt.targets)
    if isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
        return [stmt.target]
    return []


def class_attributes(node: ast.ClassDef) -> list[dict[str, Any]]:
    """Names assigned directly in the class body."""
    attrs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for stmt in node.body:
        annotation = unparse(stmt.annotation) if isinstance(stmt, ast.AnnAssign) else None
        for target in _targets(stmt):
            for name in _assigned_names(target):
                if name.id not in seen:
                    seen.add(name.id)
                    attrs.append({"name": name.id, "line": name.lineno, "annotation": annotation})
    return attrs


def _walk_method_body(body: list[ast.stmt]) -> Iterator[ast.AST]:
    """Nodes in a method body, not descending into nested functions or classes."""
    stack: list[ast.AST] = list(reversed(body))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def instance_attributes(node: ast.ClassDef) -> list[dict[str, Any]]:
    """Attributes assigned on the instance (`self.x = ...`) in any regular method; first assignment wins."""
    attrs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for method in node.body:
        if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        decorators = {unparse(d) for d in method.decorator_list}
        if decorators & {"staticmethod", "classmethod"}:
            continue
        positional = [*method.args.posonlyargs, *method.args.args]
        if not positional:
            continue
        owner = positional[0].arg
        found = []
        for stmt in _walk_method_body(method.body):
            for target in _targets(stmt):
                found.extend(_assigned_attributes(target, owner))
        for attr in sorted(found, key=lambda a: (a.lineno, a.col_offset)):
            if attr.attr not in seen:
                seen.add(attr.attr)
                attrs.append({"name": attr.attr, "line": attr.lineno, "method": method.name})
    attrs.sort(key=lambda a: a["line"])
    return attrs


def build_class_finding(f: ParsedFile, d: Definition) -> Finding:
    node = d.node
    assert isinstance(node, ast.ClassDef)
    start, end = node_range(node)
    methods = []
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            m_start, m_end = node_range(item)
            methods.append(
                {
                    "name": item.name,
                    "id": make_id("function", f.path, f"{d.qualname}.{item.name}", m_start),
                    "start_line": m_start,
                    "end_line": m_end,
                }
            )
    metaclass = next((unparse(k.value) for k in node.keywords if k.arg == "metaclass"), None)
    return Finding(
        id=make_id("class", f.path, d.qualname, start),
        kind="class",
        name=node.name,
        file=f.path,
        start_line=start,
        end_line=end,
        details={
            "qualname": d.qualname,
            "module": f.module,
            "def_line": node.lineno,
            "bases": [unparse(b) for b in node.bases],
            "metaclass": metaclass,
            "decorators": [unparse(x) for x in node.decorator_list],
            "is_dataclass": any(is_dataclass_decorator(x) for x in node.decorator_list),
            "has_docstring": ast.get_docstring(node, clean=False) is not None,
            "parent_class": d.enclosing_class,
            "parent_function": d.enclosing_function,
            "methods": methods,
            "class_attributes": class_attributes(node),
            "instance_attributes": instance_attributes(node),
            "size_lines": end - start + 1,
        },
    )


def detect_classes(files: list[ParsedFile]) -> list[Finding]:
    findings = []
    for f in files:
        for d in f.definitions:
            if isinstance(d.node, ast.ClassDef):
                findings.append(build_class_finding(f, d))
    return findings
