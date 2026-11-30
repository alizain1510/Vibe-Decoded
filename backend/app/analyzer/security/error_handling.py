"""Test 10: error handling and information leakage.

Exception text or stack traces returned in responses, empty except / catch blocks that swallow
errors, and passwords or tokens written to logs.

Python uses the AST; JavaScript / TypeScript, Java, and C++ use tree-sitter.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from app.analyzer.security.base import (
    JS_LANGUAGES, SecurityProject, SourceFile, TestInfo, call_name, dotted, import_aliases, make_finding, span, ts_args,
    ts_calls, ts_lines, ts_statement, ts_walk,
)

SECRET_NAME = re.compile(r"(?i)(passw(or)?d|pwd|secret|token|api_?key|apikey|credential|private_?key)")
NOT_SECRET = re.compile(r"(?i)(_?count|_?len|_?length|_?type|_?url|_?name|_?id|tokens_used|tokenize|tokenizer)$")
RESPONSE_CALLS = re.compile(r"(?i)(jsonify|Response|JSONResponse|HTMLResponse|PlainTextResponse|HTTPException|make_response|render_template|abort)$")
LOG_CALLS = re.compile(r"^(logging|logger|log|_log|LOG|_logger|app\.logger|self\.log(ger)?)\.(debug|info|warning|warn|error|exception|critical)$|^print$")

LEAK_TEXT = dict(
    cwe="CWE-209", owasp="A05",
    why="Exception messages and stack traces reveal file paths, library versions, SQL, and sometimes secrets, which help an attacker plan the next step.",
    fix="Log the full error on the server and return a short generic message with an error ID.",
    safe_example='logger.exception("Checkout failed")\nreturn jsonify(error="Something went wrong. Try again."), 500',
)
SWALLOW_TEXT = dict(
    cwe="CWE-390", owasp="A09",
    why="An empty handler hides failures, including attacks and broken security checks, so nobody notices until data is lost.",
    fix="Catch the specific exception you expect, and log it or handle it; let unexpected errors propagate.",
    safe_example="try:\n    data = load(path)\nexcept FileNotFoundError:\n    logger.warning(\"No cache at %s\", path)\n    data = {}",
)
LOG_TEXT = dict(
    cwe="CWE-532", owasp="A09",
    why="Logs are copied to many places and read by many people. A password or token in a log is a leaked credential.",
    fix="Never log secrets. Log the user or request ID instead, or a masked value.",
    safe_example='logger.info("Login attempt for user %s", username)',
)


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("python"):
        out += _python(f)
    for f in project.by_language("javascript", "typescript", "java", "cpp"):
        out += _tree_sitter(f)
    return out


def _empty(body: list[ast.stmt]) -> bool:
    return all(isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) for s in body)


def _python(f: SourceFile) -> list[dict[str, Any]]:
    tree = f.py()
    if tree is None:
        return []
    aliases = import_aliases(tree)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            start, end = span(node)
            if _empty(node.body):
                what = ast.unparse(node.type) if node.type is not None else "every exception"
                out.append(make_finding(
                    TEST, f, start, end, title="Exception swallowed", severity="low", confidence="high",
                    explanation=f"The handler on line {start} catches {what} and does nothing, so the error disappears silently.",
                    **SWALLOW_TEXT,
                ))
                continue
            bound = node.name
            for inner in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                if isinstance(inner, ast.Call) and RESPONSE_CALLS.search(call_name(inner, aliases).rsplit(".", 1)[-1] or ""):
                    leaked = _leaks(inner, bound, aliases)
                    if leaked:
                        s, e = span(inner)
                        out.append(make_finding(
                            TEST, f, s, e, title="Error details sent to the client", severity="medium", confidence="high" if "traceback" in leaked else "medium",
                            explanation=f"Line {s} puts {leaked} into the response.", **LEAK_TEXT,
                        ))
                elif isinstance(inner, ast.Return) and inner.value is not None and not any(
                        isinstance(x, ast.Call) and RESPONSE_CALLS.search(call_name(x, aliases).rsplit(".", 1)[-1] or "")
                        for x in ast.walk(inner.value)):
                    leaked = _leaks(inner.value, bound, aliases)
                    if leaked and ("traceback" in leaked or isinstance(inner.value, (ast.Dict, ast.Tuple))):
                        s, e = span(inner)
                        out.append(make_finding(
                            TEST, f, s, e, title="Error details returned", severity="medium", confidence="medium",
                            explanation=f"Line {s} returns {leaked} to the caller, which in a web handler reaches the client.",
                            **LEAK_TEXT,
                        ))
        elif isinstance(node, ast.Call) and LOG_CALLS.match(dotted(node.func) or ""):
            secret = _secret_reference(node)
            if secret:
                start, end = span(node)
                out.append(make_finding(
                    TEST, f, start, end, title="Secret written to a log", severity="medium", confidence="medium",
                    explanation=f"{dotted(node.func)}() on line {start} logs {secret}.", **LOG_TEXT,
                ))
    return out


def _leaks(node: ast.AST, bound: str | None, aliases: dict[str, str]) -> str | None:
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            name = call_name(n, aliases)
            if name in ("traceback.format_exc", "traceback.format_exception", "traceback.format_tb"):
                return "the full traceback"
            if name in ("str", "repr") and n.args and isinstance(n.args[0], ast.Name) and n.args[0].id == bound:
                return f"the exception text ({name}({bound}))"
        if isinstance(n, ast.FormattedValue) and isinstance(n.value, ast.Name) and n.value.id == bound:
            return f"the exception text ({bound})"
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == bound and n.attr in ("args", "message"):
            return f"the exception text ({bound}.{n.attr})"
    return None


def _secret_reference(call: ast.Call) -> str | None:
    """A variable, attribute, or key in the log call whose name says it holds a secret (literal text does not count)."""
    for arg in list(call.args) + [k.value for k in call.keywords]:
        for n in ast.walk(arg):
            name = None
            if isinstance(n, ast.Name):
                name = n.id
            elif isinstance(n, ast.Attribute):
                name = n.attr
            elif isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
                name = n.slice.value
            if name and SECRET_NAME.search(name) and not NOT_SECRET.search(name):
                return f"`{name}`"
    return None


def _tree_sitter(f: SourceFile) -> list[dict[str, Any]]:
    root = f.ts()
    if root is None:
        return []
    out = []
    for n in ts_walk(root):
        if n.type == "catch_clause":
            body = n.child_by_field_name("body") or next(
                (c for c in n.named_children if c.type in ("statement_block", "block", "compound_statement")), None)
            if body is not None and not [c for c in body.named_children if not c.type.endswith("comment")]:
                start, end = ts_lines(n)
                out.append(make_finding(
                    TEST, f, start, end, title="Exception swallowed", severity="low", confidence="high",
                    explanation=f"The catch block on line {start} is empty, so errors disappear silently.",
                    **{**SWALLOW_TEXT, "safe_example": "catch (err) {\n  logger.warn('Cache read failed', err);\n}"},
                ))
    for call, callee in ts_calls(f):
        args = ts_args(call)
        text = " ".join(f.node_text(a) for a in args)
        start, end = ts_lines(ts_statement(call))
        last = callee.rsplit(".", 1)[-1]
        if f.language in JS_LANGUAGES and last in ("send", "json", "end", "write") and re.search(r"\b(err|error|e|ex)\.stack\b", text):
            out.append(make_finding(TEST, f, start, end, title="Stack trace sent to the client", severity="medium", confidence="high",
                                    explanation=f"Line {start} sends an error's stack trace in the response.",
                                    **{**LEAK_TEXT, "safe_example": "console.error(err);\nres.status(500).json({ error: 'Something went wrong' });"}))
        elif re.match(r"^(console|logger|log|LOG|LOGGER|this\.logger)\.(log|info|debug|warn|error|trace)$", callee):
            for a in args:
                if a.type in ("string", "string_literal", "template_string") and not any(c.type == "template_substitution" for c in a.children):
                    continue
                m = re.search(r"\b(\w*(?:passw(?:or)?d|pwd|secret|token|apiKey|api_key)\w*)\b", f.node_text(a), re.I)
                if m and not NOT_SECRET.search(m.group(1)):
                    out.append(make_finding(TEST, f, start, end, title="Secret written to a log", severity="medium", confidence="medium",
                                            explanation=f"{callee}() on line {start} logs `{m.group(1)}`.",
                                            **{**LOG_TEXT, "safe_example": "logger.info('Login attempt', { user: username });"}))
                    break
    return out


TEST = TestInfo(
    id="error_handling",
    name="Error handling and information leakage",
    checks="Exception text or stack traces returned in responses, empty except or catch blocks that swallow errors, and passwords or tokens written to logs.",
    languages="Python (AST); JavaScript, TypeScript, Java, C++ (tree-sitter)",
    run=run,
)
