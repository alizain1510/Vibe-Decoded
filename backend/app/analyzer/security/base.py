"""Shared pieces for the security tests: files, findings, masking, and AST / tree-sitter helpers.

Every test is static: it reads text, Python `ast` trees, or tree-sitter trees, and never imports
or runs the project. Each finding carries the exact file and line range plus the source lines
(secrets masked to their first 3 characters).
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
CONFIDENCE_ORDER = {"high": 0, "medium": 1, "low": 2}
MAX_SNIPPET_LINES = 12

OWASP = {
    "A01": "A01:2021 Broken Access Control",
    "A02": "A02:2021 Cryptographic Failures",
    "A03": "A03:2021 Injection",
    "A04": "A04:2021 Insecure Design",
    "A05": "A05:2021 Security Misconfiguration",
    "A06": "A06:2021 Vulnerable and Outdated Components",
    "A07": "A07:2021 Identification and Authentication Failures",
    "A08": "A08:2021 Software and Data Integrity Failures",
    "A09": "A09:2021 Security Logging and Monitoring Failures",
}

LANGUAGE_BY_EXT = {
    ".py": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".java": "java",
    ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
}
GRAMMAR_BY_EXT = {
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "tsx",
    ".java": "java", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
}
JS_LANGUAGES = {"javascript", "typescript"}

# Values that are clearly not real secrets: they lower confidence instead of hiding the finding.
PLACEHOLDER = re.compile(
    r"(?i)(change[_ -]?me|changeit|your[_-]|<[^>]*>|\$\{[^}]*\}|\{\{[^}]*\}\}|example|dummy|placeholder|xxxx|\*{3,}"
    r"|replace[_-]?me|insert[_-]?here|fake|redacted|not[_-]?a[_-]?secret|^test|^todo|^none$|^null$|^secret$|^password$)"
)
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|fixtures?)(/|$)|(^|/)test_[^/]*$|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$")


def entropy(value: str) -> float:
    """Shannon entropy in bits per character."""
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(value)
    return -sum(c / n * math.log2(c / n) for c in counts.values())


def mask(value: str) -> str:
    """Never show a whole secret: keep the first 3 characters."""
    return value[:3] + "********"


def is_placeholder(value: str) -> bool:
    return bool(PLACEHOLDER.search(value.strip()))


def is_test_path(path: str) -> bool:
    return bool(TEST_PATH.search(path))


# ---- files -----------------------------------------------------------------------------------


def split_lines(text: str) -> list[str]:
    lines = re.split(r"\r\n|\r|\n", text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


_MISSING = object()


@dataclass
class SourceFile:
    path: str  # posix path relative to the project root
    text: str
    language: str  # python, javascript, typescript, java, c, cpp, or "config"
    _lines: list[str] | None = field(default=None, repr=False)
    _py: Any = field(default=_MISSING, repr=False)
    _ts: Any = field(default=_MISSING, repr=False)
    _data: bytes | None = field(default=None, repr=False)

    @property
    def lines(self) -> list[str]:
        if self._lines is None:
            self._lines = split_lines(self.text)
        return self._lines

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    def line(self, n: int) -> str:
        return self.lines[n - 1] if 1 <= n <= len(self.lines) else ""

    def py(self) -> ast.Module | None:
        """The Python AST, or None (not Python, or a syntax error)."""
        if self._py is _MISSING:
            self._py = None
            if self.language == "python":
                try:
                    self._py = ast.parse(self.text)
                except (SyntaxError, ValueError):
                    self._py = None
        return self._py

    def ts(self) -> Any | None:
        """The tree-sitter root node, or None when the grammar is missing."""
        if self._ts is _MISSING:
            self._ts = None
            ext = "." + self.path.rsplit(".", 1)[-1].lower() if "." in self.name else ""
            grammar = GRAMMAR_BY_EXT.get(ext)
            if grammar:
                try:
                    from app.analyzer.languages import grammars

                    self._data = self.text.encode("utf-8")
                    self._ts = grammars.new_parser(grammar).parse(self._data).root_node
                except Exception:
                    self._ts = None
        return self._ts

    def node_text(self, node: Any) -> str:
        if self._data is None:
            self._data = self.text.encode("utf-8")
        return self._data[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    def snippet(self, start: int, end: int, secrets: tuple[str, ...] | list[str] = ()) -> str:
        """The exact source lines start..end (capped), with any listed secret values masked."""
        last = min(end, start + MAX_SNIPPET_LINES - 1)
        text = "\n".join(self.lines[start - 1 : last])
        for s in sorted({s for s in secrets if s and len(s) >= 2}, key=len, reverse=True):
            text = text.replace(s, mask(s))
        if last < end:
            text += f"\n... ({end - last} more lines)"
        return text


@dataclass
class SecurityProject:
    sources: list[SourceFile]  # files in analyzed languages
    config_files: list[SourceFile]  # .env, Dockerfile, requirements.txt, package.json, CI files, .gitignore
    analysis: dict[str, Any] | None = None
    config_checked: bool = True  # False when non-source files were not available (older uploads)

    def by_language(self, *languages: str) -> list[SourceFile]:
        return [f for f in self.sources if f.language in languages]

    def all_text_files(self) -> list[SourceFile]:
        return self.sources + self.config_files

    def routes(self) -> list[dict[str, Any]]:
        if not self.analysis:
            return []
        return [f for f in self.analysis.get("findings", []) if f["kind"] == "entry_point" and f["details"].get("concept") in ("route", "api_route")]

    def function(self, function_id: str | None) -> dict[str, Any] | None:
        if not function_id or not self.analysis:
            return None
        return next((f for f in self.analysis.get("findings", []) if f["id"] == function_id), None)


# ---- tests and findings ------------------------------------------------------------------------


class NotRun(Exception):
    """A test that could not run (turned off, offline, or nothing to check against)."""


@dataclass(frozen=True)
class TestInfo:
    id: str
    name: str
    checks: str  # what it checks, one sentence
    languages: str  # which files or languages it covers
    run: Callable[[SecurityProject], list[dict[str, Any]]]
    note: str | None = None  # a limit worth stating in the UI


def make_finding(
    test: TestInfo | tuple[str, str],
    f: SourceFile,
    start: int,
    end: int,
    *,
    title: str,
    severity: str,
    confidence: str,
    cwe: str,
    owasp: str,
    explanation: str,
    why: str,
    fix: str,
    safe_example: str,
    secrets: tuple[str, ...] | list[str] = (),
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    test_id, test_name = (test.id, test.name) if isinstance(test, TestInfo) else test
    assert severity in SEVERITY_ORDER and confidence in CONFIDENCE_ORDER
    end = max(start, end)
    return {
        "id": f"{test_id}:{f.path}:{start}-{end}:{title}",
        "test_id": test_id,
        "test_name": test_name,
        "title": title,
        "severity": severity,
        "confidence": confidence,
        "cwe": cwe,
        "owasp_category": OWASP.get(owasp, owasp),
        "file": f.path,
        "start_line": start,
        "end_line": end,
        "snippet": f.snippet(start, end, secrets),
        "explanation": explanation,
        "why_it_matters": why,
        "fix": fix,
        "safe_example": safe_example,
        "also_flagged_by": [],
        **(extra or {}),
    }


def lower(confidence: str) -> str:
    return {"high": "medium", "medium": "low", "low": "low"}[confidence]


# ---- Python AST helpers ----------------------------------------------------------------------


def dotted(node: ast.AST | None) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    if isinstance(node, ast.Call):  # e.g. request.get_json().get -> "request.get_json().get"
        inner = dotted(node.func)
        if inner:
            parts.append(inner + "()")
            return ".".join(reversed(parts))
    return None


def import_aliases(tree: ast.Module) -> dict[str, str]:
    """Local name -> full dotted name, from `import a as b` and `from m import n as k`."""
    out: dict[str, str] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            for a in n.names:
                if a.name != "*":
                    out[a.asname or a.name] = f"{n.module}.{a.name}"
    return out


def call_name(call: ast.Call, aliases: dict[str, str]) -> str:
    """Canonical dotted name of a call's target, with import aliases expanded."""
    name = dotted(call.func) or ""
    head, _, rest = name.partition(".")
    if head in aliases:
        name = aliases[head] + ("." + rest if rest else "")
    return name


def kwarg(call: ast.Call, name: str) -> ast.expr | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def is_true(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def is_literal(node: ast.AST | None) -> bool:
    """A constant, or a container / f-string made only of constants."""
    if node is None:
        return True
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.JoinedStr):
        return all(isinstance(v, ast.Constant) for v in node.values)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(is_literal(e) for e in node.elts)
    if isinstance(node, ast.BinOp):
        return is_literal(node.left) and is_literal(node.right)
    return False


def dynamic_string(node: ast.AST | None) -> str | None:
    """How a string is built from non-constant parts: 'f-string', 'concatenation', '% formatting',
    or '.format()'; None if it is constant or not obviously a string."""
    if isinstance(node, ast.JoinedStr) and any(isinstance(v, ast.FormattedValue) for v in node.values):
        return "an f-string"
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Add) and not is_literal(node) and (_stringy(node.left) or _stringy(node.right)):
            return "concatenation"
        if isinstance(node.op, ast.Mod) and _stringy(node.left) and not is_literal(node.right):
            return "% formatting"
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
        and _stringy(node.func.value)
        and (node.args or node.keywords)
        and not all(is_literal(a) for a in node.args)
    ):
        return ".format()"
    return None


def _stringy(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp):
        return _stringy(node.left) or _stringy(node.right)
    return False


def string_text(node: ast.AST) -> str:
    """The constant text inside a (possibly dynamic) string expression."""
    return " ".join(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))


def scopes(tree: ast.Module) -> Iterator[ast.AST]:
    """The module and every function, each examined on its own (intra-function analysis)."""
    yield tree
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield n


def walk_scope(scope: ast.AST) -> Iterator[ast.AST]:
    """Nodes of one scope, not descending into nested functions or classes."""
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        n = stack.pop()
        yield n
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(ast.iter_child_nodes(n))


def assignments(scope: ast.AST) -> dict[str, list[tuple[int, ast.expr]]]:
    """Name -> [(line, value)] for simple assignments in one scope, in line order."""
    out: dict[str, list[tuple[int, ast.expr]]] = {}
    for n in walk_scope(scope):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out.setdefault(t.id, []).append((n.lineno, n.value))
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            out.setdefault(n.target.id, []).append((n.lineno, n.value))
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
            out.setdefault(n.target.id, []).append((n.lineno, ast.BinOp(left=ast.Name(id=n.target.id), op=n.op, right=n.value)))
    for v in out.values():
        v.sort(key=lambda item: item[0])
    return out


def value_before(assigned: dict[str, list[tuple[int, ast.expr]]], name: str, line: int) -> tuple[int, ast.expr] | None:
    """The last assignment to `name` before `line` in the same scope."""
    found = None
    for ln, value in assigned.get(name, []):
        if ln <= line:
            found = (ln, value)
    return found


def span(node: ast.AST) -> tuple[int, int]:
    return node.lineno, getattr(node, "end_lineno", None) or node.lineno  # type: ignore[attr-defined]


def names_in(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def segment(f: SourceFile, node: ast.AST) -> str:
    return ast.get_source_segment(f.text, node) or ""


# ---- tree-sitter helpers ---------------------------------------------------------------------


def ts_walk(node: Any) -> Iterator[Any]:
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def ts_lines(node: Any) -> tuple[int, int]:
    return node.start_point[0] + 1, node.end_point[0] + 1


def ts_statement(node: Any) -> Any:
    """The enclosing statement, so a finding's range covers the whole statement line(s)."""
    n = node
    while n.parent is not None and not n.type.endswith(("statement", "declaration", "declarator")) and n.parent.type != "program":
        n = n.parent
    return n


def ts_is_literal(f: SourceFile, node: Any | None) -> bool:
    """A string or number constant (JS template strings count only without ${...})."""
    if node is None:
        return True
    if node.type in ("string", "string_literal", "number", "true", "false", "null", "character_literal",
                     "decimal_integer_literal", "number_literal"):
        return True
    if node.type == "template_string":
        return not any(c.type == "template_substitution" for c in node.children)
    if node.type == "parenthesized_expression" and node.named_child_count == 1:
        return ts_is_literal(f, node.named_children[0])
    return False


def ts_args(node: Any) -> list[Any]:
    args = node.child_by_field_name("arguments")
    return [c for c in args.named_children if c.type != "comment"] if args is not None else []


def ts_callee(f: SourceFile, call: Any) -> str:
    fn = call.child_by_field_name("function")
    if fn is None:  # Java method_invocation
        obj = call.child_by_field_name("object")
        name = call.child_by_field_name("name")
        return (f.node_text(obj) + "." if obj is not None else "") + (f.node_text(name) if name is not None else "")
    return f.node_text(fn)


def ts_calls(f: SourceFile) -> Iterator[tuple[Any, str]]:
    """(call node, callee text) for every call in a JS/TS, Java, or C/C++ file."""
    root = f.ts()
    if root is None:
        return
    for n in ts_walk(root):
        if n.type in ("call_expression", "method_invocation"):
            yield n, ts_callee(f, n)


def ts_function_of(node: Any) -> Any | None:
    """The enclosing function or method node."""
    n = node.parent
    while n is not None:
        if n.type in ("function_declaration", "function_expression", "arrow_function", "method_definition",
                      "method_declaration", "constructor_declaration", "function_definition", "generator_function_declaration"):
            return n
        n = n.parent
    return None


def ts_dynamic_string(f: SourceFile, node: Any | None) -> str | None:
    """'template string' or 'concatenation' when a string is built from non-constant parts."""
    if node is None:
        return None
    if node.type == "template_string" and any(c.type == "template_substitution" for c in node.children):
        return "template string"
    if node.type == "binary_expression":
        op = node.child_by_field_name("operator")
        if op is not None and f.node_text(op) == "+":
            parts = [node.child_by_field_name("left"), node.child_by_field_name("right")]
            has_string = any(p is not None and (p.type in ("string", "string_literal", "template_string") or ts_dynamic_string(f, p)) for p in parts)
            if has_string and not all(ts_is_literal(f, p) or (p is not None and p.type == "binary_expression" and ts_dynamic_string(f, p) is None) for p in parts):
                return "concatenation"
    return None
