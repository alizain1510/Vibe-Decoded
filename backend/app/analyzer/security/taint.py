"""Test 13: taint-lite. Untrusted input that reaches a dangerous call inside ONE function.

Sources: request data (Flask, Django, FastAPI, Express: args, form, json, body, query, params,
headers, cookies), web route parameters, input(), and sys.argv. Values flow through assignments
in the same function; a sanitizer call (int(), shlex.quote, secure_filename, html.escape, ...)
stops the flow. Sinks: SQL execute calls, shell commands, eval / exec, unsafe deserialization,
and file paths. Flows across functions or files are not followed.

Python uses the AST; JavaScript / TypeScript (Express) uses tree-sitter.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from app.analyzer.security.base import (
    JS_LANGUAGES, SecurityProject, SourceFile, TestInfo, call_name, import_aliases, kwarg, make_finding, span, ts_args,
    ts_calls, ts_function_of, ts_lines, ts_statement, ts_walk, walk_scope,
)
from app.analyzer.security.pyflow import checks_paths, input_params, is_sanitizer, route_functions, source_label

SINKS: dict[str, tuple[str, str, str]] = {}  # name -> (kind, cwe, owasp)
for _n in ("execute", "executemany", "executescript", "raw", "read_sql", "read_sql_query"):
    SINKS[_n] = ("SQL query", "CWE-89", "A03")
for _n in ("os.system", "os.popen", "subprocess.run", "subprocess.call", "subprocess.check_call", "subprocess.check_output",
           "subprocess.Popen", "subprocess.getoutput"):
    SINKS[_n] = ("shell command", "CWE-78", "A03")
for _n in ("eval", "exec"):
    SINKS[_n] = ("code evaluation", "CWE-95", "A03")
for _n in ("pickle.loads", "pickle.load", "yaml.load", "marshal.loads"):
    SINKS[_n] = ("deserialization", "CWE-502", "A08")
for _n in ("open", "io.open", "os.remove", "os.unlink", "shutil.rmtree", "send_file", "flask.send_file", "FileResponse",
           "fastapi.responses.FileResponse"):
    SINKS[_n] = ("file path", "CWE-22", "A01")

JS_SINKS = {
    "exec": ("shell command", "CWE-78", "A03"), "execSync": ("shell command", "CWE-78", "A03"),
    "eval": ("code evaluation", "CWE-95", "A03"), "query": ("SQL query", "CWE-89", "A03"),
    "sendFile": ("file path", "CWE-22", "A01"), "readFile": ("file path", "CWE-22", "A01"),
    "readFileSync": ("file path", "CWE-22", "A01"), "unlink": ("file path", "CWE-22", "A01"),
    "createReadStream": ("file path", "CWE-22", "A01"),
}
JS_SOURCE = re.compile(r"\breq(?:uest)?\.(query|params|body|headers|cookies)\b")
FIX = {
    "SQL query": ("Pass the value as a query parameter.", 'cursor.execute("SELECT * FROM users WHERE name = ?", (name,))'),
    "shell command": ("Call the program with an argument list and no shell, and allow-list the values.", 'subprocess.run(["ping", "-c", "1", host], check=True)'),
    "code evaluation": ("Never evaluate input. Parse it as data or map it to known actions.", "value = ast.literal_eval(text)  # literals only"),
    "deserialization": ("Accept JSON and validate its shape.", "data = json.loads(body)"),
    "file path": ("Reduce the input to a bare file name and check the resolved path stays in the allowed folder.",
                  "name = secure_filename(name)\npath = (UPLOADS / name).resolve()\nif not path.is_relative_to(UPLOADS):\n    abort(400)"),
}


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("python"):
        out += _python(project, f)
    for f in project.by_language("javascript", "typescript"):
        out += _javascript(f)
    return out


def _python(project: SecurityProject, f: SourceFile) -> list[dict[str, Any]]:
    tree = f.py()
    if tree is None:
        return []
    aliases = import_aliases(tree)
    routes = route_functions(project, f)
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        tainted: dict[str, tuple[int, str]] = {}  # name -> (line, where it came from)
        guarded_paths = checks_paths(fn)  # resolves and checks paths, so file sinks are covered
        if fn.lineno in routes:
            for p in input_params(fn):
                tainted[p] = (fn.lineno, f"the route parameter `{p}`")
        assigns = sorted(
            (n for n in walk_scope(fn) if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and getattr(n, "value", None) is not None),
            key=lambda n: n.lineno,
        )
        for _ in range(2):  # two passes reach a fixed point for straight-line code
            for a in assigns:
                origin = _taint_of(a.value, tainted, aliases)
                if origin is None:
                    continue
                targets = a.targets if isinstance(a, ast.Assign) else [a.target]
                for t in targets:
                    for name in (n.id for n in ast.walk(t) if isinstance(n, ast.Name)):
                        tainted.setdefault(name, (a.lineno, origin[1]) if origin[0] == "source" else tainted.get(origin[1], (a.lineno, origin[1])))
        for node in walk_scope(fn):
            if not isinstance(node, ast.Call):
                continue
            name = call_name(node, aliases)
            sink = SINKS.get(name) or (SINKS.get(name.rsplit(".", 1)[-1]) if name.rsplit(".", 1)[-1] in ("execute", "executemany", "executescript", "raw", "read_sql", "read_sql_query") else None)
            if sink is None:
                continue
            kind, cwe, owasp = sink
            if kind == "file path" and guarded_paths:
                continue
            if kind == "shell command" and name.startswith("subprocess.") and name != "subprocess.getoutput":
                shell = kwarg(node, "shell")
                if not (isinstance(shell, ast.Constant) and shell.value is True):
                    continue  # an argument list without a shell is not command injection
            if name == "yaml.load" and kwarg(node, "Loader") is not None and "Safe" in ast.unparse(kwarg(node, "Loader")):
                continue
            arg = node.args[0] if node.args else None
            if arg is None:
                continue
            origin = _taint_of(arg, tainted, aliases)
            if origin is None:
                continue
            start, end = span(node)
            if origin[0] == "source":
                source_line, source_text = start, origin[1]
            else:
                source_line, source_text = tainted[origin[1]]
            fix, example = FIX[kind]
            out.append(make_finding(
                TEST, f, start, end, title=f"Untrusted input reaches a {kind}", severity="high",
                confidence="high" if "route parameter" not in source_text else "medium",
                cwe=cwe, owasp=owasp,
                explanation=f"In {fn.name}(), {source_text}" + (f" (line {source_line})" if source_line != start else "")
                            + f" flows into {name}() on line {start} with no sanitizer in between.",
                why="Whoever sends the request controls this value, and the call treats it as part of a "
                    f"{kind}. This is the pattern behind most injection attacks. Only this function was followed.",
                fix=fix, safe_example=example,
                extra={"flow": {"source_line": source_line, "source": source_text, "sink_line": start, "sink": name}},
            ))
    return out


def _taint_of(node: ast.AST, tainted: dict[str, tuple[int, str]], aliases: dict[str, str]) -> tuple[str, str] | None:
    """('source', label) if the expression reads untrusted input directly, ('name', var) if it uses a
    tainted variable, None if clean. Sanitizer calls make their arguments clean."""
    if isinstance(node, ast.Call) and is_sanitizer(node, aliases):
        return None
    label = source_label(node) if not _all_sanitized(node, aliases) else None
    if label:
        return ("source", f"request data from `{label}`" if label.startswith(("request", "req")) else f"`{label}`")
    for child in ast.iter_child_nodes(node):
        found = _taint_of(child, tainted, aliases)
        if found:
            return found
    if isinstance(node, ast.Name) and node.id in tainted:
        return ("name", node.id)
    return None


def _all_sanitized(node: ast.AST, aliases: dict[str, str]) -> bool:
    """Every request read in the expression is wrapped in a sanitizer call."""
    reads = [n for n in ast.walk(node) if isinstance(n, (ast.Attribute, ast.Subscript, ast.Call)) and source_label(n)]
    if not reads:
        return False
    sanitized = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and is_sanitizer(n, aliases):
            sanitized |= {id(x) for x in ast.walk(n)}
    return all(id(r) in sanitized for r in reads)


def _javascript(f: SourceFile) -> list[dict[str, Any]]:
    out = []
    for call, callee in ts_calls(f):
        last = callee.rsplit(".", 1)[-1]
        if last not in JS_SINKS:
            continue
        if last in ("exec", "execSync") and "child_process" not in f.text:
            continue
        args = ts_args(call)
        if not args:
            continue
        fn = ts_function_of(call)
        if fn is None:
            continue
        first = f.node_text(args[0])
        tainted: dict[str, int] = {}
        for n in ts_walk(fn):
            if n.type == "variable_declarator" and n.start_point[0] < call.start_point[0]:
                name, value = n.child_by_field_name("name"), n.child_by_field_name("value")
                if name is None or value is None:
                    continue
                value_text = f.node_text(value)
                if (JS_SOURCE.search(value_text) or any(re.search(rf"\b{re.escape(t)}\b", value_text) for t in tainted)) \
                        and not re.search(r"\b(parseInt|Number|path\.basename|escape|sanitize\w*|encodeURIComponent)\(", value_text):
                    for ident in re.findall(r"[A-Za-z_$][\w$]*", f.node_text(name)):
                        tainted.setdefault(ident, n.start_point[0] + 1)
        hit_direct = JS_SOURCE.search(first)
        hit_var = next((t for t in tainted if re.search(rf"\b{re.escape(t)}\b", first)), None)
        if not (hit_direct or hit_var):
            continue
        if re.search(r"\b(parseInt|Number|path\.basename|escape|sanitize\w*|encodeURIComponent)\(", first):
            continue
        if last == "query" and not re.search(r"`|\+", first):
            continue  # a plain variable is usually a prepared statement text; only built strings count
        kind, cwe, owasp = JS_SINKS[last]
        start, end = ts_lines(ts_statement(call))
        source_line = tainted[hit_var] if hit_var else start
        fix, _ = FIX[kind]
        out.append(make_finding(
            TEST, f, start, end, title=f"Untrusted input reaches a {kind}", severity="high", confidence="high" if hit_direct else "medium",
            cwe=cwe, owasp=owasp,
            explanation=f"Request data ({hit_direct.group(0) if hit_direct else f'`{hit_var}`, set on line {source_line}'}) flows into {callee}() on line {start}.",
            why="Whoever sends the request controls this value, and the call treats it as part of a "
                f"{kind}. Only this function was followed.",
            fix=fix, safe_example="const name = path.basename(req.params.name);  // then check it against an allow-list",
            extra={"flow": {"source_line": source_line, "source": hit_direct.group(0) if hit_direct else hit_var, "sink_line": start, "sink": callee}},
        ))
    return out


TEST = TestInfo(
    id="taint_lite",
    name="Taint-lite (untrusted input to dangerous calls)",
    checks="Inside one function: request data, route parameters, input(), or sys.argv that reach SQL, shell, eval, "
           "deserialization, or file calls without passing through a sanitizer.",
    languages="Python (AST); JavaScript and TypeScript with Express-style req objects (tree-sitter)",
    run=run,
    note="Intra-function only: values passed between functions or files are not followed.",
)
