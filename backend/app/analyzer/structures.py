"""Data structures, each tied to the line where it is created and, when the code shows it,
the role it plays (stack, queue, cache, visited set, ...).

A structure is reported where it is bound to a name: `x = []`, `self.x = {}`, or a class
attribute. Bare literals passed straight to a call are not counted. Roles come only from how
that same name is used in the same scope (or from a clear name such as `cache`). When the
code does not show a role, the role is None.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass, field

from app.analyzer.context import AnalysisContext, concept_finding, stmt_range
from app.analyzer.models import Finding, ParsedFile, unparse

KIND = "structure"

CONSTRUCTORS = {
    "list": "list",
    "dict": "dict",
    "set": "set",
    "frozenset": "set",
    "tuple": "tuple",
    "collections.OrderedDict": "dict",
    "collections.deque": "deque",
    "collections.defaultdict": "defaultdict",
    "collections.Counter": "counter",
    "queue.Queue": "queue",
    "queue.SimpleQueue": "queue",
    "queue.LifoQueue": "queue",
    "queue.PriorityQueue": "queue",
    "asyncio.Queue": "queue",
    "asyncio.LifoQueue": "queue",
    "asyncio.PriorityQueue": "queue",
}
QUEUE_ROLES = {"Queue": "FIFO queue", "SimpleQueue": "FIFO queue", "LifoQueue": "stack", "PriorityQueue": "priority queue"}
LABELS = {
    "list": "list",
    "dict": "dictionary",
    "set": "set",
    "tuple": "tuple",
    "deque": "deque",
    "heap": "heap (a list kept in order by heapq)",
    "defaultdict": "defaultdict",
    "counter": "Counter",
    "queue": "queue",
    "adjacency_graph": "graph stored as an adjacency dictionary",
}
VISITED_HINTS = ("visited", "seen", "explored")
CACHE_HINTS = ("cache", "memo")
GRAPH_HINTS = ("graph", "adj", "neighbor", "neighbour", "edges")


# ---- bindings --------------------------------------------------------------------


@dataclass
class Binding:
    stmt: ast.stmt
    target: str  # source text of the target, e.g. "visited" or "self.cache"
    keys: tuple[str, ...]  # texts that refer to it within the region
    value: ast.expr
    region: ast.AST  # where uses are searched: function, class, or module
    owner: str | None  # qualname of the enclosing function or class

    @property
    def short(self) -> str:
        return self.target.rsplit(".", 1)[-1].lower()


def collect_bindings(f: ParsedFile) -> list[Binding]:
    out: list[Binding] = []

    def bind(stmt, t, value, func, cls, scope_q, self_name):
        if isinstance(t, ast.Name):
            if func is not None:
                out.append(Binding(stmt, t.id, (t.id,), value, func, scope_q))
            elif cls is not None:
                keys = (t.id, f"self.{t.id}", f"{cls.name}.{t.id}")
                out.append(Binding(stmt, t.id, keys, value, cls, scope_q))
            else:
                out.append(Binding(stmt, t.id, (t.id,), value, f.tree, None))
        elif (
            isinstance(t, ast.Attribute)
            and isinstance(t.value, ast.Name)
            and self_name is not None
            and t.value.id == self_name
            and cls is not None
        ):
            text = f"{self_name}.{t.attr}"
            out.append(Binding(stmt, text, (text,), value, cls, scope_q))

    def visit(node, func, cls, cls_q, scope_q, self_name):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                q = f"{scope_q}.{child.name}" if scope_q else child.name
                visit(child, None, child, q, q, None)
                continue
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = f"{scope_q}.{child.name}" if scope_q else child.name
                sn = self_name
                if func is None and cls is not None:  # a method directly in the class body
                    args = [*child.args.posonlyargs, *child.args.args]
                    static = any(unparse(d) == "staticmethod" for d in child.decorator_list)
                    sn = args[0].arg if args and not static else None
                visit(child, child, cls, cls_q, q, sn)
                continue
            if isinstance(child, (ast.Assign, ast.AnnAssign)) and child.value is not None:
                targets = child.targets if isinstance(child, ast.Assign) else [child.target]
                for t in targets:
                    bind(child, t, child.value, func, cls, scope_q, self_name)
            visit(child, func, cls, cls_q, scope_q, self_name)

    visit(f.tree, None, None, None, None, None)
    return out


def classify_value(ctx: AnalysisContext, module: str, value: ast.expr) -> tuple[str, str | None] | None:
    """(concept, constructor) for a value that creates a data structure, else None."""
    if isinstance(value, (ast.List, ast.ListComp)):
        return "list", None
    if isinstance(value, (ast.Dict, ast.DictComp)):
        return "dict", None
    if isinstance(value, (ast.Set, ast.SetComp)):
        return "set", None
    if isinstance(value, ast.Tuple):
        return "tuple", None
    if isinstance(value, ast.Call):
        canon = ctx.canonical(module, value.func)
        if canon in CONSTRUCTORS:
            return CONSTRUCTORS[canon], canon
    return None


# ---- usage ------------------------------------------------------------------------


@dataclass
class Usage:
    methods: dict[str, list[ast.Call]] = field(default_factory=dict)  # x.m(...)
    item_methods: set[str] = field(default_factory=set)  # x[k].m(...)
    membership: bool = False  # ... in x
    iter_items: bool = False  # for ... in x[k]
    heapq: bool = False  # heapq.f(x, ...)
    item_augassign: bool = False  # x[k] += ...
    get_increment: bool = False  # x[k] = x.get(k, 0) + ...

    def merge(self, other: "Usage") -> None:
        for name, calls in other.methods.items():
            self.methods.setdefault(name, []).extend(calls)
        self.item_methods |= other.item_methods
        self.membership |= other.membership
        self.iter_items |= other.iter_items
        self.heapq |= other.heapq
        self.item_augassign |= other.item_augassign
        self.get_increment |= other.get_increment


def build_usage(ctx: AnalysisContext, module: str, region: ast.AST) -> dict[str, Usage]:
    """How every expression in a region is used, keyed by its source text."""
    u: dict[str, Usage] = defaultdict(Usage)
    for n in ast.walk(region):
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Attribute):
                obj = n.func.value
                u[unparse(obj) or ""].methods.setdefault(n.func.attr, []).append(n)
                if isinstance(obj, ast.Subscript):
                    u[unparse(obj.value) or ""].item_methods.add(n.func.attr)
            canon = ctx.canonical(module, n.func)
            if canon and canon.startswith("heapq.") and n.args:
                u[unparse(n.args[0]) or ""].heapq = True
        elif isinstance(n, ast.Compare):
            for op, comp in zip(n.ops, n.comparators):
                if isinstance(op, (ast.In, ast.NotIn)):
                    u[unparse(comp) or ""].membership = True
        elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            if isinstance(n.iter, ast.Subscript):
                u[unparse(n.iter.value) or ""].iter_items = True
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Subscript):
            u[unparse(n.target.value) or ""].item_augassign = True
        elif (
            isinstance(n, ast.Assign)
            and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Subscript)
            and isinstance(n.value, ast.BinOp)
            and isinstance(n.value.op, ast.Add)
        ):
            key = unparse(n.targets[0].value)
            left = n.value.left
            if (
                isinstance(left, ast.Call)
                and isinstance(left.func, ast.Attribute)
                and left.func.attr == "get"
                and unparse(left.func.value) == key
            ):
                u[key or ""].get_increment = True
    return u


# ---- roles ------------------------------------------------------------------------


def _is_int(node: ast.AST, value: int) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return isinstance(node.operand, ast.Constant) and node.operand.value == -value
    return isinstance(node, ast.Constant) and node.value == value and not isinstance(node.value, bool)


def is_adjacency_literal(value: ast.expr) -> bool:
    """{'a': ['b', 'c'], 'b': ['c'], 'c': []}: a closed set of nodes.

    Keys are constants, every value is a list/set/tuple, and every element of every value is
    itself one of the keys (so `{0: {0}, 3: {1, 2, 3}}`, which names 1 and 2, is not a graph).
    """
    if not isinstance(value, ast.Dict) or len(value.keys) < 2 or None in value.keys:
        return False
    if not all(isinstance(k, ast.Constant) for k in value.keys):
        return False
    if not all(isinstance(v, (ast.List, ast.Set, ast.Tuple)) for v in value.values):
        return False
    keys = {k.value for k in value.keys}  # type: ignore[union-attr]
    elements = [e for v in value.values for e in v.elts]  # type: ignore[attr-defined]
    return bool(elements) and all(isinstance(e, ast.Constant) and e.value in keys for e in elements)


def infer_role(concept: str, constructor: str | None, b: Binding, u: Usage) -> tuple[str, str | None, str | None]:
    """Return (concept, role, reason). The concept can be refined (list -> heap, dict -> graph)."""
    name = b.short
    methods = u.methods

    if concept == "list":
        if u.heapq:
            return "heap", "priority queue", "it is passed to heapq functions"
        pops = methods.get("pop", [])
        if "append" in methods and pops:
            if any(c.args and _is_int(c.args[0], 0) for c in pops):
                return "list", "queue", "append() adds to the end and pop(0) takes from the front"
            if any(not c.args or _is_int(c.args[0], -1) for c in pops):
                return "list", "stack", "append() pushes and pop() takes the last item"
        return "list", None, None

    if concept == "deque":
        if "popleft" in methods:
            return "deque", "queue", "popleft() takes items from the front"
        if "pop" in methods and "append" in methods:
            return "deque", "stack", "append() pushes and pop() takes the last item"
        return "deque", None, None

    if concept == "set":
        if any(h in name for h in VISITED_HINTS) and (u.membership or "add" in methods):
            return "set", "visited set", f"it is named {b.target} and tracks items already handled"
        if u.membership and "add" in methods:
            return "set", "membership set", "items are added with add() and checked with in"
        return "set", None, None

    if concept in ("dict", "defaultdict"):
        if any(h in name for h in GRAPH_HINTS) and (u.item_methods & {"append", "add"} or u.iter_items):
            return "adjacency_graph", "adjacency list", f"{b.target} maps each node to its neighbours"

    if concept == "dict":
        if any(h in name for h in CACHE_HINTS):
            return "dict", "cache", f"it is named {b.target}"
        if u.item_augassign or u.get_increment:
            return "dict", "counter", "values are incremented per key"
        if u.item_methods & {"append", "add"}:
            return "dict", "grouping", "items are appended to a collection per key"
        return "dict", None, None

    if concept == "defaultdict":
        factory = unparse(b.value.args[0]) if isinstance(b.value, ast.Call) and b.value.args else None
        if factory == "int" or u.item_augassign:
            return "defaultdict", "counter", "values are incremented per key"
        if factory in ("list", "set") and u.item_methods & {"append", "add"}:
            return "defaultdict", "grouping", f"items are added to a {factory} per key"
        if factory in ("deque", "collections.deque") and "popleft" in u.item_methods:
            return "defaultdict", "queue per key", "each key holds a deque served first in, first out"
        return "defaultdict", None, None

    if concept == "counter":
        return "counter", "frequency count", "collections.Counter counts occurrences"

    if concept == "queue" and constructor:
        return "queue", QUEUE_ROLES.get(constructor.rsplit(".", 1)[-1]), f"created with {constructor}"

    return concept, None, None


# ---- detectors --------------------------------------------------------------------


def detect_bound_structures(ctx: AnalysisContext) -> list[Finding]:
    """Lists, dicts, sets, tuples, deques, heaps, defaultdicts, Counters, queues, and graphs."""
    out = []
    for f in ctx.files:
        usage_cache: dict[int, dict[str, Usage]] = {}
        for b in collect_bindings(f):
            if isinstance(b.value, ast.Dict) and is_adjacency_literal(b.value):
                concept, constructor = "adjacency_graph", None
                role, reason = "adjacency list", "each key maps to a list of other keys"
            else:
                classified = classify_value(ctx, f.module, b.value)
                if classified is None:
                    continue
                concept, constructor = classified
                if id(b.region) not in usage_cache:
                    usage_cache[id(b.region)] = build_usage(ctx, f.module, b.region)
                usage = Usage()
                for key in b.keys:
                    found = usage_cache[id(b.region)].get(key)
                    if found:
                        usage.merge(found)
                concept, role, reason = infer_role(concept, constructor, b, usage)
            start, end = stmt_range(b.stmt)
            evidence = f"{b.target} is a {LABELS[concept]}"
            if role and reason:
                evidence += f" used as {'an' if role[0] in 'aeiou' else 'a'} {role}: {reason}"
            out.append(
                concept_finding(
                    KIND, concept, f, start, end,
                    name=b.target, evidence=evidence + ".",
                    role=role, owner=b.owner, constructor=constructor,
                )
            )
    return out


COMPREHENSION_FORMS = {
    ast.ListComp: "list comprehension",
    ast.SetComp: "set comprehension",
    ast.DictComp: "dict comprehension",
    ast.GeneratorExp: "generator expression",
}


def detect_comprehensions(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f in ctx.files:
        for n in f.all_nodes():
            form = COMPREHENSION_FORMS.get(type(n))
            if form is None:
                continue
            start, end = stmt_range(n)
            out.append(
                concept_finding(
                    KIND, "comprehension", f, start, end,
                    name=form, evidence=f"A {form} builds its result in one expression.",
                    role=None, form=form,
                )
            )
    out.sort(key=lambda x: (x.file, x.start_line))
    return out


def _refers_to(annotation: ast.expr | None, class_name: str) -> bool:
    if annotation is None:
        return False
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        try:
            annotation = ast.parse(annotation.value, mode="eval").body
        except SyntaxError:
            return False
    return any(isinstance(n, ast.Name) and n.id == class_name for n in ast.walk(annotation))


def detect_recursive_classes(ctx: AnalysisContext) -> list[Finding]:
    """Classes whose instances point to other instances of the same class (trees, linked lists)."""
    out = []
    for f in ctx.files:
        for d in f.definitions:
            node = d.node
            if not isinstance(node, ast.ClassDef):
                continue
            cls = ctx.class_by_key[(f.module, d.qualname)]
            attrs = {a["name"] for a in cls.details["instance_attributes"]}
            lower = node.name.lower()
            # Only an instance of this class *stored on the object* counts; a method that merely
            # builds or accepts another instance (copy(), merge(other)) does not.
            def makes_self(v: ast.AST) -> bool:
                return isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == node.name

            self_ref = []
            for stmt in ast.walk(node):
                if isinstance(stmt, ast.AnnAssign) and _refers_to(stmt.annotation, node.name):
                    self_ref.append(unparse(stmt.target))
                elif isinstance(stmt, ast.Assign) and makes_self(stmt.value) and any(
                    isinstance(t, ast.Attribute) for t in stmt.targets
                ):
                    self_ref.append(unparse(stmt.targets[0]))
                elif (
                    isinstance(stmt, ast.Call)
                    and isinstance(stmt.func, ast.Attribute)
                    and stmt.func.attr in ("append", "add", "insert", "appendleft")
                    and isinstance(stmt.func.value, ast.Attribute)
                    and any(makes_self(a) for a in stmt.args)
                ):
                    self_ref.append(unparse(stmt.func.value))

            nodeish = "node" in lower or "tree" in lower or bool(self_ref)
            if {"left", "right"} <= attrs and nodeish:
                role, reason = "binary tree node", "it has left and right links"
            elif "next" in attrs and ("node" in lower or self_ref):
                role, reason = "linked list node", "it has a next link"
            elif "children" in attrs and ("node" in lower or "tree" in lower or self_ref):
                role, reason = "tree node", "it keeps a list of children"
            elif self_ref:
                role, reason = "recursive structure", f"it refers to {node.name} in {self_ref[0]}"
            else:
                continue
            out.append(
                concept_finding(
                    KIND, "recursive_class", f, cls.start_line, cls.end_line,
                    name=d.qualname,
                    evidence=f"{d.qualname} is a {role}: {reason}.",
                    role=role, class_id=cls.id,
                )
            )
    return out


DETECTORS = (detect_bound_structures, detect_comprehensions, detect_recursive_classes)


def detect_structures(ctx: AnalysisContext) -> list[Finding]:
    return [finding for detector in DETECTORS for finding in detector(ctx)]


