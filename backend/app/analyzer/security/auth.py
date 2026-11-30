"""Test 9: authentication heuristics.

Plaintext password storage or comparison, JWT with the "none" algorithm, signature checks turned
off, or a weak literal secret, and web routes that look sensitive (admin, delete, update) with no
visible authentication. The route check is a heuristic: it cannot see auth applied elsewhere
(gateways, middleware registered in another file), so its confidence is low or medium.

Python uses the AST; JavaScript / TypeScript and Java use tree-sitter and the analyzer's routes.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from app.analyzer.security.base import (
    JS_LANGUAGES, SecurityProject, SourceFile, TestInfo, call_name, dotted, entropy, import_aliases, is_placeholder, kwarg,
    make_finding, span, ts_args, ts_calls, ts_lines, ts_statement, walk_scope,
)
from app.analyzer.security.pyflow import route_functions

PASSWORD = re.compile(r"(?i)passw(or)?d|pwd|passphrase")
HASHED = re.compile(r"(?i)hash|digest|crypt|encoded|salt")
HASH_CALLS = re.compile(r"(?i)(hash|bcrypt|argon|scrypt|pbkdf|make_password|check_password|verify|crypt|compare_digest)")
SENSITIVE_ROUTE = re.compile(r"(?i)(admin|delete|remove|destroy|update|edit|reset|purge|drop|grant|role|permission|config|settings)")
AUTH_WORDS = re.compile(
    r"(?i)(login_required|auth|jwt_required|token_required|permission|roles?_required|admin_required|requires?_|protected|"
    r"current_user|get_current|is_authenticated|verify_token|check_token|HTTP_401|HTTP_403|\b401\b|\b403\b|PreAuthorize|Secured|"
    r"RolesAllowed|ensure|passport|requireLogin|isAdmin|session\[)"
)

PLAIN_TEXT = dict(
    cwe="CWE-256", owasp="A07",
    why="If the database or a backup leaks, every user's password is readable at once, and many people reuse passwords elsewhere.",
    fix="Store only a slow salted hash (bcrypt, argon2, or the framework's password hasher) and check passwords with its verify function.",
    safe_example="user.password_hash = generate_password_hash(password)\n...\nif check_password_hash(user.password_hash, password):",
)
JWT_TEXT = dict(
    cwe="CWE-347", owasp="A02",
    why="A token whose signature is not checked, or is signed with a guessable key, can be forged: anyone can make a token that says they are an admin.",
    fix="Verify tokens with an explicit algorithm list (for example HS256 or RS256) and a long random key from configuration.",
    safe_example='claims = jwt.decode(token, os.environ["JWT_KEY"], algorithms=["HS256"])',
)
ROUTE_TEXT = dict(
    cwe="CWE-306", owasp="A01",
    why="If this endpoint really has no login check, anyone who finds the URL can change or delete data.",
    fix="Require authentication (and the right role) on the route with your framework's decorator, dependency, or middleware. "
        "If auth is applied elsewhere, this can be ignored.",
    safe_example='@app.delete("/users/{user_id}")\ndef delete_user(user_id: int, admin: User = Depends(require_admin)):',
)


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("python"):
        out += _python(project, f)
    for f in project.by_language("javascript", "typescript"):
        out += _javascript(f)
    out += _routes_without_auth(project)
    return out


def _python(project: SecurityProject, f: SourceFile) -> list[dict[str, Any]]:
    tree = f.py()
    if tree is None:
        return []
    aliases = import_aliases(tree)
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body_text = ast.unparse(fn)
        hashes = bool(HASH_CALLS.search(body_text))
        for node in walk_scope(fn):
            start, end = span(node) if hasattr(node, "lineno") else (0, 0)
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
                left, right = ast.unparse(node.left), ast.unparse(node.comparators[0])
                stored = any(isinstance(x, (ast.Attribute, ast.Subscript)) for x in (node.left, node.comparators[0]))
                if stored and PASSWORD.search(left) and PASSWORD.search(right) and not HASHED.search(left + right):
                    out.append(make_finding(
                        TEST, f, start, end, title="Password compared as plain text", severity="high", confidence="medium",
                        explanation=f"Line {start} compares {left} with {right} directly, which means the stored password is kept as plain text.",
                        **PLAIN_TEXT,
                    ))
            elif isinstance(node, ast.Assign) and not hashes:
                for t in node.targets:
                    target = ast.unparse(t)
                    value = node.value
                    if PASSWORD.search(target) and not HASHED.search(target) and isinstance(value, (ast.Name, ast.Attribute, ast.Subscript)) \
                            and PASSWORD.search(ast.unparse(value)) and not isinstance(t, ast.Name):
                        out.append(make_finding(
                            TEST, f, start, end, title="Password stored as plain text", severity="high", confidence="medium",
                            explanation=f"Line {start} copies {ast.unparse(value)} into {target}, and the function never hashes it.",
                            **PLAIN_TEXT,
                        ))
            elif isinstance(node, ast.Dict) and not hashes:
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and isinstance(k.value, str) and PASSWORD.search(k.value) and not HASHED.search(k.value) \
                            and isinstance(v, (ast.Name, ast.Attribute)) and PASSWORD.search(ast.unparse(v)):
                        out.append(make_finding(
                            TEST, f, start, end, title="Password stored as plain text", severity="high", confidence="medium",
                            explanation=f"Line {start} puts the raw password into the \"{k.value}\" field, and the function never hashes it.",
                            **PLAIN_TEXT,
                        ))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = call_name(node, aliases)
        start, end = span(node)
        if name in ("jwt.decode", "jose.jwt.decode"):
            algorithms = kwarg(node, "algorithms")
            options = kwarg(node, "options")
            verify = kwarg(node, "verify")
            if algorithms is not None and "none" in ast.unparse(algorithms).lower():
                out.append(make_finding(TEST, f, start, end, title="JWT accepts the none algorithm", severity="critical", confidence="high",
                                        explanation=f"jwt.decode() on line {start} accepts tokens with algorithm \"none\", which have no signature.", **JWT_TEXT))
            elif (options is not None and re.search(r"verify_signature['\"]?\s*:\s*False", ast.unparse(options))) or (
                    isinstance(verify, ast.Constant) and verify.value is False):
                out.append(make_finding(TEST, f, start, end, title="JWT signature not checked", severity="critical", confidence="high",
                                        explanation=f"jwt.decode() on line {start} turns off signature checks, so any token is accepted.", **JWT_TEXT))
        if name in ("jwt.encode", "jwt.decode", "jose.jwt.encode") and len(node.args) >= 2:
            key = node.args[1]
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                weak = len(key.value) < 32 or is_placeholder(key.value) or entropy(key.value) < 3.0
                out.append(make_finding(
                    TEST, f, start, end, title="Weak literal JWT secret" if weak else "JWT secret in the code",
                    severity="high", confidence="high" if weak else "medium",
                    explanation=f"{name}() on line {start} signs with a key written in the code ({key.value[:3]}..., {len(key.value)} characters)"
                                + (", short or simple enough to guess." if weak else "."),
                    secrets=[key.value], **JWT_TEXT,
                ))
    return out


def _javascript(f: SourceFile) -> list[dict[str, Any]]:
    out = []
    for call, callee in ts_calls(f):
        if callee not in ("jwt.sign", "jwt.verify", "jsonwebtoken.sign", "jsonwebtoken.verify"):
            continue
        args = ts_args(call)
        start, end = ts_lines(ts_statement(call))
        if len(args) >= 2 and args[1].type == "string":
            key = f.node_text(args[1]).strip("'\"")
            weak = len(key) < 32 or is_placeholder(key) or entropy(key) < 3.0
            out.append(make_finding(TEST, f, start, end, title="Weak literal JWT secret" if weak else "JWT secret in the code",
                                    severity="high", confidence="high" if weak else "medium",
                                    explanation=f"{callee}() on line {start} uses a key written in the code ({key[:3]}...).", secrets=[key],
                                    **{**JWT_TEXT, "safe_example": "jwt.verify(token, process.env.JWT_KEY, { algorithms: ['HS256'] });"}))
        if len(args) >= 3 and re.search(r"algorithms\s*:\s*\[[^\]]*['\"]none['\"]", f.node_text(args[2]), re.I):
            out.append(make_finding(TEST, f, start, end, title="JWT accepts the none algorithm", severity="critical", confidence="high",
                                    explanation=f"{callee}() on line {start} allows the \"none\" algorithm.",
                                    **{**JWT_TEXT, "safe_example": "jwt.verify(token, process.env.JWT_KEY, { algorithms: ['HS256'] });"}))
    for n, line in enumerate(f.lines, start=1):
        m = re.search(r"([\w.\[\]'\"]*passw(?:or)?d[\w.\[\]'\"]*)\s*={2,3}\s*([\w.\[\]'\"]*passw(?:or)?d[\w.\[\]'\"]*)", line, re.I)
        if m and not HASHED.search(m.group(0)) and any(c in m.group(1) + m.group(2) for c in ".["):
            out.append(make_finding(TEST, f, n, n, title="Password compared as plain text", severity="high", confidence="medium",
                                    explanation=f"Line {n} compares two password values directly, which means the stored password is plain text.",
                                    **{**PLAIN_TEXT, "safe_example": "const ok = await bcrypt.compare(password, user.passwordHash);"}))
    return out


def _routes_without_auth(project: SecurityProject) -> list[dict[str, Any]]:
    """Heuristic: sensitive-looking routes with no auth decorator, dependency, middleware, or check in sight."""
    out = []
    files = {f.path: f for f in project.sources}
    for r in project.routes():
        f = files.get(r["file"])
        if f is None:
            continue
        methods = set(r["details"].get("methods") or [])
        path = r["details"].get("path") or ""
        fn = project.function(r["details"].get("function_id"))
        fn_name = fn["details"]["qualname"] if fn else ""
        if not (methods & {"DELETE", "PUT", "PATCH"} or SENSITIVE_ROUTE.search(path) or SENSITIVE_ROUTE.search(fn_name)):
            continue
        start, end = r["start_line"], r["end_line"]
        if fn:
            start, end = min(start, fn["start_line"]), max(end, fn["end_line"])
        own = "\n".join(f.lines[start - 1 : end])
        if AUTH_WORDS.search(own):
            continue
        # Auth applied to the whole app or router in the same file (before_request, router dependencies, app.use(auth)).
        if re.search(r"before_request|dependencies\s*=\s*\[|app\.use\(\s*\w*(auth|jwt|passport|session|protect|ensure)|"
                     r"SecurityFilterChain|@PreAuthorize|@Secured|authenticate", f.text, re.I):
            continue
        language = f.language
        confidence = "medium" if language == "python" and methods & {"DELETE", "PUT", "PATCH"} else "low"
        out.append(make_finding(
            TEST, f, start, end, title=f"{' '.join(sorted(methods)) or 'Route'} {path} has no visible auth",
            severity="medium", confidence=confidence,
            explanation=f"{r['name']} (lines {start}-{end}) looks like it changes or administers data, and no authentication decorator, "
                        "dependency, middleware, or check is visible in this file. This is a heuristic: auth applied in another file is not seen.",
            **ROUTE_TEXT,
        ))
    return out


TEST = TestInfo(
    id="authentication",
    name="Authentication heuristics",
    checks="Plaintext password storage or comparison, JWT with the none algorithm, signature checks off, or a weak literal secret, "
           "and admin, delete, or update routes with no visible authentication.",
    languages="Python (AST); JavaScript, TypeScript, Java routes (tree-sitter and the route list)",
    run=run,
    note="The route check is a heuristic. It only sees authentication written in the same file.",
)
