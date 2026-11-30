"""Algorithms and patterns: recursion, memoization, sorting, searching, generators,
decorators, context managers, and async/await. Each finding points at the exact lines.
"""

from __future__ import annotations

import ast
from typing import Iterator

from app.analyzer.context import AnalysisContext, concept_finding, stmt_range
from app.analyzer.models import Finding, ParsedFile, make_id, node_range, unparse
from app.analyzer.scopes import Definition, dotted_name, iter_scope_nodes

KIND = "algorithm"
MEMO_DECORATORS = {"functools.lru_cache", "functools.cache"}
CACHE_HINTS = ("cache", "memo")
BISECT_FUNCS = {"bisect.bisect", "bisect.bisect_left", "bisect.bisect_right",
                "bisect.insort", "bisect.insort_left", "bisect.insort_right"}
CONTEXTMANAGER_DECORATORS = {"contextlib.contextmanager", "contextlib.asynccontextmanager"}


def _functions(ctx: AnalysisContext) -> Iterator[tuple[ParsedFile, Definition, Finding]]:
    for f in ctx.files:
        for d in f.definitions:
            if isinstance(d.node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn = ctx.function_for(f, d.qualname, node_range(d.node)[0])
                if fn is not None:
                    yield f, d, fn


def _decorator_canonical(ctx: AnalysisContext, module: str, dec: ast.expr) -> str | None:
    return ctx.canonical(module, dec.func if isinstance(dec, ast.Call) else dec)


def _short(text: str | None, limit: int = 60) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 3] + "..."


def detect_recursion(ctx: AnalysisContext) -> list[Finding]:
    """A function that calls itself directly."""
    out = []
    for f, d, fn in _functions(ctx):
        lines = sorted({c["line"] for c in fn.details["calls"] if c["target"] == fn.id})
        if lines:
            where = ", ".join(str(n) for n in lines)
            out.append(
                concept_finding(
                    KIND, "recursion", f, fn.start_line, fn.end_line,
                    name=d.qualname,
                    evidence=f"{d.qualname} calls itself on line{'s' if len(lines) > 1 else ''} {where}.",
                    function_id=fn.id, call_lines=lines,
                )
            )
    return out


def detect_memoization(ctx: AnalysisContext) -> list[Finding]:
    """functools caching decorators, or a dict cache checked before computing and filled after."""
    out = []
    for f, d, fn in _functions(ctx):
        node = d.node
        decorated = [dec for dec in node.decorator_list if _decorator_canonical(ctx, f.module, dec) in MEMO_DECORATORS]
        if decorated:
            out.append(
                concept_finding(
                    KIND, "memoization", f, fn.start_line, fn.end_line,
                    name=d.qualname,
                    evidence=f"{d.qualname} caches its results with @{unparse(decorated[0])}.",
                    function_id=fn.id, technique=unparse(decorated[0]), cache=None,
                )
            )
            continue

        checks: dict[str, int] = {}
        stores: dict[str, int] = {}
        local_names: set[str] = set()
        for n in iter_scope_nodes(node.body):
            if isinstance(n, ast.Compare):
                for op, comp in zip(n.ops, n.comparators):
                    if isinstance(op, (ast.In, ast.NotIn)):
                        checks.setdefault(unparse(comp) or "", n.lineno)
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get":
                checks.setdefault(unparse(n.func.value) or "", n.lineno)
            elif isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Subscript):
                        stores.setdefault(unparse(t.value) or "", n.lineno)
                    elif isinstance(t, ast.Name):
                        local_names.add(t.id)
        recursive = any(c["target"] == fn.id for c in fn.details["calls"])
        for cache in sorted(set(checks) & set(stores)):
            if not cache or cache in local_names:
                continue  # a dict built inside the call is not a cache
            hinted = any(h in cache.rsplit(".", 1)[-1].lower() for h in CACHE_HINTS)
            if not (hinted or recursive):
                continue
            out.append(
                concept_finding(
                    KIND, "memoization", f, fn.start_line, fn.end_line,
                    name=d.qualname,
                    evidence=f"{d.qualname} checks {cache} on line {checks[cache]} before computing "
                    f"and stores the result on line {stores[cache]}.",
                    function_id=fn.id, technique="dictionary cache", cache=cache,
                    check_line=checks[cache], store_line=stores[cache],
                )
            )
            break
    return out


def detect_sorting(ctx: AnalysisContext) -> list[Finding]:
    """Calls to sorted() and list.sort()."""
    out = []
    for f in ctx.files:
        for n in f.all_nodes():
            if not isinstance(n, ast.Call):
                continue
            if ctx.canonical(f.module, n.func) == "sorted":
                method = "sorted()"
            elif (
                isinstance(n.func, ast.Attribute)
                and n.func.attr == "sort"
                and not (isinstance(n.func.value, ast.Name) and n.func.value.id in ("self", "cls"))
            ):
                method = ".sort()"
            else:
                continue
            kw = {k.arg: unparse(k.value) for k in n.keywords if k.arg}
            start, end = stmt_range(n)
            extra = f" by {kw['key']}" if "key" in kw else ""
            if kw.get("reverse") == "True":
                extra += " in reverse order"
            out.append(
                concept_finding(
                    KIND, "sorting", f, start, end,
                    name=_short(unparse(n)),
                    evidence=f"{_short(unparse(n))} sorts with {method}{extra}.",
                    method=method, key=kw.get("key"), reverse=kw.get("reverse") == "True",
                    owner=ctx.owner_at(f, start),
                )
            )
    out.sort(key=lambda x: (x.file, x.start_line))
    return out


def _is_midpoint(v: ast.AST) -> bool:
    """(lo + hi) // 2, (lo + hi) >> 1, or lo + (hi - lo) // 2."""
    if not isinstance(v, ast.BinOp):
        return False
    if isinstance(v.op, ast.FloorDiv) and isinstance(v.right, ast.Constant) and v.right.value == 2:
        return isinstance(v.left, ast.BinOp) and isinstance(v.left.op, ast.Add)
    if isinstance(v.op, ast.RShift) and isinstance(v.right, ast.Constant) and v.right.value == 1:
        return isinstance(v.left, ast.BinOp) and isinstance(v.left.op, ast.Add)
    if isinstance(v.op, ast.Add) and isinstance(v.right, ast.BinOp) and isinstance(v.right.op, ast.FloorDiv):
        inner = v.right
        return isinstance(inner.left, ast.BinOp) and isinstance(inner.left.op, ast.Sub) and (
            isinstance(inner.right, ast.Constant) and inner.right.value == 2
        )
    return False


def detect_searching(ctx: AnalysisContext) -> list[Finding]:
    """bisect calls and hand-written binary search loops."""
    out = []
    for f in ctx.files:
        for n in f.all_nodes():
            if isinstance(n, ast.Call) and ctx.canonical(f.module, n.func) in BISECT_FUNCS:
                start, end = stmt_range(n)
                out.append(
                    concept_finding(
                        KIND, "searching", f, start, end,
                        name=_short(unparse(n)),
                        evidence=f"{_short(unparse(n))} runs a binary search with the bisect module.",
                        technique="binary search (bisect)", owner=ctx.owner_at(f, start),
                    )
                )
            elif isinstance(n, ast.While):
                mids = [
                    a for a in ast.walk(n)
                    if isinstance(a, ast.Assign) and _is_midpoint(a.value)
                ]
                if mids:
                    start, end = stmt_range(n)
                    owner = ctx.owner_at(f, start)
                    out.append(
                        concept_finding(
                            KIND, "searching", f, start, end,
                            name=f"binary search in {owner}" if owner else "binary search",
                            evidence=f"The loop halves the search range each pass "
                            f"(midpoint on line {mids[0].lineno}).",
                            technique="binary search (loop)", owner=owner, mid_line=mids[0].lineno,
                        )
                    )
    out.sort(key=lambda x: (x.file, x.start_line))
    return out


def detect_generators(ctx: AnalysisContext) -> list[Finding]:
    """Functions that yield values one at a time."""
    out = []
    for f, d, fn in _functions(ctx):
        lines = sorted({n.lineno for n in iter_scope_nodes(d.node.body) if isinstance(n, (ast.Yield, ast.YieldFrom))})
        if lines:
            out.append(
                concept_finding(
                    KIND, "generator", f, fn.start_line, fn.end_line,
                    name=d.qualname,
                    evidence=f"{d.qualname} is a generator: it yields on line{'s' if len(lines) > 1 else ''} "
                    + ", ".join(str(x) for x in lines) + ".",
                    function_id=fn.id, yield_lines=lines,
                )
            )
    return out


def _defines_decorator(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """def deco(func): def wrapper(...): ... func(...) ...; return wrapper"""
    params = [*node.args.posonlyargs, *node.args.args]
    if not params:
        return False
    wrapped = params[0].arg
    returned = {
        n.value.id for n in iter_scope_nodes(node.body)
        if isinstance(n, ast.Return) and isinstance(n.value, ast.Name)
    }
    for inner in node.body:
        if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef)) and inner.name in returned:
            calls_wrapped = any(
                isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == wrapped
                for c in ast.walk(inner)
            )
            if calls_wrapped:
                return True
    return False


def detect_decorators(ctx: AnalysisContext) -> list[Finding]:
    """Decorators applied to functions and classes, and functions written as decorators."""
    out = []
    for f in ctx.files:
        for d in f.definitions:
            start, _ = node_range(d.node)
            kind = "class" if isinstance(d.node, ast.ClassDef) else "function"
            decorated = ctx.by_id.get(make_id(kind, f.path, d.qualname, start))
            for dec in d.node.decorator_list:
                parts = dotted_name(dec.func if isinstance(dec, ast.Call) else dec)
                resolved = ctx.index.resolve_call(f.module, parts) if parts else None
                s, e = stmt_range(dec)
                out.append(
                    concept_finding(
                        KIND, "decorator", f, s, e,
                        name=f"@{unparse(dec)}",
                        evidence=f"@{_short(unparse(dec))} wraps {d.qualname}.",
                        form="applied", decorated=d.qualname,
                        decorated_id=decorated.id if decorated else None,
                        decorator_id=resolved,
                    )
                )
            if kind == "function" and _defines_decorator(d.node):  # type: ignore[arg-type]
                fn = ctx.function_for(f, d.qualname, start)
                if fn:
                    out.append(
                        concept_finding(
                            KIND, "decorator", f, fn.start_line, fn.end_line,
                            name=d.qualname,
                            evidence=f"{d.qualname} is a decorator: it returns a wrapper "
                            f"that calls the function it receives.",
                            form="defined", function_id=fn.id,
                        )
                    )
    out.sort(key=lambda x: (x.file, x.start_line))
    return out


def detect_context_managers(ctx: AnalysisContext) -> list[Finding]:
    """with-statements, and classes or functions that define context managers."""
    out = []
    for f in ctx.files:
        for n in f.all_nodes():
            if isinstance(n, (ast.With, ast.AsyncWith)):
                start, end = stmt_range(n)
                exprs = [unparse(i.context_expr) for i in n.items]
                label = "async with" if isinstance(n, ast.AsyncWith) else "with"
                out.append(
                    concept_finding(
                        KIND, "context_manager", f, start, end,
                        name=f"{label} {_short(exprs[0])}",
                        evidence=f"{label} {_short(exprs[0])} sets up a resource and releases it "
                        f"when the block on lines {start}-{end} ends.",
                        form="used", expressions=exprs, is_async=isinstance(n, ast.AsyncWith),
                        owner=ctx.owner_at(f, start),
                    )
                )
        for d in f.definitions:
            start, end = node_range(d.node)
            if isinstance(d.node, ast.ClassDef):
                names = {m.name for m in d.node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
                if {"__enter__", "__exit__"} <= names or {"__aenter__", "__aexit__"} <= names:
                    out.append(
                        concept_finding(
                            KIND, "context_manager", f, start, end, name=d.qualname,
                            evidence=f"{d.qualname} defines __enter__ and __exit__, so it works in a with-statement.",
                            form="defined",
                        )
                    )
            elif any(_decorator_canonical(ctx, f.module, dec) in CONTEXTMANAGER_DECORATORS for dec in d.node.decorator_list):
                out.append(
                    concept_finding(
                        KIND, "context_manager", f, start, end, name=d.qualname,
                        evidence=f"{d.qualname} is turned into a context manager by @contextmanager.",
                        form="defined",
                    )
                )
    out.sort(key=lambda x: (x.file, x.start_line))
    return out


def detect_async(ctx: AnalysisContext) -> list[Finding]:
    """async def functions with the lines where they await."""
    out = []
    for f, d, fn in _functions(ctx):
        if not isinstance(d.node, ast.AsyncFunctionDef):
            continue
        nodes = list(iter_scope_nodes(d.node.body))
        awaits = sorted({n.lineno for n in nodes if isinstance(n, ast.Await)})
        async_for = sorted({n.lineno for n in nodes if isinstance(n, ast.AsyncFor)})
        async_with = sorted({n.lineno for n in nodes if isinstance(n, ast.AsyncWith)})
        text = f"{d.qualname} is a coroutine (async def)"
        if awaits:
            text += " that awaits on line" + ("s " if len(awaits) > 1 else " ") + ", ".join(str(x) for x in awaits)
        out.append(
            concept_finding(
                KIND, "async", f, fn.start_line, fn.end_line, name=d.qualname,
                evidence=text + ".", function_id=fn.id,
                await_lines=awaits, async_for_lines=async_for, async_with_lines=async_with,
            )
        )
    return out


DETECTORS = (
    detect_recursion,
    detect_memoization,
    detect_sorting,
    detect_searching,
    detect_generators,
    detect_decorators,
    detect_context_managers,
    detect_async,
)


def detect_algorithms(ctx: AnalysisContext) -> list[Finding]:
    return [finding for detector in DETECTORS for finding in detector(ctx)]
