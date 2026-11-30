"""Test 6: insecure configuration.

Debug mode on (and on together with binding to all interfaces), TLS verification turned off,
wildcard CORS, framework secret keys written into the code, and CSRF protection turned off.

Python uses the AST; JavaScript / TypeScript and Java use tree-sitter and line patterns.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from app.analyzer.security.base import (
    JS_LANGUAGES, SecurityProject, SourceFile, TestInfo, call_name, dotted, import_aliases, is_placeholder, is_true, kwarg,
    make_finding, span, ts_args, ts_calls, ts_lines, ts_statement,
)

SECRET_KEY_NAMES = re.compile(r"^(SECRET_KEY|JWT_SECRET(_KEY)?|SESSION_SECRET|secret_key)$")
CONFIG_FILE = re.compile(r"(?i)(settings|config|conf)[^/]*\.py$")

DEBUG_TEXT = dict(
    cwe="CWE-489", owasp="A05",
    why="Debug mode shows stack traces, settings, and sometimes an interactive console to whoever triggers an error. "
        "On a public address that can mean running code on the server.",
    fix="Read debug mode from configuration and keep it off in production.",
    safe_example='app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="127.0.0.1")',
)
TLS_TEXT = dict(
    cwe="CWE-295", owasp="A07",
    why="Without certificate checks, anyone on the network path can pretend to be the server and read or change the traffic.",
    fix="Leave verification on. If the server uses a private CA, point verify at that CA bundle instead.",
    safe_example='requests.get(url, timeout=10)  # or verify="/path/to/company-ca.pem"',
)
CORS_TEXT = dict(
    cwe="CWE-942", owasp="A05",
    why="A wildcard origin lets any website call this API from a visitor's browser; with credentials allowed, it can act as the logged-in user.",
    fix="List the exact origins that may call the API.",
    safe_example='app.add_middleware(CORSMiddleware, allow_origins=["https://app.example.com"])',
)
SECRET_TEXT = dict(
    cwe="CWE-798", owasp="A05",
    why="The framework signs sessions and tokens with this key. Anyone who reads it can forge a session or token for any user.",
    fix="Load the key from an environment variable or secret store and generate a long random value for each deployment.",
    safe_example='app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]',
)
CSRF_TEXT = dict(
    cwe="CWE-352", owasp="A01",
    why="Without CSRF protection another site can make a logged-in user's browser submit forms to this app.",
    fix="Keep CSRF protection on for cookie-based sessions; disable it only for stateless token APIs.",
    safe_example="http.csrf(Customizer.withDefaults());",
)


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("python"):
        out += _python(f)
    for f in project.by_language("javascript", "typescript", "java"):
        out += _tree_sitter(f)
    return out


def _python(f: SourceFile) -> list[dict[str, Any]]:
    tree = f.py()
    if tree is None:
        return []
    aliases = import_aliases(tree)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = call_name(node, aliases)
            start, end = span(node)
            if name.endswith(".run") and is_true(kwarg(node, "debug")):
                host = kwarg(node, "host")
                public = isinstance(host, ast.Constant) and host.value in ("0.0.0.0", "::")
                out.append(make_finding(
                    TEST, f, start, end, title="Debug mode on a public address" if public else "Debug mode on",
                    severity="high" if public else "medium", confidence="high",
                    explanation=f"{dotted(node.func)}() on line {start} turns on debug mode"
                                + (f" and listens on {host.value}, so every machine on the network can reach the debugger." if public else "."),
                    **DEBUG_TEXT,
                ))
            verify = kwarg(node, "verify")
            if isinstance(verify, ast.Constant) and verify.value is False:
                out.append(make_finding(
                    TEST, f, start, end, title="TLS verification turned off", severity="high", confidence="high",
                    explanation=f"{dotted(node.func) or 'The call'}() on line {start} passes verify=False, so the server's certificate is not checked.",
                    **TLS_TEXT,
                ))
            if name in ("ssl._create_unverified_context",):
                out.append(make_finding(
                    TEST, f, start, end, title="Unverified TLS context", severity="high", confidence="high",
                    explanation=f"Line {start} creates a TLS context that skips certificate checks.", **TLS_TEXT,
                ))
            if name.endswith("CORSMiddleware") or (node.args and dotted(node.args[0]) and "CORSMiddleware" in (dotted(node.args[0]) or "")):
                origins = kwarg(node, "allow_origins")
                if isinstance(origins, (ast.List, ast.Tuple)) and any(isinstance(e, ast.Constant) and e.value == "*" for e in origins.elts):
                    creds = is_true(kwarg(node, "allow_credentials"))
                    out.append(make_finding(
                        TEST, f, start, end, title="Wildcard CORS" + (" with credentials" if creds else ""),
                        severity="high" if creds else "medium", confidence="high",
                        explanation=f"Line {start} allows requests from any origin" + (" and with credentials." if creds else "."), **CORS_TEXT,
                    ))
            elif name in ("flask_cors.CORS", "CORS"):
                origins = kwarg(node, "origins") or kwarg(node, "resources")
                wildcard = origins is None or "*" in ast.unparse(origins)
                if wildcard:
                    out.append(make_finding(
                        TEST, f, start, end, title="Wildcard CORS", severity="medium", confidence="high" if origins is not None else "medium",
                        explanation=f"CORS() on line {start} " + ("allows every origin." if origins is not None else "has no origins setting, so it allows every origin by default."),
                        **CORS_TEXT,
                    ))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = node.value
            for t in targets:
                label = _target_name(t)
                if label is None:
                    continue
                start, end = span(node)
                if SECRET_KEY_NAMES.match(label) and isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value:
                    out.append(make_finding(
                        TEST, f, start, end, title="Hardcoded framework secret key", severity="high",
                        confidence="high",
                        explanation=f"{label} on line {start} is a literal ({value.value[:3]}...)"
                                    + (" and looks like a placeholder, which is just as guessable." if is_placeholder(value.value) else "."),
                        secrets=[value.value], **SECRET_TEXT,
                    ))
                elif label == "DEBUG" and is_true(value) and (CONFIG_FILE.search(f.path) or isinstance(t, ast.Subscript) or isinstance(t, ast.Attribute)):
                    out.append(make_finding(
                        TEST, f, start, end, title="DEBUG = True in settings", severity="medium", confidence="medium",
                        explanation=f"Line {start} sets DEBUG to True in what looks like the application's settings.",
                        **{**DEBUG_TEXT, "safe_example": 'DEBUG = os.environ.get("DEBUG") == "1"'},
                    ))
                elif label in ("check_hostname",) and isinstance(value, ast.Constant) and value.value is False:
                    out.append(make_finding(TEST, f, start, end, title="Hostname check turned off", severity="high", confidence="high",
                                            explanation=f"Line {start} turns off TLS hostname checking.", **TLS_TEXT))
                elif label == "verify_mode" and "CERT_NONE" in ast.unparse(value):
                    out.append(make_finding(TEST, f, start, end, title="Certificate checks turned off", severity="high", confidence="high",
                                            explanation=f"Line {start} sets verify_mode to CERT_NONE.", **TLS_TEXT))
    return out


def _target_name(t: ast.AST) -> str | None:
    """`SECRET_KEY`, `app.secret_key` -> 'secret_key', `app.config["SECRET_KEY"]` -> 'SECRET_KEY'."""
    if isinstance(t, ast.Name):
        return t.id
    if isinstance(t, ast.Attribute):
        return t.attr
    if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and isinstance(t.slice.value, str):
        return t.slice.value
    return None


def _tree_sitter(f: SourceFile) -> list[dict[str, Any]]:
    out = []
    if f.language in JS_LANGUAGES:
        for n, line in enumerate(f.lines, start=1):
            code = line.split("//")[0]
            if re.search(r"rejectUnauthorized\s*:\s*false", code) or re.search(r"NODE_TLS_REJECT_UNAUTHORIZED[\"'\]]*\s*=\s*[\"']?0", code):
                out.append(make_finding(TEST, f, n, n, title="TLS verification turned off", severity="high", confidence="high",
                                        explanation=f"Line {n} turns off certificate checks.",
                                        **{**TLS_TEXT, "safe_example": "https.get(url, { ca: fs.readFileSync('company-ca.pem') })"}))
            elif re.search(r"(?i)['\"]Access-Control-Allow-Origin['\"]\s*,\s*['\"]\*['\"]|origin\s*:\s*['\"]\*['\"]", code):
                out.append(make_finding(TEST, f, n, n, title="Wildcard CORS", severity="medium", confidence="high",
                                        explanation=f"Line {n} allows requests from any origin.",
                                        **{**CORS_TEXT, "safe_example": "app.use(cors({ origin: 'https://app.example.com' }))"}))
        for call, callee in ts_calls(f):
            if callee == "cors" and not ts_args(call):
                start, end = ts_lines(ts_statement(call))
                out.append(make_finding(TEST, f, start, end, title="CORS open to every origin", severity="medium", confidence="medium",
                                        explanation=f"cors() on line {start} has no options, so it allows every origin by default.",
                                        **{**CORS_TEXT, "safe_example": "app.use(cors({ origin: 'https://app.example.com' }))"}))
    elif f.language == "java":
        for n, line in enumerate(f.lines, start=1):
            code = line.split("//")[0]
            if re.search(r"@CrossOrigin\s*(\(\s*\)|\(\s*(origins\s*=\s*)?\"\*\"|$)", code.strip()):
                out.append(make_finding(TEST, f, n, n, title="Wildcard CORS", severity="medium", confidence="high",
                                        explanation=f"@CrossOrigin on line {n} allows every origin.",
                                        **{**CORS_TEXT, "safe_example": '@CrossOrigin(origins = "https://app.example.com")'}))
            elif re.search(r"\.csrf\(\s*\)\s*\.disable\(\)|csrf\s*\(\s*\w+\s*->\s*\w+\.disable\(\)\s*\)|AbstractHttpConfigurer::disable", code) and "csrf" in code:
                out.append(make_finding(TEST, f, n, n, title="CSRF protection turned off", severity="medium", confidence="medium",
                                        explanation=f"Line {n} turns off Spring's CSRF protection.", **CSRF_TEXT))
    return out


TEST = TestInfo(
    id="insecure_config",
    name="Insecure configuration",
    checks="Debug mode on (and on a public address), TLS verification turned off, wildcard CORS, framework secret keys in the code, "
           "and CSRF protection turned off.",
    languages="Python (AST); JavaScript, TypeScript, Java (tree-sitter and line patterns)",
    run=run,
)
