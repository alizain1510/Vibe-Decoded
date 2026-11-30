"""Code health checks. Each issue has a severity, exact lines, a plain explanation, and a fix.

Checks: hardcoded secrets, bare except, high complexity, long functions, unused functions,
unused imports, duplicated function bodies, and file or network calls with no error handling.
Every check is conservative: when the code could be correct for a reason static analysis
cannot see (dynamic calls, re-exports, decorators), no issue is reported.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import re
from collections import defaultdict
from typing import Any, Iterator

from app.analyzer.context import AnalysisContext, concept_finding, stmt_range
from app.analyzer.models import Finding, ParsedFile, node_range, unparse

KIND = "health"
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}

COMPLEXITY_LIMIT = 10
LENGTH_LIMIT = 60

SECRET_NAME = re.compile(
    r"(api[_-]?key|apikey|secret|passw(?:or)?d|pwd|token|private[_-]?key|access[_-]?key|auth[_-]?key|credential)",
    re.IGNORECASE,
)
NOT_A_SECRET_NAME = re.compile(
    r"(_url|_uri|_path|_file|_dir|_name|_header|_field|_length|_len|_prefix|_env|_var|_type|_id_field)$", re.IGNORECASE
)
SECRET_VALUE = re.compile(
    r"(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xox[baprs]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
FILE_CALLS = {"open", "io.open", "codecs.open"}
NETWORK_PREFIXES = ("requests.", "httpx.", "aiohttp.", "urllib.request.urlopen", "socket.create_connection",
                    "http.client.HTTPConnection", "http.client.HTTPSConnection", "smtplib.SMTP", "ftplib.FTP")


def issue(f: ParsedFile, check: str, severity: str, start: int, end: int, name: str,
          title: str, explanation: str, fix: str, **details: Any) -> Finding:
    return concept_finding(
        KIND, check, f, start, end, name=name, evidence=explanation,
        severity=severity, title=title, explanation=explanation, fix=fix, **details,
    )


def _functions(ctx: AnalysisContext) -> Iterator[tuple[ParsedFile, Any, Finding]]:
    for f in ctx.files:
        for d in f.definitions:
            if isinstance(d.node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn = ctx.function_for(f, d.qualname, node_range(d.node)[0])
                if fn:
                    yield f, d, fn


# ---- secrets ----------------------------------------------------------------------


def _looks_secret(name: str, value: ast.AST) -> bool:
    if not (isinstance(value, ast.Constant) and isinstance(value.value, str)):
        return False
    text = value.value
    if SECRET_VALUE.search(text):
        return True
    if not SECRET_NAME.search(name) or NOT_A_SECRET_NAME.search(name):
        return False
    return len(text) >= 8 and " " not in text and not text.startswith(("http://", "https://", "/", "${", "{{"))


def detect_hardcoded_secrets(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f in ctx.files:
        seen: set[int] = set()

        def report(node: ast.AST, name: str) -> None:
            start, end = stmt_range(node)
            if start in seen:
                return
            seen.add(start)
            out.append(issue(
                f, "hardcoded_secret", "high", start, end, name=name, title="Hardcoded secret",
                explanation=f"{name} holds a key or password written directly in the code. "
                "Anyone who can read the file, or the repository history, can use it.",
                fix="Read it from an environment variable (for example os.environ[\"" + name.upper().split(".")[-1]
                + "\"]), rotate the exposed value, and remove it from the repository history.",
            ))

        for n in f.all_nodes():
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                for t in targets:
                    name = unparse(t) or ""
                    if isinstance(t, (ast.Name, ast.Attribute)) and _looks_secret(name, n.value):
                        report(n, name)
            elif isinstance(n, ast.Call):
                for k in n.keywords:
                    if k.arg and _looks_secret(k.arg, k.value):
                        report(n, k.arg)
            elif isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(k, ast.Constant) and isinstance(k.value, str) and _looks_secret(k.value, v):
                        report(v, k.value)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and SECRET_VALUE.search(n.value):
                report(n, "A string")
    return sorted(out, key=lambda x: (x.file, x.start_line))


# ---- error handling ------------------------------------------------------------------


def detect_bare_except(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f in ctx.files:
        for n in f.all_nodes():
            if isinstance(n, ast.ExceptHandler) and n.type is None:
                start, end = stmt_range(n)
                owner = ctx.owner_at(f, start)
                out.append(issue(
                    f, "bare_except", "medium", start, end, name=f"bare except in {owner}" if owner else "bare except",
                    title="Bare except",
                    explanation="This catches every error, including typing mistakes and Ctrl+C, "
                    "and hides the real cause of a failure.",
                    fix="Catch only the errors you expect, for example except (OSError, ValueError) as err:, "
                    "and log or re-raise them.",
                    owner=owner,
                ))
    return sorted(out, key=lambda x: (x.file, x.start_line))


def _parents(tree: ast.AST) -> dict[int, ast.AST]:
    parents: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[id(child)] = node
    return parents


def _inside_try(node: ast.AST, parents: dict[int, ast.AST]) -> bool:
    """Is the node in the body of a try that has except handlers, within the same function?"""
    child, parent = node, parents.get(id(node))
    while parent is not None and not isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        if isinstance(parent, ast.Try) and parent.handlers and any(child is s for s in parent.body):
            return True
        child, parent = parent, parents.get(id(parent))
    return False


def detect_missing_error_handling(ctx: AnalysisContext) -> list[Finding]:
    """open() and network calls with no try/except around them in the same function."""
    out = []
    for f in ctx.files:
        parents = _parents(f.tree)
        for n in f.all_nodes():
            if not isinstance(n, ast.Call):
                continue
            canon = ctx.canonical(f.module, n.func) or ""
            network = canon.startswith(NETWORK_PREFIXES)
            if canon not in FILE_CALLS and not network:
                continue
            if _inside_try(n, parents):
                continue
            # Point at the statement that makes the call (for `with open(...)`, the with line).
            stmt: ast.AST | None = n
            while stmt is not None and not isinstance(stmt, ast.stmt):
                stmt = parents.get(id(stmt))
            start = end = (stmt or n).lineno
            owner = ctx.owner_at(f, start)
            what = "network call" if network else "file access"
            out.append(issue(
                f, "missing_error_handling", "medium" if network else "low", start, end,
                name=f"{canon}() in {owner}" if owner else f"{canon}()",
                title=f"No error handling around {what}",
                explanation=(
                    f"{canon}() can fail when the server is slow or unreachable, and nothing here catches that error."
                    if network else
                    f"{canon}() raises an error if the file is missing or cannot be read, and nothing in "
                    f"{owner or 'this module'} catches it."
                ),
                fix=("Wrap the call in try/except for the network errors you expect and set a timeout."
                     if network else
                     "Wrap it in try/except OSError (or FileNotFoundError) and tell the user what went wrong, "
                     "or document that callers must handle it."),
                owner=owner, call=canon,
            ))
    return sorted(out, key=lambda x: (x.file, x.start_line))


# ---- size and complexity -------------------------------------------------------------


def detect_complexity(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f, d, fn in _functions(ctx):
        c = fn.details.get("complexity")
        if c is not None and c > COMPLEXITY_LIMIT:
            out.append(issue(
                f, "high_complexity", "high" if c > 2 * COMPLEXITY_LIMIT else "medium", fn.start_line, fn.end_line,
                name=d.qualname, title="Function is too complex",
                explanation=f"{d.qualname} has a cyclomatic complexity of {c} (the limit used here is "
                f"{COMPLEXITY_LIMIT}). Every extra branch is another path to test and to explain.",
                fix="Split independent checks into small helper functions, or replace long if/elif chains "
                "with a dictionary of handlers.",
                function_id=fn.id, complexity=c,
            ))
    return out


def detect_long_functions(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f, d, fn in _functions(ctx):
        size = fn.details["size_lines"]
        if size > LENGTH_LIMIT:
            out.append(issue(
                f, "long_function", "medium" if size > 2 * LENGTH_LIMIT else "low", fn.start_line, fn.end_line,
                name=d.qualname, title="Function is too long",
                explanation=f"{d.qualname} is {size} lines long (the limit used here is {LENGTH_LIMIT}). "
                "Long functions usually do several jobs at once.",
                fix="Move each separate step into its own well-named function.",
                function_id=fn.id, size_lines=size,
            ))
    return out


# ---- unused code --------------------------------------------------------------------


def _referenced_names(ctx: AnalysisContext) -> set[str]:
    names: set[str] = set()
    for f in ctx.files:
        for n in f.all_nodes():
            if isinstance(n, ast.Name):
                names.add(n.id)
            elif isinstance(n, ast.Attribute):
                names.add(n.attr)
            elif isinstance(n, ast.ImportFrom):
                names.update(a.name for a in n.names)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier():
                names.add(n.value)  # __all__ entries, getattr(obj, "name"), string references
    return names


def detect_unused_functions(ctx: AnalysisContext) -> list[Finding]:
    """Top-level functions that nothing in the project calls or refers to by name."""
    referenced = _referenced_names(ctx)
    out = []
    for f, d, fn in _functions(ctx):
        det = fn.details
        name = d.node.name
        if det["is_method"] or det["is_nested"] or det["decorators"] or det["callers"]:
            continue
        if name.startswith("__") or name in ("main",) or name.startswith("test") or name in referenced:
            continue
        if f.path.split("/")[-1].startswith("test_") or f.path.split("/")[-1] == "conftest.py":
            continue
        out.append(issue(
            f, "unused_function", "low", fn.start_line, fn.end_line, name=d.qualname, title="Unused function",
            explanation=f"Nothing in this project calls {d.qualname} or refers to it by name.",
            fix="Delete it if it is left over, or call it where it was meant to be used. "
            "If other projects import it, note that in a docstring.",
            function_id=fn.id,
        ))
    return out


def _module_level_imports(tree: ast.Module) -> Iterator[ast.Import | ast.ImportFrom]:
    stack: list[ast.stmt] = list(tree.body)
    while stack:
        stmt = stack.pop(0)
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            yield stmt
        elif isinstance(stmt, (ast.If, ast.Try)):
            stack.extend(stmt.body)
            stack.extend(getattr(stmt, "orelse", []))
            for h in getattr(stmt, "handlers", []):
                stack.extend(h.body)


def detect_unused_imports(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f in ctx.files:
        if f.is_package:  # __init__.py imports are usually re-exports
            continue
        used: set[str] = set()
        annotations: list[ast.AST] = []
        for n in f.all_nodes():
            if isinstance(n, ast.Name):
                used.add(n.id)
            elif isinstance(n, ast.AnnAssign):
                annotations.append(n.annotation)
            elif isinstance(n, ast.arg) and n.annotation is not None:
                annotations.append(n.annotation)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.returns is not None:
                annotations.append(n.returns)
            elif (
                isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "__all__" for t in n.targets)
                and isinstance(n.value, (ast.List, ast.Tuple))
            ):
                used.update(e.value for e in n.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str))
        # Names inside string annotations such as "Optional['Node']" count as used.
        for a in annotations:
            for c in ast.walk(a):
                if isinstance(c, ast.Constant) and isinstance(c.value, str):
                    used.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", c.value))
        for stmt in _module_level_imports(f.tree):
            if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
                continue
            unused = []
            for a in stmt.names:
                if a.name == "*":
                    continue
                bound = a.asname or (a.name.split(".")[0] if isinstance(stmt, ast.Import) else a.name)
                if bound not in used:
                    unused.append(bound)
            if not unused:
                continue
            start, end = stmt_range(stmt)
            names = ", ".join(unused)
            out.append(issue(
                f, "unused_import", "low", start, end, name=names, title="Unused import",
                explanation=f"{names} {'is' if len(unused) == 1 else 'are'} imported but never used in {f.path}.",
                fix="Remove the import. It makes the file look like it depends on something it does not use.",
                names=unused,
            ))
    return out


# ---- duplicates ---------------------------------------------------------------------


class _Normalize(ast.NodeTransformer):
    """Rename parameters and local variables to placeholders, in order of first appearance."""

    def __init__(self, local_names: set[str]):
        self.local_names = local_names
        self.mapping: dict[str, str] = {}

    def _rename(self, name: str) -> str:
        if name not in self.local_names:
            return name
        return self.mapping.setdefault(name, f"v{len(self.mapping)}")

    def visit_Name(self, node: ast.Name) -> ast.Name:
        node.id = self._rename(node.id)
        return node

    def visit_arg(self, node: ast.arg) -> ast.arg:
        node.arg = self._rename(node.arg)
        node.annotation = None
        return node


def body_fingerprint(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """Hash of the normalized body, or None for bodies too small to matter."""
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        body = body[1:]  # docstrings do not count
    if len(body) < 3 and sum(1 for _ in ast.walk(ast.Module(body=body, type_ignores=[]))) < 25:
        return None
    args = copy.deepcopy(node.args)
    locals_ = {a.arg for a in ast.walk(args) if isinstance(a, ast.arg)}
    for n in ast.walk(ast.Module(body=body, type_ignores=[])):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            locals_.add(n.id)
    normalizer = _Normalize(locals_)
    shape = ast.Module(body=[normalizer.visit(args)] + [normalizer.visit(copy.deepcopy(s)) for s in body], type_ignores=[])
    return hashlib.sha1(ast.dump(shape, annotate_fields=False, include_attributes=False).encode()).hexdigest()


def detect_duplicate_bodies(ctx: AnalysisContext) -> list[Finding]:
    groups: dict[str, list[tuple[ParsedFile, Finding]]] = defaultdict(list)
    for f, d, fn in _functions(ctx):
        fp = body_fingerprint(d.node)
        if fp:
            groups[fp].append((f, fn))
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda m: (m[1].file, m[1].start_line))
        first_f, first = members[0]
        for f, fn in members[1:]:
            q, fq = fn.details["qualname"], first.details["qualname"]
            out.append(issue(
                f, "duplicate_body", "medium", fn.start_line, fn.end_line, name=q, title="Duplicated function body",
                explanation=f"{q} does exactly the same thing as {fq}, only with different names. "
                "A fix made in one copy will be missing from the other.",
                fix=f"Keep {fq}, delete {q}, and call {fq} wherever {q} was used.",
                function_id=fn.id,
                related=[{"name": fq, "id": first.id, "file": first.file,
                          "start_line": first.start_line, "end_line": first.end_line}],
            ))
    return sorted(out, key=lambda x: (x.file, x.start_line))


DETECTORS = (
    detect_hardcoded_secrets,
    detect_bare_except,
    detect_complexity,
    detect_duplicate_bodies,
    detect_long_functions,
    detect_missing_error_handling,
    detect_unused_functions,
    detect_unused_imports,
)


def detect_health(ctx: AnalysisContext) -> list[Finding]:
    found = [finding for detector in DETECTORS for finding in detector(ctx)]
    found.sort(key=lambda x: (SEVERITY_ORDER[x.details["severity"]], x.file, x.start_line))
    return found
