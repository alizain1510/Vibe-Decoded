"""What each file is for: a role chosen from evidence, what it defines, and how it links to other files.

Everything here is deterministic. It reads the finished analysis (findings, import edges,
libraries) plus the file's own text, never runs it, and never guesses: a role is only given when
the evidence clears a threshold, otherwise the file is "general" (it defines code, but no role is
clear) or "other" (it defines no functions or classes at all).

Each role keeps its evidence, with line ranges where the evidence has lines, so the UI can show
why a file got its role. The fallback purpose sentence built here is what the app shows when the
AI is unavailable.
"""

from __future__ import annotations

import ast
import io
import posixpath
import re
import tokenize
from dataclasses import dataclass, field
from typing import Any, Callable

ROLES: dict[str, str] = {
    "entry_point": "Entry point",
    "api": "API layer",
    "models": "Data models",
    "database": "Database access",
    "tests": "Tests",
    "ui": "UI and views",
    "config": "Configuration",
    "utilities": "Utilities",
    "general": "General",
    "other": "Other",
}

MAX_EVIDENCE = 6
MAX_NAMES = 3

# ---- vocabularies ----------------------------------------------------------------------

ENTRY_NAMES = {"main", "app", "index", "__main__"}
MAIN_ENTRIES = {"main_block", "cli", "main_function", "main_method", "package_main"}
ROUTE_ENTRIES = {"route", "api_route"}
CONFIG_NAMES = {"config", "configs", "settings", "constants", "consts", "conf", "configuration", "env"}
UTILITY_NAMES = {"utils", "util", "helpers", "helper", "common", "tools", "misc"}
MODEL_NAMES = {"models", "model", "entities", "entity", "schemas", "schema", "types", "domain", "dto", "dtos"}
TEST_DIRS = {"tests", "test", "__tests__", "spec", "specs"}
TEST_FILE = re.compile(
    r"^(test_.+\.py|.+_test\.py|conftest\.py|.+\.(test|spec)\.[cm]?[jt]sx?|.+Tests?\.java|Test[A-Z]\w*\.java"
    r"|.+_test\.(c|cc|cpp|cxx)|test_.+\.(c|cc|cpp|cxx))$"
)

# Matched against a module or library name, or its leading dotted / slashed parts.
TEST_LIBS = {
    "pytest", "unittest", "nose", "nose2", "hypothesis", "jest", "vitest", "mocha", "chai", "jasmine", "ava",
    "@testing-library", "@jest", "supertest", "org.junit", "junit", "org.testng", "org.assertj", "org.mockito",
    "gtest", "gmock", "catch2", "catch", "doctest", "cassert_test", "check",
}
DB_LIBS = {
    "sqlite3", "psycopg2", "psycopg", "pymysql", "MySQLdb", "mysql", "sqlalchemy", "pymongo", "motor", "redis",
    "peewee", "asyncpg", "aiosqlite", "databases", "tortoise", "pony", "cx_Oracle", "oracledb", "pyodbc", "duckdb",
    "django.db", "flask_sqlalchemy", "sqlmodel", "mongoengine", "pg", "mysql2", "better-sqlite3", "mongoose",
    "mongodb", "sequelize", "typeorm", "@prisma/client", "prisma", "knex", "ioredis", "drizzle-orm", "java.sql",
    "javax.sql", "javax.persistence", "jakarta.persistence", "org.hibernate", "com.mongodb", "redis.clients",
    "libpq-fe", "pqxx", "mongoc", "hiredis",
}
UI_LIBS = {
    "tkinter", "customtkinter", "PyQt5", "PyQt6", "PySide2", "PySide6", "kivy", "pygame", "streamlit", "gradio",
    "wx", "flet", "dash", "react", "react-dom", "react-native", "vue", "svelte", "@angular/core", "preact",
    "solid-js", "javax.swing", "java.awt", "javafx", "gtk", "QtWidgets", "SFML", "SDL2", "imgui",
}
APP_FACTORIES = {"FastAPI", "Flask", "Starlette", "Quart", "Sanic", "Django"}
ROUTER_FACTORIES = {"APIRouter", "Blueprint"}
RENDER_CALLS = {"render_template", "render", "TemplateResponse", "render_to_response"}
MODEL_BASES = {
    "Model", "BaseModel", "SQLModel", "DeclarativeBase", "Document", "EmbeddedDocument", "TypedDict",
    "NamedTuple", "Enum", "IntEnum", "StrEnum", "Schema", "Struct",
}
CONFIG_BASES = {"BaseSettings", "Settings"}
MODEL_ANNOTATIONS = re.compile(r"@(Entity|Table|Document|Embeddable|MappedSuperclass|Data|Value)\b")
ACCESSOR = re.compile(r"^(get|set|is|has)[A-Z_]")
DATA_METHODS = {"__init__", "__repr__", "__str__", "__eq__", "__hash__", "__post_init__", "toString", "equals",
                "hashCode", "constructor", "compareTo"}

SQL = re.compile(
    r"\b(SELECT\s[\s\S]*?\bFROM\s+\w+|INSERT\s+INTO\s+\w+|UPDATE\s+\w+\s+SET\b|DELETE\s+FROM\s+\w+"
    r"|CREATE\s+(TABLE|INDEX)\b|DROP\s+TABLE\b|ALTER\s+TABLE\b)"
)
CONSTANT_NAME = re.compile(r"^_?[A-Z][A-Z0-9_]*[A-Z0-9]$")

# Text patterns for languages read through tree-sitter (no Python ast available there).
TEXT_ENV = re.compile(r"process\.env\b|import\.meta\.env\b|System\.getenv\s*\(|\bgetenv\s*\(|\bdotenv\b")
TEXT_CONSTANTS = [
    re.compile(r"^(?:export\s+)?const\s+([A-Z][A-Z0-9_]*[A-Z0-9])\s*[:=]"),
    re.compile(r"\bstatic\s+final\s+[\w<>\[\], ?]+?\s+([A-Z][A-Z0-9_]*[A-Z0-9])\s*="),
    re.compile(r"^\s*#\s*define\s+([A-Z][A-Z0-9_]*[A-Z0-9])\s+\S"),
    re.compile(r"^(?:static\s+)?(?:constexpr|const)\s+[\w:<> ]+?\s+([A-Z][A-Z0-9_]*[A-Z0-9])\s*[=\[{]"),
]
TEXT_ASSERT = re.compile(r"\b(expect|assert\w*|EXPECT_\w+|ASSERT_\w+|REQUIRE|CHECK)\s*\(")
TEXT_TEST_BLOCK = re.compile(r"^\s*(?:(?:it|test|describe)\s*\(\s*['\"`]|@Test\b|TEST(?:_F)?\s*\(|TEST_CASE\s*\()")
TEXT_APP = re.compile(r"\bexpress\s*\(\s*\)|\bcreateServer\s*\(|SpringApplication\.run\s*\(|\bnew\s+Koa\s*\(|\bfastify\s*\(")
TEXT_ROUTER = re.compile(r"\bexpress\.Router\s*\(|\bRouter\s*\(\s*\)|@RestController\b|@Controller\b")
TEXT_DB = re.compile(r"\borg\.springframework\.(jdbc|data)\b")
COMMENT_START = ("//", "/*", "*")


def decode(data: bytes) -> str:
    """Text of a source file, honouring a Python coding cookie; never fails."""
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        return data.decode(encoding)
    except (SyntaxError, UnicodeDecodeError, LookupError):
        return data.decode("utf-8", errors="replace")


def split_lines(text: str) -> list[str]:
    """Split like Python and the code viewer: \\r\\n, \\r, and \\n."""
    lines = re.split(r"\r\n|\r|\n", text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _matches(name: str, vocabulary: set[str]) -> bool:
    """`name` is in the vocabulary, or starts with an entry followed by `.` or `/`."""
    if name in vocabulary:
        return True
    return any(name.startswith(v + ".") or name.startswith(v + "/") for v in vocabulary)


# ---- per-file signals from the text --------------------------------------------------------


@dataclass
class Signals:
    imports: list[tuple[str, int]] = field(default_factory=list)  # (module or library, line)
    env_reads: list[int] = field(default_factory=list)
    constants: list[tuple[str, int, int]] = field(default_factory=list)  # (name, start, end)
    asserts: list[int] = field(default_factory=list)
    test_blocks: list[int] = field(default_factory=list)
    sql: list[tuple[int, int]] = field(default_factory=list)
    apps: list[tuple[str, int]] = field(default_factory=list)  # (what, line)
    routers: list[tuple[str, int]] = field(default_factory=list)
    renders: list[int] = field(default_factory=list)
    model_marks: list[tuple[str, int]] = field(default_factory=list)


def _dotted(node: ast.AST) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def python_signals(text: str) -> Signals:
    s = Signals()
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return s
    for stmt in tree.body:
        targets: list[ast.expr] = []
        if isinstance(stmt, ast.Assign):
            targets = stmt.targets
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            targets = [stmt.target]
        names = [t.id for t in targets if isinstance(t, ast.Name)]
        if names and len(names) == len(targets) and all(CONSTANT_NAME.match(n) for n in names):
            s.constants.append((names[0], stmt.lineno, stmt.end_lineno or stmt.lineno))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            s.imports += [(a.name, node.lineno) for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            s.imports.append((node.module, node.lineno))
            s.imports += [(f"{node.module}.{a.name}", node.lineno) for a in node.names if a.name != "*"]
        elif isinstance(node, ast.Assert):
            s.asserts.append(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr in ("environ", "getenv") and _dotted(node.value) == "os":
            s.env_reads.append(node.lineno)
        elif isinstance(node, ast.Call):
            name = _dotted(node.func) or ""
            last = name.rsplit(".", 1)[-1]
            if last in ("getenv", "load_dotenv", "dotenv_values") and name != "os.getenv":
                s.env_reads.append(node.lineno)
            elif last.startswith("assert") and isinstance(node.func, ast.Attribute):
                s.asserts.append(node.lineno)  # self.assertEqual, mock.assert_called_once
            elif last in APP_FACTORIES:
                s.apps.append((f"a {last} app", node.lineno))
            elif last in ROUTER_FACTORIES:
                s.routers.append((f"an {last}" if last[0] in "AEIOU" else f"a {last}", node.lineno))
            elif last in RENDER_CALLS:
                s.renders.append(node.lineno)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and SQL.search(node.value):
            s.sql.append((node.lineno, node.end_lineno or node.lineno))
    s.env_reads = sorted(set(s.env_reads))
    s.asserts = sorted(set(s.asserts))
    s.sql = sorted(set(s.sql))
    return s


def text_signals(text: str, libraries: list[tuple[str, int]]) -> Signals:
    """Signals for tree-sitter languages: imports come from the analysis, the rest from line patterns."""
    s = Signals(imports=list(libraries))
    for n, line in enumerate(split_lines(text), start=1):
        stripped = line.lstrip()
        if not stripped or stripped.startswith(COMMENT_START):
            continue
        if TEXT_ENV.search(line):
            s.env_reads.append(n)
        for pattern in TEXT_CONSTANTS:
            m = pattern.search(line)
            if m:
                s.constants.append((m.group(1), n, n))
                break
        if TEXT_TEST_BLOCK.search(line):
            s.test_blocks.append(n)
        elif TEXT_ASSERT.search(line):
            s.asserts.append(n)
        if SQL.search(line):
            s.sql.append((n, n))
        m = TEXT_APP.search(line)
        if m:
            s.apps.append((f"a server ({m.group(0).strip()})", n))
        m = TEXT_ROUTER.search(line)
        if m:
            s.routers.append((m.group(0).strip(), n))
        m = MODEL_ANNOTATIONS.search(line)
        if m:
            s.model_marks.append((m.group(0), n))
        m = TEXT_DB.search(line)
        if m:
            s.imports.append((m.group(0), n))
    return s


# ---- assembling one file ------------------------------------------------------------------


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _names(items: list[str], limit: int = MAX_NAMES) -> str:
    """'A, B and C', or 'A, B, C and 2 more' when the list is long."""
    if len(items) <= limit:
        return _join(items)
    return ", ".join(items[:limit]) + f" and {len(items) - limit} more"


def _lines_text(lines: list[int]) -> str:
    shown = ", ".join(str(n) for n in lines[:4])
    more = f" and {len(lines) - 4} more" if len(lines) > 4 else ""
    return f"line {shown}" if len(lines) == 1 else f"lines {shown}{more}"


def _ev(role: str, text: str, start: int | None = None, end: int | None = None) -> dict[str, Any]:
    return {"role": role, "text": text, "start_line": start, "end_line": end if end is not None else start}


TYPE_NOUNS = {"class": ("class", "classes"), "struct": ("struct", "structs"), "interface": ("interface", "interfaces")}


def type_count(items: list[dict[str, Any]]) -> str:
    """'3 classes', '2 structs', '1 interface', or '4 types' when the kinds are mixed."""
    kinds = {(c.get("type_kind") or c.get("details", {}).get("type_kind") or "class") for c in items}
    one, many = TYPE_NOUNS.get(kinds.pop(), ("type", "types")) if len(kinds) == 1 else ("type", "types")
    return _plural(len(items), one, many)


def _top_level(c: dict[str, Any]) -> bool:
    """Not nested in another class or function (tree-sitter languages mark nesting in the qualname)."""
    d = c["details"]
    return not d.get("parent_class") and not d.get("parent_function") and "." not in d.get("qualname", "")


def _short_name(qualname: str) -> str:
    return qualname.replace("::", ".").rsplit(".", 1)[-1]


def _is_data_class(c: dict[str, Any]) -> bool:
    """Holds data: a struct or empty interface, or a class whose methods are all constructors,
    accessors, and dunder helpers, with at least two attributes."""
    d = c["details"]
    methods = [m["name"] for m in d.get("methods", [])]
    kind = d.get("type_kind")
    if kind == "struct" or (kind == "interface" and not methods):
        return True
    attrs = len(d.get("class_attributes", [])) + len(d.get("instance_attributes", []))
    own = _short_name(d.get("qualname", c["name"]))
    data_like = all(m in DATA_METHODS or m == own or ACCESSOR.match(m) for m in methods)
    return data_like and attrs >= 2


def describe_file(
    path: str,
    language: str,
    line_count: int,
    findings: list[dict[str, Any]],
    depends_on: list[dict[str, Any]],
    used_by: list[dict[str, Any]],
    libraries: list[dict[str, Any]],
    signals: Signals,
) -> dict[str, Any]:
    """Role, evidence, definitions, links, and the fallback purpose sentence for one file."""
    base = posixpath.basename(path)
    stem = base.split(".")[0].lower()
    folders = {p.lower() for p in path.split("/")[:-1]}

    classes = [f for f in findings if f["kind"] == "class"]
    functions = [f for f in findings if f["kind"] == "function"]
    methods = [f for f in functions if f["details"].get("is_method")]
    standalone = [f for f in functions if not f["details"].get("is_method")]
    top_functions = [f for f in standalone if not f["details"].get("parent_function")]
    entries = [f for f in findings if f["kind"] == "entry_point"]
    components = [f for f in findings if f["kind"] == "component"]
    test_named = [f for f in standalone + methods if _short_name(f["details"].get("qualname", f["name"])).lower().startswith("test")]

    found: dict[str, list[dict[str, Any]]] = {}

    def add(role: str, text: str, start: int | None = None, end: int | None = None) -> None:
        found.setdefault(role, []).append(_ev(role, text, start, end))

    imports = signals.imports

    # Tests
    if TEST_FILE.match(base):
        add("tests", f"The file name {base} follows a test naming convention.")
    elif folders & TEST_DIRS:
        add("tests", f"It sits in a {sorted(folders & TEST_DIRS)[0]}/ folder.")
    for name, line in imports:
        if _matches(name, TEST_LIBS):
            add("tests", f"It imports the test framework {name}.", line)
            break
    if test_named:
        add("tests", f"It defines {_plural(len(test_named), 'test function', 'test functions')}: "
                     f"{_names([_short_name(f['details']['qualname']) for f in test_named])}.",
            test_named[0]["start_line"], test_named[0]["end_line"])
    if signals.test_blocks:
        add("tests", f"It has {_plural(len(signals.test_blocks), 'test block', 'test blocks')} at {_lines_text(signals.test_blocks)}.",
            signals.test_blocks[0])
    if len(signals.asserts) >= 3:
        add("tests", f"It has {_plural(len(signals.asserts), 'assertion', 'assertions')} at {_lines_text(signals.asserts)}.",
            signals.asserts[0])
    tests_ok = "tests" in found and (
        TEST_FILE.match(base) is not None
        or any(e["text"].startswith("It imports the test") for e in found["tests"])
        or (bool(folders & TEST_DIRS) and (test_named or signals.test_blocks or signals.asserts))
        or (len(signals.asserts) >= 3 and (test_named or signals.test_blocks))
    )

    # Entry point (strong evidence: the program starts here)
    for e in entries:
        if e["details"].get("concept") in MAIN_ENTRIES:
            add("entry_point", e["details"].get("evidence") or f"{e['name']} starts the program.", e["start_line"], e["end_line"])
    for what, line in signals.apps:
        add("entry_point", f"It creates {what}, which the program is started from.", line)
    entry_named = stem in ENTRY_NAMES

    # API layer
    for e in entries:
        if e["details"].get("concept") in ROUTE_ENTRIES:
            add("api", f"It handles the web route {e['name']}.", e["start_line"], e["end_line"])
    for what, line in signals.routers:
        add("api", f"It defines {what}, which groups web routes.", line)

    # Data models
    strong_models: list[dict[str, Any]] = []
    imports_sqlalchemy = any(_matches(n, {"sqlalchemy", "flask_sqlalchemy"}) for n, _ in imports)
    for c in classes:
        d = c["details"]
        bases = [b.rsplit(".", 1)[-1] for b in d.get("bases", [])]
        model_base = next((b for b in bases if b in MODEL_BASES or (b == "Base" and imports_sqlalchemy)), None)
        name = d.get("qualname", c["name"])
        if d.get("is_dataclass"):
            strong_models.append(_ev("models", f"{name} is a dataclass.", c["start_line"], c["end_line"]))
        elif model_base:
            strong_models.append(_ev("models", f"{name} is based on {model_base}, a data model base.", c["start_line"], c["end_line"]))
        elif any(MODEL_ANNOTATIONS.match(a) for a in d.get("decorators", [])):
            mark = next(a for a in d.get("decorators", []) if MODEL_ANNOTATIONS.match(a))
            strong_models.append(_ev("models", f"{name} is marked {mark.split('(')[0]}.", c["start_line"], c["end_line"]))
        elif _is_data_class(c):
            what = d.get("type_kind") if d.get("type_kind") in ("struct", "interface") else "class"
            strong_models.append(_ev("models", f"{name} is a {what} that mainly holds data.", c["start_line"], c["end_line"]))
    for mark, line in signals.model_marks:
        if not any(e["start_line"] is not None and e["start_line"] <= line <= (e["end_line"] or line) for e in strong_models):
            strong_models.append(_ev("models", f"It uses the data model marker {mark}.", line))
    models_strong = bool(strong_models) and len(strong_models) * 2 >= max(len(classes), 1)
    top_classes = [c for c in classes if _top_level(c)]
    models_weak = len(top_classes) >= 2 and not top_functions
    if models_strong:
        found["models"] = strong_models
    elif models_weak:
        found["models"] = [_ev("models", f"It defines {type_count(top_classes)} "
                                         f"({_names([c['name'] for c in top_classes])}) and no standalone functions.",
                               top_classes[0]["start_line"], top_classes[0]["end_line"])]
        if stem in MODEL_NAMES:
            add("models", f"The file is named {base}, a common name for data models.")

    # Database access
    for name, line in imports:
        if _matches(name, DB_LIBS):
            add("database", f"It imports the database library {name}.", line)
            break
    if signals.sql:
        a, b = signals.sql[0]
        more = f", and {len(signals.sql) - 1} more" if len(signals.sql) > 1 else ""
        add("database", f"It contains an SQL statement at {_lines_text([a]) if a == b else f'lines {a}-{b}'}{more}.", a, b)

    # UI and views
    for c in components[:MAX_EVIDENCE]:
        add("ui", f"It defines the UI component {c['name']}.", c["start_line"], c["end_line"])
    for name, line in imports:
        if _matches(name, UI_LIBS):
            add("ui", f"It imports the UI library {name}.", line)
            break
    if signals.renders and not components:
        add("ui", f"It renders templates at {_lines_text(signals.renders)}.", signals.renders[0])

    # Configuration
    config_named = stem in CONFIG_NAMES
    if signals.env_reads:
        add("config", f"It reads environment variables at {_lines_text(signals.env_reads)}.", signals.env_reads[0])
    for c in classes:
        if any(b.rsplit(".", 1)[-1] in CONFIG_BASES for b in c["details"].get("bases", [])):
            add("config", f"{c['name']} is a settings class.", c["start_line"], c["end_line"])
    if signals.constants:
        names = [n for n, _, _ in signals.constants]
        first = signals.constants[0]
        add("config", f"It defines {_plural(len(names), 'constant', 'constants')}: {_names(names)}.", first[1], first[2])
    n_constants = len(signals.constants)
    config_ok = "config" in found and (
        len(signals.env_reads) >= 2
        or (signals.env_reads and (n_constants >= 1 or config_named or len(functions) <= 2))
        or any(e["text"].endswith("is a settings class.") for e in found["config"])
        or (n_constants >= 3 and n_constants >= len(functions))
        or (config_named and n_constants >= 1)
    )
    if config_ok and config_named:
        add("config", f"The file is named {base}, a common name for configuration.")

    # Utilities: small standalone helpers and no classes
    if top_functions and not classes:
        sizes = [f["end_line"] - f["start_line"] + 1 for f in top_functions]
        average = sum(sizes) / len(sizes)
        utility_named = stem in UTILITY_NAMES
        if average <= 30 and (len(top_functions) >= 2 or utility_named):
            add("utilities", f"It defines {_plural(len(top_functions), 'standalone function', 'standalone functions')} "
                             f"averaging {round(average)} lines, and no classes.",
                top_functions[0]["start_line"], top_functions[-1]["end_line"])
            if utility_named:
                add("utilities", f"The file is named {base}, a common name for helpers.")

    # Choose: the strongest evidence first; a name on its own counts for an entry point only last.
    order: list[tuple[str, bool]] = [
        ("tests", tests_ok),
        ("entry_point", "entry_point" in found),
        ("api", "api" in found),
        ("models", models_strong),
        ("database", "database" in found),
        ("ui", "ui" in found),
        ("config", config_ok),
        ("models", models_weak),
        ("utilities", "utilities" in found),
    ]
    role = next((r for r, ok in order if ok), None)
    if role is None and entry_named:
        role = "entry_point"
        found["entry_point"] = [_ev("entry_point", f"The file is named {base}, a common name for a program's starting file.")]
    if role is None:
        role = "general" if (classes or functions or entries) else "other"
    evidence = found.get(role, [])[:MAX_EVIDENCE]
    if role == "general":
        evidence = [_ev("general", "No role has enough evidence, so none is guessed.")]
    elif role == "other":
        evidence = [_ev("other", "It defines no functions or classes.")]
    also = [r for r, ok in order if ok and r != role]
    also = list(dict.fromkeys(also))

    key_items = sorted(
        [c for c in classes if _top_level(c)]
        + [f for f in top_functions if not f["details"].get("parent_class")]
        + components,
        key=lambda f: f["start_line"],
    )
    key_items = list({f["id"]: f for f in key_items}.values())

    info = {
        "path": path,
        "language": language,
        "lines": line_count,
        "role": role,
        "role_label": ROLES[role],
        "evidence": evidence,
        "also_matches": [{"role": r, "role_label": ROLES[r]} for r in also],
        "classes": [{"id": c["id"], "name": c["details"].get("qualname", c["name"]), "type_kind": c["details"].get("type_kind") or "class",
                     "start_line": c["start_line"], "end_line": c["end_line"]} for c in classes],
        "functions": [{"id": f["id"], "name": f["details"].get("qualname", f["name"]), "start_line": f["start_line"],
                       "end_line": f["end_line"], "is_method": bool(f["details"].get("is_method"))} for f in functions],
        "class_count": len(classes),
        "function_count": len(functions),
        "method_count": len(methods),
        "standalone_function_count": len(standalone),
        "key_items": [{"id": f["id"], "kind": f["kind"], "name": f["details"].get("qualname", f["name"]),
                       "start_line": f["start_line"], "end_line": f["end_line"]} for f in key_items[:10]],
        "constants": [n for n, _, _ in signals.constants],
        "depends_on": depends_on,
        "used_by": used_by,
        "libraries": libraries,
        "entry_points": [{"id": e["id"], "name": e["name"], "concept": e["details"].get("concept"),
                          "start_line": e["start_line"], "end_line": e["end_line"]} for e in entries],
    }
    info["purpose"] = fallback_purpose(info)
    return info


def fallback_purpose(info: dict[str, Any]) -> str:
    """A purpose sentence from facts only, e.g. 'Defines 3 classes (Library, Book, Member) and
    5 functions. Used by app.py and search.py.' Shown when the AI is unavailable."""
    classes = [c["name"] for c in info["classes"]]
    n_methods = info["method_count"]
    n_functions = info["standalone_function_count"]
    if classes:
        defines = f"Defines {type_count(info['classes'])} ({_names(classes)})"
        if n_methods and n_functions:
            defines += f" with {_plural(n_methods, 'method', 'methods')}, and {_plural(n_functions, 'function', 'functions')}."
        elif n_methods:
            defines += f" with {_plural(n_methods, 'method', 'methods')}."
        elif n_functions:
            defines += f" and {_plural(n_functions, 'function', 'functions')}."
        else:
            defines += "."
    elif n_functions or n_methods:
        parts = [_plural(n, one, many) for n, one, many in ((n_functions, "function", "functions"), (n_methods, "method", "methods")) if n]
        defines = f"Defines {_join(parts)}."
    elif info.get("constants"):
        names = info["constants"]
        defines = f"Defines {_plural(len(names), 'constant', 'constants')} ({_names(names)}) and no functions or classes."
    else:
        defines = "Defines no functions or classes."
    sentences = [defines]
    mains = [e for e in info["entry_points"] if e["concept"] in MAIN_ENTRIES]
    routes = [e for e in info["entry_points"] if e["concept"] in ROUTE_ENTRIES]
    if mains:
        e = mains[0]
        lines = f"line {e['start_line']}" if e["start_line"] == e["end_line"] else f"lines {e['start_line']}-{e['end_line']}"
        sentences.append(f"The program can start here ({lines}).")
    if routes:
        sentences.append(f"Handles {_plural(len(routes), 'web route', 'web routes')} ({_names([e['name'] for e in routes], 2)}).")
    if info["depends_on"]:
        sentences.append(f"Depends on {_names([d['file'] for d in info['depends_on']])}.")
    if info["used_by"]:
        sentences.append(f"Used by {_names([u['file'] for u in info['used_by']])}.")
    return " ".join(sentences)


# ---- the whole project ----------------------------------------------------------------------


def describe_files(analysis: dict[str, Any], read_text: Callable[[str], str | None]) -> dict[str, dict[str, Any]]:
    """{path: file info} for every analyzed file. `read_text` returns a file's text (or None)."""
    by_file: dict[str, list[dict[str, Any]]] = {}
    for f in analysis["findings"]:
        by_file.setdefault(f["file"], []).append(f)

    depends: dict[str, list[dict[str, Any]]] = {}
    users: dict[str, list[dict[str, Any]]] = {}
    for e in analysis["graph"]["edges"]:
        if e["kind"] != "imports":
            continue
        src, dst = e["source"].removeprefix("file:"), e["target"].removeprefix("file:")
        if src == dst:
            continue
        depends.setdefault(src, []).append({"file": dst, "lines": sorted(e["lines"])})
        users.setdefault(dst, []).append({"file": src, "lines": sorted(e["lines"])})

    libraries: dict[str, list[dict[str, Any]]] = {}
    occurrences: dict[str, list[tuple[str, int]]] = {}
    for lib in analysis["external_libraries"]:
        for path in lib["files"]:
            libraries.setdefault(path, []).append({"name": lib["name"], "stdlib": bool(lib["stdlib"])})
        for o in lib.get("occurrences", []):
            occurrences.setdefault(o["file"], []).append((lib["name"], o["line"]))

    out: dict[str, dict[str, Any]] = {}
    for f in analysis["files"]:
        path = f["path"]
        language = f.get("language") or "python"
        text = read_text(path) or ""
        signals = python_signals(text) if language == "python" else text_signals(text, occurrences.get(path, []))
        out[path] = describe_file(
            path,
            language,
            f["lines"],
            by_file.get(path, []),
            sorted(depends.get(path, []), key=lambda d: d["file"]),
            sorted(users.get(path, []), key=lambda d: d["file"]),
            sorted(libraries.get(path, []), key=lambda lib: (lib["stdlib"], lib["name"])),
            signals,
        )
    return out
