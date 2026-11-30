"""Test 3: injection.

SQL built from strings and passed to execute-style calls, OS commands run through a shell or
with a non-literal program, and eval / exec / compile on non-literal input.

Python uses the AST (including one step back to the variable's assignment in the same function).
JavaScript / TypeScript, Java, and C / C++ use tree-sitter for the direct forms.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from app.analyzer.security.base import (
    JS_LANGUAGES, SecurityProject, SourceFile, TestInfo, assignments, call_name, dynamic_string, import_aliases, is_literal,
    is_true, kwarg, make_finding, scopes, span, string_text, ts_args, ts_calls, ts_dynamic_string, ts_is_literal, ts_lines,
    ts_statement, value_before, walk_scope,
)

SQL_WORDS = re.compile(r"(?i)\b(select|insert|update|delete|replace|create|drop|alter|where|from|into|values)\b")
SQL_METHODS = {"execute", "executemany", "executescript", "raw", "read_sql", "read_sql_query", "mogrify", "exec_driver_sql"}
SHELL_CALLS = {"subprocess.run", "subprocess.call", "subprocess.check_call", "subprocess.check_output", "subprocess.Popen"}
ALWAYS_SHELL = {"os.system", "os.popen", "subprocess.getoutput", "subprocess.getstatusoutput", "commands.getoutput"}
CODE_CALLS = {"eval": "high", "exec": "high", "compile": "medium"}

SQL_TEXT = dict(
    cwe="CWE-89", owasp="A03",
    why="If any part of the string comes from a user, they can change the query: read other users' data, bypass a login, or delete tables.",
    fix="Pass values as query parameters and keep the SQL text constant.",
)
CMD_TEXT = dict(
    cwe="CWE-78", owasp="A03",
    why="A shell interprets characters such as ; | and &&, so input that reaches the command can run other programs on the server.",
    fix="Call the program with a list of arguments and shell=False, and check any user-supplied values against an allow-list.",
)
CODE_TEXT = dict(
    cwe="CWE-95", owasp="A03",
    why="eval and exec run any Python they are given. If the text can come from a user, the user can run code on the server.",
    fix="Parse the data instead of running it: json.loads for data, ast.literal_eval for Python literals, or a lookup table for commands.",
)


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("python"):
        out += _python(f)
    for f in project.by_language("javascript", "typescript", "java", "c", "cpp"):
        out += _tree_sitter(f)
    return out


# ---- Python ------------------------------------------------------------------------------------


def _python(f: SourceFile) -> list[dict[str, Any]]:
    tree = f.py()
    if tree is None:
        return []
    aliases = import_aliases(tree)
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for scope in scopes(tree):
        assigned = assignments(scope)
        for node in walk_scope(scope):
            if not isinstance(node, ast.Call) or id(node) in seen:
                continue
            seen.add(id(node))
            name = call_name(node, aliases)
            method = name.rsplit(".", 1)[-1]
            finding = None
            if method in SQL_METHODS and node.args:
                finding = _sql(f, node, assigned)
            elif name in SHELL_CALLS or name in ALWAYS_SHELL:
                finding = _command(f, node, name)
            elif name in CODE_CALLS and node.args and not is_literal(node.args[0]):
                start, end = span(node)
                finding = make_finding(
                    TEST, f, start, end, title=f"{name}() on non-literal input", severity=CODE_CALLS[name],
                    confidence="high" if name != "compile" else "medium",
                    explanation=f"{name}() on line {start} runs code built at runtime, not a fixed string.",
                    safe_example="import json\nsettings = json.loads(text)  # data only, never code", **CODE_TEXT,
                )
            if finding:
                out.append(finding)
    return out


def _sql(f: SourceFile, call: ast.Call, assigned) -> dict[str, Any] | None:
    query = call.args[0]
    how = dynamic_string(query)
    via = None
    if how is None and isinstance(query, ast.Name):
        found = value_before(assigned, query.id, call.lineno)
        if found:
            via, value = found
            how = dynamic_string(value)
            if how and not SQL_WORDS.search(string_text(value)):
                how = None  # a built string, but nothing says it is SQL
    if how is None:
        return None
    start, end = span(call)
    where = f" (the query is built on line {via})" if via else ""
    return make_finding(
        TEST, f, start, end, title=f"SQL built with {how}", severity="high", confidence="high" if not via else "medium",
        explanation=f"The SQL passed on line {start} is built with {how}{where}, so values are pasted into the query text.",
        safe_example='cursor.execute("SELECT * FROM books WHERE isbn = ?", (isbn,))', **SQL_TEXT,
    )


def _command(f: SourceFile, call: ast.Call, name: str) -> dict[str, Any] | None:
    start, end = span(call)
    first = call.args[0] if call.args else kwarg(call, "args")
    safe = 'subprocess.run(["convert", filename, "out.png"], check=True)  # no shell, arguments as a list'
    if name in ALWAYS_SHELL:
        if is_literal(first):
            return None
        return make_finding(
            TEST, f, start, end, title=f"{name}() with a non-literal command", severity="high", confidence="high",
            explanation=f"{name}() on line {start} passes a command built at runtime to the shell.", safe_example=safe, **CMD_TEXT,
        )
    shell = is_true(kwarg(call, "shell"))
    if shell:
        literal = is_literal(first)
        return make_finding(
            TEST, f, start, end, title="shell=True" + ("" if literal else " with a non-literal command"),
            severity="low" if literal else "high", confidence="medium" if literal else "high",
            explanation=f"{name}() on line {start} runs through the shell"
                        + (" with a fixed command; it is safe today but breaks as soon as a value is added." if literal
                           else " with a command built at runtime."),
            safe_example=safe, **CMD_TEXT,
        )
    program = first.elts[0] if isinstance(first, (ast.List, ast.Tuple)) and first.elts else first
    if program is not None and not is_literal(program) and not isinstance(first, (ast.List, ast.Tuple)) and dynamic_string(program):
        return make_finding(
            TEST, f, start, end, title="Command built from a string", severity="medium", confidence="medium",
            explanation=f"{name}() on line {start} runs a command string built at runtime.", safe_example=safe, **CMD_TEXT,
        )
    return None


# ---- JavaScript / TypeScript, Java, C / C++ (tree-sitter) ------------------------------------------


def _tree_sitter(f: SourceFile) -> list[dict[str, Any]]:
    out = []
    for call, callee in ts_calls(f):
        args = ts_args(call)
        if not args:
            continue
        first = args[0]
        last = callee.rsplit(".", 1)[-1]
        start, end = ts_lines(ts_statement(call))
        if f.language in JS_LANGUAGES:
            if last in ("exec", "execSync") and ("child_process" in f.text or callee.startswith(("cp.", "child_process."))) and not ts_is_literal(f, first):
                out.append(make_finding(
                    TEST, f, start, end, title=f"{last}() with a non-literal command", severity="high", confidence="high",
                    explanation=f"{callee}() on line {start} runs a command built at runtime through the shell.",
                    safe_example='execFile("convert", [filename, "out.png"], callback)  // no shell', **CMD_TEXT,
                ))
            elif last in ("query", "execute", "raw", "$queryRawUnsafe", "$executeRawUnsafe") and ts_dynamic_string(f, first) \
                    and SQL_WORDS.search(f.node_text(first)):
                how = ts_dynamic_string(f, first)
                out.append(make_finding(
                    TEST, f, start, end, title=f"SQL built with a {how}", severity="high", confidence="high",
                    explanation=f"The SQL passed to {callee}() on line {start} is built with a {how}.",
                    safe_example='db.query("SELECT * FROM items WHERE id = $1", [id])', **SQL_TEXT,
                ))
        elif f.language == "java":
            if last in ("executeQuery", "executeUpdate", "execute", "addBatch", "prepareStatement") and ts_dynamic_string(f, first) \
                    and SQL_WORDS.search(f.node_text(first)):
                out.append(make_finding(
                    TEST, f, start, end, title="SQL built with concatenation", severity="high", confidence="high",
                    explanation=f"The SQL passed to {last}() on line {start} is built by concatenating strings.",
                    safe_example='PreparedStatement ps = conn.prepareStatement("SELECT * FROM items WHERE id = ?");\nps.setString(1, id);',
                    **SQL_TEXT,
                ))
            elif last == "exec" and "getRuntime" in callee and not ts_is_literal(f, first):
                out.append(make_finding(
                    TEST, f, start, end, title="Runtime.exec() with a non-literal command", severity="high", confidence="medium",
                    explanation=f"Runtime.exec() on line {start} runs a command built at runtime.",
                    safe_example='new ProcessBuilder("convert", fileName, "out.png").start();', **CMD_TEXT,
                ))
        elif f.language in ("c", "cpp"):
            if callee in ("system", "popen", "std::system") and not ts_is_literal(f, first):
                out.append(make_finding(
                    TEST, f, start, end, title=f"{callee}() with a non-literal command", severity="high", confidence="high",
                    explanation=f"{callee}() on line {start} hands a command built at runtime to the shell.",
                    safe_example='execlp("convert", "convert", filename, "out.png", (char *)NULL);  /* no shell */', **CMD_TEXT,
                ))
    return out


TEST = TestInfo(
    id="injection",
    name="Injection",
    checks="SQL built with f-strings, concatenation, % or .format() and passed to execute-style calls; shell commands with "
           "shell=True or non-literal input; eval, exec, and compile on non-literal input.",
    languages="Python (AST); JavaScript, TypeScript, Java, C, C++ (tree-sitter, direct forms only)",
    run=run,
)
