"""JavaScript and TypeScript (.js .jsx .mjs .cjs .ts .tsx .mts .cts).

One adapter serves both so calls and imports resolve across .js and .ts files; each file still
reports its own language. Grammars: tree-sitter-language-pack "javascript" (handles JSX),
"typescript", and "tsx".
"""

from __future__ import annotations

import json
import posixpath
import re
from pathlib import Path
from typing import Any

from app.analyzer.context import concept_finding
from app.analyzer.languages.base import FileRecord
from app.analyzer.languages.treesitter import FileFacts, LanguageConfig, Node, Source, last_segment, walk
from app.analyzer.models import Finding
from app.analyzer.parser import SKIP_DIRS

JS_EXTENSIONS = (".js", ".jsx", ".mjs", ".cjs")
TS_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts")
RESOLVE_ORDER = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
JSX_NODES = {"jsx_element", "jsx_self_closing_element", "jsx_fragment"}
HTTP_METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "all"}
PROMISE_STATICS = {"Promise.all", "Promise.allSettled", "Promise.race", "Promise.any", "Promise.resolve", "Promise.reject"}


def _unquote(text: str) -> str:
    m = re.match(r"""^(["'`])(.*)\1$""", text.strip(), re.S)
    return m.group(2) if m else text.strip()


def import_module(node: Node, src: Source) -> str | None:
    """import x from "m"; export { a } from "m"; require("m"); import("m")."""
    if node.type in ("import_statement", "export_statement"):
        source = node.child_by_field_name("source")
        return _unquote(src.text(source)) if source is not None else None
    if node.type == "call_expression":
        fn = node.child_by_field_name("function")
        if fn is None or not (src.text(fn) == "require" or fn.type == "import"):
            return None
        args = node.child_by_field_name("arguments")
        first = args.named_children[0] if args is not None and args.named_children else None
        if first is not None and first.type == "string":
            return _unquote(src.text(first))
    return None


def resolve_path(target: str, paths: set[str]) -> str | None:
    """A project file for an import path, trying TypeScript and JavaScript extensions and index files."""
    target = posixpath.normpath(target)
    if target.startswith("../"):
        return None  # outside the project
    stem, ext = posixpath.splitext(target)
    candidates = [target]
    if ext in JS_EXTENSIONS:  # TypeScript ESM imports "./x.js" for a file named x.ts
        candidates += [stem + e for e in (".ts", ".tsx", ".mts", ".cts")]
    candidates += [target + e for e in RESOLVE_ORDER] + [f"{target}/index{e}" for e in RESOLVE_ORDER]
    return next((c for c in candidates if c in paths), None)


def resolve_import(module: str, from_path: str, paths: set[str]) -> str | None:
    if not module.startswith("."):
        return None  # a package from node_modules, not a project file
    return resolve_path(posixpath.join(posixpath.dirname(from_path), module), paths)


def is_async(node: Node, src: Source) -> bool:
    return any(not c.is_named and c.type == "async" for c in node.children)


def _record(ff: FileFacts) -> FileRecord:
    return FileRecord(ff.source.path, ff.source.lines.line_count, ff.source.language)


def components(ff: FileFacts) -> list[Finding]:
    """React components: capitalized functions that return JSX, and classes extending Component."""
    out = []
    f = _record(ff)
    for fn in ff.functions:
        if not fn.name[:1].isupper() or fn.is_method:
            continue
        if not any(n.type in JSX_NODES for n in walk(fn.node)):
            continue
        hooks = sorted({last_segment(c["name"]) for c in fn.calls if re.fullmatch(r"use[A-Z]\w*", last_segment(c["name"]))})
        children = sorted({c["name"] for c in fn.calls if c["name"][:1].isupper()})
        text = f"{fn.qualname} is a React function component: it returns JSX"
        if hooks:
            text += f" and uses {', '.join(hooks)}"
        out.append(concept_finding("component", "function_component", f, fn.start_line, fn.end_line, name=fn.qualname,
                                   evidence=text + ".", function_id=fn.id,
                                   props=fn.params[0]["name"] if fn.params else None, hooks=hooks, renders=children))
    for c in ff.classes:
        if any(last_segment(b) in ("Component", "PureComponent") for b, rel in c.bases if rel == "extends"):
            render = next((m for m in c.methods if m.name == "render"), None)
            out.append(concept_finding("component", "class_component", f, c.start_line, c.end_line, name=c.qualname,
                                       evidence=f"{c.qualname} is a React class component"
                                       + (f" with render() on line {render.start_line}." if render else "."),
                                       class_id=c.id, hooks=[], renders=[]))
    return out


def express_routes(ff: FileFacts) -> list[Finding]:
    """app.get("/path", handler) where app = express() or a Router() in the same file."""
    src = ff.source
    root = ff.tree.root_node
    apps: set[str] = set()
    for n in walk(root):
        if n.type == "variable_declarator":
            value, name = n.child_by_field_name("value"), n.child_by_field_name("name")
            if value is not None and name is not None and value.type == "call_expression":
                callee = re.sub(r"\s+", "", src.text(value.child_by_field_name("function") or value))
                if re.fullmatch(r"(express|express\.Router|Router|require\(['\"]express['\"]\)(\.Router)?)", callee):
                    apps.add(src.text(name))
    if not apps:
        return []
    by_name = {fn.name: fn for fn in ff.functions}
    out = []
    f = _record(ff)
    for n in walk(root):
        if n.type != "call_expression":
            continue
        callee = n.child_by_field_name("function")
        if callee is None or callee.type != "member_expression":
            continue
        obj, prop = callee.child_by_field_name("object"), callee.child_by_field_name("property")
        if obj is None or prop is None or src.text(obj) not in apps or src.text(prop) not in HTTP_METHODS:
            continue
        args = n.child_by_field_name("arguments")
        items = [a for a in (args.named_children if args is not None else []) if a.type != "comment"]
        if not items or items[0].type != "string":
            continue
        path = _unquote(src.text(items[0]))
        if not path.startswith("/"):
            continue
        method = src.text(prop).upper()
        handler = by_name.get(src.text(items[-1])) if items[-1].type == "identifier" else None
        start, end = src.span(n.parent if n.parent is not None and n.parent.type == "expression_statement" else n)
        out.append(concept_finding(
            "entry_point", "route", f, start, end, name=f"{method} {path}",
            evidence=f"{src.text(obj)}.{src.text(prop)}() handles {method} requests to {path} (Express).",
            function_id=handler.id if handler else None, methods=[method], path=path, framework="Express",
        ))
    return out


def promises(ff: FileFacts) -> list[Finding]:
    out = []
    f = _record(ff)
    for fn in ff.functions:
        uses = [(c["name"], c["line"]) for c in fn.calls
                if c["name"] in PROMISE_STATICS or c["name"].endswith((".then", ".finally"))]
        uses += [("new Promise", ff.source.span(n)[0]) for n in walk(fn.node)
                 if n.type == "new_expression" and ff.source.text(n.child_by_field_name("constructor") or n) == "Promise"]
        if uses:
            name, line = sorted(uses, key=lambda u: u[1])[0]
            out.append(concept_finding("algorithm", "promise", f, fn.start_line, fn.end_line, name=fn.qualname,
                                       evidence=f"{fn.qualname} works with promises ({name} on line {line}).",
                                       function_id=fn.id, lines=sorted({u[1] for u in uses})))
    return out


def extra_findings(ff: FileFacts, cfg: LanguageConfig) -> list[Finding]:
    return components(ff) + express_routes(ff) + promises(ff)


def package_entry_points(root: Path, files: list[FileFacts], cfg: LanguageConfig) -> list[Finding]:
    """Files named by package.json "main", "module", "bin", or a `node <file>` start script."""
    by_path = {ff.source.path: ff for ff in files}
    paths = set(by_path)
    out: list[Finding] = []
    seen: set[str] = set()
    for pkg in sorted(root.rglob("package.json")):
        rel_parts = pkg.relative_to(root).parts
        if any(part in SKIP_DIRS for part in rel_parts[:-1]):
            continue
        try:
            data: dict[str, Any] = json.loads(pkg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        base = pkg.parent.relative_to(root).as_posix()
        base = "" if base == "." else base
        named: list[tuple[str, str]] = []
        for key in ("main", "module"):
            if isinstance(data.get(key), str):
                named.append((f'"{key}"', data[key]))
        bins = data.get("bin")
        if isinstance(bins, str):
            named.append(('"bin"', bins))
        elif isinstance(bins, dict):
            named.extend((f'"bin" ({k})', v) for k, v in bins.items() if isinstance(v, str))
        start = (data.get("scripts") or {}).get("start") if isinstance(data.get("scripts"), dict) else None
        if isinstance(start, str):
            m = re.search(r"\b(?:node|ts-node|tsx|nodemon)\s+([\w./@-]+)", start)
            if m:
                named.append(('the "start" script', m.group(1)))
        pkg_rel = pkg.relative_to(root).as_posix()
        for how, target in named:
            resolved = resolve_path(posixpath.join(base, target) if base else target, paths)
            if resolved is None or resolved in seen:
                continue
            seen.add(resolved)
            ff = by_path[resolved]
            calls = [{"name": c["name"], "line": c["line"], "target": c["target"]} for c in ff.module_calls]
            runs = [c["name"] for c in calls if c["target"]]
            out.append(concept_finding(
                "entry_point", "package_main", FileRecord(resolved, ff.source.lines.line_count, ff.source.language),
                1, max(ff.source.lines.line_count, 1), name=f"{resolved} ({pkg_rel})",
                evidence=f"{pkg_rel} names {resolved} as {how}"
                + (f"; it calls {', '.join(dict.fromkeys(runs))} when it starts." if runs else "."),
                calls=calls, package=pkg_rel,
            ))
    return out


CONFIG = LanguageConfig(
    name="javascript",
    label="JavaScript and TypeScript",
    extensions=JS_EXTENSIONS + TS_EXTENSIONS,
    grammar="javascript",
    grammar_by_extension={".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "tsx"},
    language_by_extension={
        **{e: ("javascript", "JavaScript") for e in JS_EXTENSIONS},
        **{e: ("typescript", "TypeScript") for e in TS_EXTENSIONS},
    },
    extra_files=("package.json",),
    function_nodes=frozenset({"function_declaration", "generator_function_declaration", "function_expression",
                              "function", "generator_function", "arrow_function"}),
    method_nodes=frozenset({"method_definition", "abstract_method_signature"}),
    class_nodes=frozenset({"class_declaration", "class", "abstract_class_declaration"}),
    interface_nodes=frozenset({"interface_declaration"}),
    call_nodes=frozenset({"call_expression", "jsx_self_closing_element", "jsx_opening_element"}),
    import_nodes=frozenset({"import_statement", "export_statement", "call_expression"}),
    branch_nodes=frozenset({"if_statement", "for_statement", "for_in_statement", "while_statement", "do_statement",
                            "switch_case", "catch_clause", "ternary_expression"}),
    boolean_nodes=frozenset({"binary_expression"}),
    catch_nodes=frozenset({"catch_clause"}),
    string_nodes=frozenset({"string"}),
    decorator_nodes=frozenset({"decorator"}),
    field_nodes=frozenset({"field_definition", "public_field_definition"}),
    assignment_nodes={
        "variable_declarator": ("name",),
        "assignment_expression": ("left",),
        "pair": ("key",),
        "public_field_definition": ("name",),
        "field_definition": ("property",),
    },
    parameter_fields=("parameters", "parameter"),
    return_fields=("return_type",),
    export_nodes=frozenset({"export_statement"}),
    await_nodes=frozenset({"await_expression"}),
    base_nodes={"class_heritage": "extends", "extends_clause": "extends", "implements_clause": "implements",
                "extends_type_clause": "extends"},
    modifier_nodes=frozenset({"accessibility_modifier", "override_modifier"}),
    data_structures={
        "Map": ("dict", None), "WeakMap": ("dict", None), "ReadonlyMap": ("dict", None),
        "Set": ("set", None), "WeakSet": ("set", None), "ReadonlySet": ("set", None),
        "Array": ("list", None), "ReadonlyArray": ("list", None),
    },
    structure_nodes=frozenset({"new_expression", "generic_type"}),
    node_structures={"array": ("list", None, False), "array_type": ("list", None, False), "object": ("dict", None, True)},
    role_rules=(
        ("list", frozenset({"push", "shift"}), "queue", None),
        ("list", frozenset({"push", "pop"}), "stack", None),
        ("set", frozenset({"has", "add"}), "visited set", "visit"),
        ("set", frozenset({"has", "add"}), "visited set", "seen"),
        ("dict", frozenset({"get", "set"}), "cache", "cache"),
        ("dict", frozenset({"get", "set"}), "cache", "memo"),
    ),
    sorting_calls=frozenset({"sort", "toSorted"}),
    builtin_receivers=frozenset({"Math", "JSON", "console", "Object", "Array", "Number", "String", "Date", "Promise",
                                 "Reflect", "Symbol", "document", "window", "process", "globalThis"}),
    builtin_methods=frozenset({"push", "pop", "shift", "unshift", "add", "get", "set", "has", "delete", "clear",
                               "map", "filter", "forEach", "reduce", "find", "some", "every", "includes", "indexOf",
                               "keys", "values", "entries", "slice", "splice", "concat", "join", "split", "sort",
                               "then", "catch", "finally", "json", "send", "toString", "trim", "replace", "log"}),
    import_module=import_module,
    resolve_import=resolve_import,
    is_async=is_async,
    extra_findings=extra_findings,
    project_findings=package_entry_points,
)
