"""Test 7: path and file handling.

File open / send / delete calls whose path comes from request data or a web route's parameters
with no path check in the function, and tar archive extraction without a member filter.

Python uses the AST (one step back through a variable). JavaScript / TypeScript and Java use
tree-sitter for request data used directly in a file call, and Java zip extraction ("zip slip").
"""

from __future__ import annotations

import ast
import re
from typing import Any

from app.analyzer.security.base import (
    JS_LANGUAGES, SecurityProject, SourceFile, TestInfo, assignments, call_name, import_aliases, kwarg, make_finding, names_in,
    span, ts_args, ts_calls, ts_function_of, ts_lines, ts_statement, ts_walk, value_before, walk_scope,
)
from app.analyzer.security.pyflow import checks_paths, input_params, route_functions, source_label

FILE_SINKS = {
    "open", "io.open", "codecs.open", "os.open", "os.remove", "os.unlink", "os.rmdir", "os.listdir", "shutil.rmtree",
    "shutil.copy", "shutil.copyfile", "shutil.move", "flask.send_file", "send_file", "fastapi.responses.FileResponse",
    "starlette.responses.FileResponse", "FileResponse", "pathlib.Path", "Path",
}
JS_FILE_CALLS = {"sendFile", "download", "readFile", "readFileSync", "createReadStream", "writeFile", "writeFileSync", "unlink",
                 "unlinkSync", "readdir", "readdirSync", "rm", "rmSync", "appendFile"}
JS_REQUEST = re.compile(r"\breq(uest)?\.(query|params|body|headers|cookies)\b")
TEXT = dict(
    cwe="CWE-22", owasp="A01",
    why="A path such as ../../etc/passwd or ..\\..\\secrets.env walks out of the intended folder, so a user can read, "
        "overwrite, or delete any file the server can reach.",
    fix="Take only a file name from the user (or an ID you look up), join it to a fixed folder, resolve it, and check the "
        "result is still inside that folder.",
    safe_example="base = Path(UPLOADS).resolve()\ntarget = (base / name).resolve()\nif not target.is_relative_to(base):\n    abort(400)",
)
TAR_TEXT = dict(
    cwe="CWE-22", owasp="A01",
    why="A tar archive can contain entries like ../../app/config.py or absolute paths, so extracting it can overwrite files "
        "outside the target folder (\"tar slip\").",
    fix="Pass filter=\"data\" (Python 3.12+) or check every member's resolved path before extracting it.",
    safe_example='with tarfile.open(path) as tar:\n    tar.extractall(dest, filter="data")',
)


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("python"):
        out += _python(project, f)
    for f in project.by_language("javascript", "typescript", "java"):
        out += _tree_sitter(f)
    return out


def _python(project: SecurityProject, f: SourceFile) -> list[dict[str, Any]]:
    tree = f.py()
    if tree is None:
        return []
    aliases = import_aliases(tree)
    routes = route_functions(project, f)
    uses_tar = "tarfile" in aliases.values() or "tarfile" in aliases
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = input_params(fn) if fn.lineno in routes else set()
        assigned = assignments(fn)
        validated = checks_paths(fn)
        for node in walk_scope(fn):
            if not isinstance(node, ast.Call):
                continue
            name = call_name(node, aliases)
            start, end = span(node)
            if name in FILE_SINKS and not validated:
                arg = node.args[0] if node.args else kwarg(node, "path") or kwarg(node, "file")
                if arg is None:
                    continue
                origin = _origin(arg, assigned, params, start)
                if origin:
                    what, confidence = origin
                    out.append(make_finding(
                        TEST, f, start, end, title=f"{name}() with a path from {what.split(' (')[0].replace('route parameter', 'a route parameter')}", severity="high", confidence=confidence,
                        explanation=f"The path given to {name}() on line {start} comes from {what}, and the function never checks that it stays inside an allowed folder.",
                        **TEXT,
                    ))
            elif uses_tar and isinstance(node.func, ast.Attribute) and node.func.attr in ("extractall", "extract") \
                    and kwarg(node, "filter") is None and kwarg(node, "members") is None and not checks_paths(fn):
                out.append(make_finding(
                    TEST, f, start, end, title="tar extraction without a filter", severity="high", confidence="medium",
                    explanation=f"{ast.unparse(node.func)}() on line {start} extracts a tar archive without a filter or member checks.",
                    **TAR_TEXT,
                ))
            elif name == "shutil.unpack_archive" and kwarg(node, "filter") is None and not checks_paths(fn):
                out.append(make_finding(
                    TEST, f, start, end, title="unpack_archive without a filter", severity="medium", confidence="low",
                    explanation=f"shutil.unpack_archive() on line {start} may extract tar files without checking member paths.",
                    **TAR_TEXT,
                ))
    return out


def _origin(arg: ast.AST, assigned, params: set[str], line: int) -> tuple[str, str] | None:
    """Where an untrusted path came from: request data (high confidence) or a route parameter (medium)."""
    label = source_label(arg)
    if label:
        return f"request data ({label})", "high"
    for name in names_in(arg):
        if name in params:
            return f"route parameter ({name})", "medium"
        found = value_before(assigned, name, line)
        if found:
            label = source_label(found[1])
            if label:
                return f"request data ({label}, assigned on line {found[0]})", "high"
            hit = names_in(found[1]) & params
            if hit:
                return f"route parameter ({sorted(hit)[0]}, assigned on line {found[0]})", "medium"
    return None


def _tree_sitter(f: SourceFile) -> list[dict[str, Any]]:
    out = []
    if f.language in JS_LANGUAGES:
        for call, callee in ts_calls(f):
            last = callee.rsplit(".", 1)[-1]
            args = ts_args(call)
            if last not in JS_FILE_CALLS or not args:
                continue
            if last == "sendFile" and len(args) > 1 and "root" in f.node_text(args[1]):
                continue  # Express resolves the name inside `root` and rejects ..
            fn = ts_function_of(call)
            body = f.node_text(fn) if fn is not None else ""
            if "basename" in body or ("startsWith" in body and ("resolve" in body or "normalize" in body)):
                continue
            arg = f.node_text(args[0])
            direct = JS_REQUEST.search(arg)
            via = None
            if not direct and fn is not None:
                for n in ts_walk(fn):
                    if n.type == "variable_declarator":
                        name, value = n.child_by_field_name("name"), n.child_by_field_name("value")
                        if name is not None and value is not None and JS_REQUEST.search(f.node_text(value)) \
                                and re.search(rf"\b{re.escape(f.node_text(name))}\b", arg):
                            via = n.start_point[0] + 1
            if direct or via:
                start, end = ts_lines(ts_statement(call))
                out.append(make_finding(
                    TEST, f, start, end, title=f"{last}() with a request-supplied path", severity="high", confidence="high" if direct else "medium",
                    explanation=f"The path given to {callee}() on line {start} comes from the request"
                                + (f" (assigned on line {via})" if via else "") + " and is not checked.",
                    **{**TEXT, "safe_example": "const file = path.basename(req.params.name);\nres.sendFile(file, { root: UPLOADS });"},
                ))
    elif f.language == "java":
        root = f.ts()
        if root is None:
            return out
        for n in ts_walk(root):
            if n.type != "object_creation_expression":
                continue
            kind = f.node_text(n.child_by_field_name("type")) if n.child_by_field_name("type") is not None else ""
            if kind not in ("File", "FileInputStream", "FileOutputStream"):
                continue
            args_text = ", ".join(f.node_text(a) for a in ts_args(n))
            method = ts_function_of(n)
            body = f.node_text(method) if method is not None else ""
            start, end = ts_lines(ts_statement(n))
            if "getParameter(" in args_text and "normalize" not in body:
                out.append(make_finding(TEST, f, start, end, title=f"new {kind}() with a request parameter", severity="high", confidence="high",
                                        explanation=f"new {kind}() on line {start} uses a request parameter as the path.",
                                        **{**TEXT, "safe_example": "Path target = base.resolve(name).normalize();\nif (!target.startsWith(base)) throw new SecurityException();"}))
            elif "getName()" in args_text and "ZipEntry" in body and not ("normalize" in body and "startsWith" in body):
                out.append(make_finding(TEST, f, start, end, title="Zip entry name used as a path", severity="high", confidence="medium",
                                        explanation=f"Line {start} builds a file path from a zip entry's name without checking it stays in the target folder (\"zip slip\").",
                                        **{**TEXT, "safe_example": "Path target = dest.resolve(entry.getName()).normalize();\nif (!target.startsWith(dest)) throw new IOException(\"Bad entry\");"}))
    return out


TEST = TestInfo(
    id="path_handling",
    name="Path and file handling",
    checks="File open, send, and delete calls with paths from request data or route parameters and no path check; tar extraction without a filter; Java zip slip.",
    languages="Python (AST); JavaScript, TypeScript, Java (tree-sitter)",
    run=run,
)
