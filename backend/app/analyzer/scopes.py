"""Walk definitions (functions and classes) with their lexical scope.

Qualified names are dotted: `Outer.method`, `outer.inner`.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Iterator

DefNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef


@dataclass(frozen=True)
class Scope:
    kind: str  # "class" or "function"
    qualname: str


@dataclass(frozen=True)
class Definition:
    node: DefNode
    qualname: str
    parents: tuple[Scope, ...]  # outermost first

    @property
    def parent(self) -> Scope | None:
        return self.parents[-1] if self.parents else None

    @property
    def enclosing_class(self) -> str | None:
        """Qualname of the class this is directly defined in (methods), else None."""
        p = self.parent
        return p.qualname if p and p.kind == "class" else None

    @property
    def enclosing_function(self) -> str | None:
        """Qualname of the nearest enclosing function, else None."""
        for scope in reversed(self.parents):
            if scope.kind == "function":
                return scope.qualname
        return None


def walk_definitions(tree: ast.AST) -> Iterator[Definition]:
    """Yield every function and class definition in source order, with its scope chain."""

    def visit(node: ast.AST, parents: tuple[Scope, ...]) -> Iterator[Definition]:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                prefix = parents[-1].qualname + "." if parents else ""
                qualname = prefix + child.name
                yield Definition(child, qualname, parents)
                kind = "class" if isinstance(child, ast.ClassDef) else "function"
                yield from visit(child, parents + (Scope(kind, qualname),))
            else:
                yield from visit(child, parents)

    yield from visit(tree, ())


def iter_scope_nodes(body: list[ast.stmt]) -> Iterator[ast.AST]:
    """Yield nodes that execute in this scope.

    Nested function bodies run later in their own scope, so they are skipped, but their
    decorators and default values are evaluated here and are included. Class bodies run
    immediately, so their statements are included, except for their methods' bodies.
    """
    stack: list[ast.AST] = list(reversed(body))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            children: list[ast.AST] = [
                *node.decorator_list,
                *node.args.defaults,
                *[d for d in node.args.kw_defaults if d is not None],
            ]
        elif isinstance(node, ast.ClassDef):
            children = [*node.decorator_list, *node.bases, *node.keywords, *node.body]
        else:
            children = list(ast.iter_child_nodes(node))
        stack.extend(reversed(children))


def dotted_name(node: ast.AST) -> list[str] | None:
    """`a.b.c` -> ['a', 'b', 'c']; `super().m` -> ['super()', 'm']; anything else -> None."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "super"
        and parts
    ):
        parts.append("super()")
    else:
        return None
    return list(reversed(parts))
