"""Where untrusted input comes from in Python, and what cleans it (used by the path and taint tests).

Sources: Flask / Django / FastAPI request data (args, form, json, files, headers, cookies, body),
input(), sys.argv, and the parameters of a web route handler. Sanitizers: conversions and escaping
functions that make a value safe for the usual sinks.
"""

from __future__ import annotations

import ast
from typing import Any

from app.analyzer.security.base import SecurityProject, SourceFile, call_name, dotted

REQUEST_ATTRS = {
    "args", "form", "values", "json", "data", "files", "headers", "cookies", "get_json", "get_data", "query_params",
    "path_params", "GET", "POST", "FILES", "META", "body", "query", "params", "stream", "path_info",
}
SANITIZERS = {
    "int", "float", "bool", "uuid.UUID", "UUID", "shlex.quote", "os.path.basename", "werkzeug.utils.secure_filename",
    "secure_filename", "html.escape", "markupsafe.escape", "escape", "bleach.clean", "re.escape", "urllib.parse.quote",
    "quote", "len", "abs", "ast.literal_eval", "json.dumps",
}
SANITIZER_PREFIXES = ("validate", "sanitize", "sanitise", "clean", "safe_", "check_", "is_valid", "escape")
NOT_INPUT_PARAMS = {"self", "cls", "request", "req", "db", "session", "background_tasks", "current_user", "user", "response"}
PATH_CHECKS = ("basename", "secure_filename", "realpath", "abspath", "commonpath", "is_relative_to", "relative_to", "normpath", "resolve")


def source_label(node: ast.AST) -> str | None:
    """'request.args', 'input()', 'sys.argv' when the expression itself reads untrusted input."""
    for n in ast.walk(node):
        if isinstance(n, (ast.Attribute, ast.Subscript, ast.Call)):
            text = dotted(n.func if isinstance(n, ast.Call) else n.value if isinstance(n, ast.Subscript) else n) or ""
            parts = text.replace("()", "").split(".")
            if len(parts) >= 2 and parts[0] in ("request", "req", "flask.request") and parts[1] in REQUEST_ATTRS:
                return f"{parts[0]}.{parts[1]}"
            if text == "sys.argv":
                return "sys.argv"
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "input":
            return "input()"
    return None


def is_sanitizer(call: ast.Call, aliases: dict[str, str]) -> bool:
    name = call_name(call, aliases)
    last = name.rsplit(".", 1)[-1]
    return name in SANITIZERS or last in SANITIZERS or last.lower().startswith(SANITIZER_PREFIXES)


def route_functions(project: SecurityProject, f: SourceFile) -> dict[int, dict[str, Any]]:
    """{def line: route finding} for the web route handlers in this Python file."""
    tree = f.py()
    if tree is None:
        return {}
    out: dict[int, dict[str, Any]] = {}
    routes = [r for r in project.routes() if r["file"] == f.path]
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for r in routes:
                if r["start_line"] <= node.lineno <= r["end_line"]:
                    out[node.lineno] = r
    return out


def input_params(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Parameters of a route handler that carry request data (path, query, body), skipping injected
    dependencies such as `db = Depends(get_db)` and `request: Request`."""
    out = set()
    args = fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs
    defaults = [None] * (len(fn.args.posonlyargs + fn.args.args) - len(fn.args.defaults)) + list(fn.args.defaults) + list(fn.args.kw_defaults)
    for a, default in zip(args, defaults):
        if a.arg in NOT_INPUT_PARAMS:
            continue
        annotation = ast.unparse(a.annotation) if a.annotation is not None else ""
        if any(word in annotation for word in ("Request", "Session", "BackgroundTasks", "Response", "WebSocket")):
            continue
        if isinstance(default, ast.Call) and (dotted(default.func) or "").endswith(("Depends", "Security")):
            continue
        out.add(a.arg)
    return out


def checks_paths(fn: ast.AST) -> bool:
    """The function validates a path somewhere (basename, realpath + startswith, is_relative_to, ...)."""
    text = ast.unparse(fn)
    return any(word in text for word in PATH_CHECKS) and ("startswith" in text or "basename" in text or "secure_filename" in text
                                                           or "is_relative_to" in text or "relative_to" in text or "commonpath" in text)
