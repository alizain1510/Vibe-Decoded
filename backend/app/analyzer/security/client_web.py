"""Test 8: client-side web risks in JavaScript and TypeScript (tree-sitter).

innerHTML / outerHTML / insertAdjacentHTML with non-constant HTML, React dangerouslySetInnerHTML
without a sanitizer, document.write, eval / new Function / string timers, and tokens kept in
localStorage or sessionStorage.
"""

from __future__ import annotations

import re
from typing import Any

from app.analyzer.security.base import (
    SecurityProject, SourceFile, TestInfo, make_finding, ts_args, ts_is_literal, ts_lines, ts_statement, ts_walk,
)

TOKEN_KEY = re.compile(r"(?i)(token|jwt|auth|session|passw|secret|credential|access|refresh|bearer)")
SANITIZED = re.compile(r"(?i)(DOMPurify\.sanitize|sanitize\w*\(|purify\w*\()")

XSS_TEXT = dict(
    cwe="CWE-79", owasp="A03",
    why="HTML inserted this way is parsed and run by the browser. If any part comes from a user or an API, it can carry a "
        "script that runs as the visitor (cross-site scripting).",
    fix="Insert text with textContent (or let React render it as text), or pass HTML through a sanitizer such as DOMPurify first.",
    safe_example="element.textContent = comment;\n// or: element.innerHTML = DOMPurify.sanitize(html);",
)
EVAL_TEXT = dict(
    cwe="CWE-95", owasp="A03",
    why="eval and its relatives run any JavaScript they are given, so attacker-controlled text becomes attacker-controlled code.",
    fix="Parse data with JSON.parse, and pass functions (not strings) to setTimeout and setInterval.",
    safe_example="const data = JSON.parse(text);\nsetTimeout(() => refresh(), 1000);",
)
STORAGE_TEXT = dict(
    cwe="CWE-922", owasp="A04",
    why="Any script on the page, including one injected through an XSS bug or a compromised library, can read localStorage and steal the token.",
    fix="Keep session tokens in an HttpOnly, Secure, SameSite cookie set by the server, out of reach of page scripts.",
    safe_example="// server: res.cookie('session', token, { httpOnly: true, secure: true, sameSite: 'strict' })",
)


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("javascript", "typescript"):
        root = f.ts()
        if root is None:
            continue
        for n in ts_walk(root):
            finding = _check(f, n)
            if finding:
                out.append(finding)
    return out


def _check(f: SourceFile, n: Any) -> dict[str, Any] | None:
    if n.type == "assignment_expression":
        left, right = n.child_by_field_name("left"), n.child_by_field_name("right")
        if left is not None and left.type == "member_expression":
            prop = left.child_by_field_name("property")
            prop_name = f.node_text(prop) if prop is not None else ""
            if prop_name in ("innerHTML", "outerHTML") and not ts_is_literal(f, right) and not SANITIZED.search(f.node_text(right)):
                start, end = ts_lines(ts_statement(n))
                return make_finding(TEST, f, start, end, title=f"{prop_name} with non-constant HTML", severity="high", confidence="medium",
                                    explanation=f"Line {start} sets {prop_name} from a value built at runtime.", **XSS_TEXT)
            obj = left.child_by_field_name("object")
            if obj is not None and f.node_text(obj) in ("localStorage", "sessionStorage") and TOKEN_KEY.search(prop_name):
                start, end = ts_lines(ts_statement(n))
                return _storage(f, start, end, f.node_text(obj), prop_name)
    elif n.type in ("call_expression", "new_expression"):
        fn = n.child_by_field_name("function") or n.child_by_field_name("constructor")
        callee = f.node_text(fn) if fn is not None else ""
        args = ts_args(n)
        first = args[0] if args else None
        last = callee.rsplit(".", 1)[-1]
        start, end = ts_lines(ts_statement(n))
        if last == "insertAdjacentHTML" and len(args) > 1 and not ts_is_literal(f, args[1]) and not SANITIZED.search(f.node_text(args[1])):
            return make_finding(TEST, f, start, end, title="insertAdjacentHTML with non-constant HTML", severity="high", confidence="medium",
                                explanation=f"Line {start} inserts HTML built at runtime.", **XSS_TEXT)
        if callee in ("document.write", "document.writeln") and first is not None and not ts_is_literal(f, first):
            return make_finding(TEST, f, start, end, title=f"{callee}() with non-constant HTML", severity="medium", confidence="high",
                                explanation=f"{callee}() on line {start} writes HTML built at runtime into the page.", **XSS_TEXT)
        if callee == "eval" and first is not None and not ts_is_literal(f, first):
            return make_finding(TEST, f, start, end, title="eval() on non-literal input", severity="high", confidence="high",
                                explanation=f"eval() on line {start} runs a string built at runtime.", **EVAL_TEXT)
        if n.type == "new_expression" and callee == "Function" and any(not ts_is_literal(f, a) for a in args):
            return make_finding(TEST, f, start, end, title="new Function() on non-literal input", severity="high", confidence="high",
                                explanation=f"new Function() on line {start} compiles a string built at runtime.", **EVAL_TEXT)
        if callee in ("setTimeout", "setInterval", "window.setTimeout", "window.setInterval") and first is not None \
                and first.type in ("string", "template_string", "binary_expression") and not ts_is_literal(f, first):
            return make_finding(TEST, f, start, end, title=f"{last}() with a code string", severity="medium", confidence="medium",
                                explanation=f"{last}() on line {start} is given a string of code built at runtime instead of a function.", **EVAL_TEXT)
        if callee in ("localStorage.setItem", "sessionStorage.setItem", "window.localStorage.setItem") and first is not None \
                and TOKEN_KEY.search(f.node_text(first)):
            return _storage(f, start, end, callee.split(".")[-2], f.node_text(first).strip("'\"`"))
    elif n.type == "jsx_attribute":
        name = n.named_children[0] if n.named_children else None
        if name is not None and f.node_text(name) == "dangerouslySetInnerHTML":
            value = f.node_text(n)
            inner = re.search(r"__html\s*:\s*(.+?)\s*\}\s*\}?\s*$", value, re.S)
            html = inner.group(1) if inner else value
            if SANITIZED.search(html) or re.fullmatch(r"\s*(['\"]).*\1\s*", html, re.S):
                return None
            start, end = ts_lines(n)
            return make_finding(TEST, f, start, end, title="dangerouslySetInnerHTML without a sanitizer", severity="high", confidence="medium",
                                explanation=f"Line {start} hands React HTML built at runtime, which React inserts without escaping.",
                                **{**XSS_TEXT, "safe_example": "<div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(html) }} />\n// or just: <div>{text}</div>"})
    return None


def _storage(f: SourceFile, start: int, end: int, store: str, key: str) -> dict[str, Any]:
    return make_finding(TEST, f, start, end, title=f"Token kept in {store}", severity="medium", confidence="high",
                        explanation=f"Line {start} stores \"{key}\" in {store}, where every script on the page can read it.", **STORAGE_TEXT)


TEST = TestInfo(
    id="client_web",
    name="Client-side web risks",
    checks="innerHTML, outerHTML, insertAdjacentHTML, and dangerouslySetInnerHTML with non-constant HTML; document.write; eval, "
           "new Function, and string timers; tokens stored in localStorage or sessionStorage.",
    languages="JavaScript and TypeScript, including JSX and TSX (tree-sitter)",
    run=run,
)
