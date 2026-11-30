"""Java (.java). Grammar: tree-sitter-language-pack "java".

Covers classes, interfaces, enums, records, abstract classes, extends/implements, @Override,
access modifiers, the java.util collections, empty catch blocks, `public static void main`, and
Spring MVC annotations (@GetMapping and friends) as routes. Calls are matched by name.
"""

from __future__ import annotations

import posixpath
import re

from app.analyzer.context import concept_finding
from app.analyzer.languages.base import FileRecord
from app.analyzer.languages.treesitter import FileFacts, LanguageConfig, Node, Source, last_segment, walk
from app.analyzer.models import Finding

ROUTE_ANNOTATIONS = {
    "GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT", "DeleteMapping": "DELETE",
    "PatchMapping": "PATCH", "RequestMapping": None,
}
CONTROLLER_ANNOTATIONS = {"RestController", "Controller"}
STANDARD_PACKAGES = {"java", "javax", "jdk"}


def function_name(node: Node, src: Source) -> str | None:
    """A record's compact constructor `P { ... }` has no name of its own; it is the record's."""
    if node.type != "compact_constructor_declaration":
        return None
    parent = node.parent
    while parent is not None and parent.type != "record_declaration":
        parent = parent.parent
    name = parent.child_by_field_name("name") if parent is not None else None
    return src.text(name) if name is not None else None


def import_module(node: Node, src: Source) -> str | None:
    """`import java.util.List;` -> "java.util.List"; `import java.util.*;` -> "java.util.*"."""
    text = re.sub(r"\s+", " ", src.text(node)).strip().rstrip(";").strip()
    text = re.sub(r"^import\s+(static\s+)?", "", text)
    return text.replace(" ", "") or None


def resolve_import(module: str, from_path: str, paths: set[str]) -> str | None:
    """A project file for an import, by the Java convention that package com.a.B lives in com/a/B.java.
    Returns "" for a wildcard import of a project package (no single file), None for libraries."""
    parts = module.split(".")
    if parts[-1] == "*":
        folder = "/".join(parts[:-1])
        return "" if any(posixpath.dirname(p) == folder or posixpath.dirname(p).endswith("/" + folder) for p in paths) else None
    for end in (len(parts), len(parts) - 1):  # a class, or a static member of a class
        if end < 1:
            continue
        suffix = "/".join(parts[:end]) + ".java"
        found = sorted(p for p in paths if p == suffix or p.endswith("/" + suffix))
        if found:
            return found[0]
    return None


def library(module: str) -> tuple[str, bool] | None:
    parts = [p for p in module.split(".") if p != "*"]
    if not parts:
        return None
    return ".".join(parts[:2]), parts[0] in STANDARD_PACKAGES


def _record(ff: FileFacts) -> FileRecord:
    return FileRecord(ff.source.path, ff.source.lines.line_count, ff.source.language)


def _annotations(node: Node, src: Source) -> list[tuple[str, Node]]:
    """(simple name, annotation node) for the annotations in a declaration's modifier list."""
    out = []
    for child in node.children:
        if child.type != "modifiers":
            continue
        for a in child.children:
            if a.type in ("annotation", "marker_annotation"):
                name = a.child_by_field_name("name")
                if name is not None:
                    out.append((last_segment(src.text(name)), a))
    return out


def _string(node: Node, src: Source) -> str | None:
    if node.type != "string_literal":
        return None
    text = src.text(node)
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] == '"' else None


def _mapping(annotation: Node, src: Source) -> tuple[str | None, list[str]]:
    """(path, HTTP methods) from @GetMapping("/x"), @RequestMapping(value = "/x", method = RequestMethod.POST)."""
    args = annotation.child_by_field_name("arguments")
    if args is None:
        return None, []
    path, methods = None, []
    for arg in args.named_children:
        if arg.type == "element_value_pair":
            key = arg.child_by_field_name("key")
            value = arg.child_by_field_name("value")
            if key is None or value is None:
                continue
            k = src.text(key)
            if k in ("value", "path") and path is None:
                path = next((s for s in (_string(n, src) for n in walk(value)) if s is not None), None)
            elif k == "method":
                methods += re.findall(r"RequestMethod\.([A-Z]+)", src.text(value))
        elif path is None:
            path = next((s for s in (_string(n, src) for n in walk(arg)) if s is not None), None)
    return path, methods


def _join(prefix: str, path: str) -> str:
    joined = "/" + "/".join(p.strip("/") for p in (prefix, path) if p and p.strip("/"))
    return joined


def spring_routes(ff: FileFacts) -> list[Finding]:
    """Methods of a @RestController or @Controller class with a Spring mapping annotation."""
    src = ff.source
    f = _record(ff)
    out = []
    for c in ff.classes:
        class_annotations = dict(_annotations(c.node, src))
        if not CONTROLLER_ANNOTATIONS & set(class_annotations):
            continue
        prefix = ""
        if "RequestMapping" in class_annotations:
            prefix = _mapping(class_annotations["RequestMapping"], src)[0] or ""
        for m in c.methods:
            for name, annotation in _annotations(m.node, src):
                if name not in ROUTE_ANNOTATIONS:
                    continue
                path, methods = _mapping(annotation, src)
                fixed = ROUTE_ANNOTATIONS[name]
                methods = [fixed] if fixed else (methods or ["ANY"])
                full = _join(prefix, path or "")
                verbs = " ".join(methods)
                out.append(concept_finding(
                    "entry_point", "route", f, m.start_line, m.end_line, name=f"{verbs} {full}",
                    evidence=f"{m.qualname} handles {verbs} requests to {full} (Spring, @{name}).",
                    function_id=m.id, methods=methods, path=full, framework="Spring", decorator=src.text(annotation),
                ))
                break
    return out


def main_methods(ff: FileFacts) -> list[Finding]:
    """`public static void main(String[] args)`: where a Java program starts."""
    f = _record(ff)
    out = []
    for fn in ff.functions:
        if fn.name != "main" or not fn.is_method or not {"public", "static"} <= fn.modifiers:
            continue
        if len(fn.params) != 1 or not re.fullmatch(r"String\s*(\[\]|\.\.\.)", (fn.params[0]["annotation"] or "").strip()):
            continue
        if (fn.return_annotation or "") != "void":
            continue
        out.append(concept_finding(
            "entry_point", "main_method", f, fn.start_line, fn.end_line, name=fn.qualname,
            evidence=f"{fn.qualname} is public static void main, so the program starts here.",
            function_id=fn.id,
        ))
    return out


def extra_findings(ff: FileFacts, cfg: LanguageConfig) -> list[Finding]:
    return main_methods(ff) + spring_routes(ff)


LIST = ("list", None)
DICT = ("dict", None)
SET = ("set", None)

CONFIG = LanguageConfig(
    name="java",
    label="Java",
    extensions=(".java",),
    grammar="java",
    function_nodes=frozenset({"lambda_expression"}),  # only when bound to a name
    method_nodes=frozenset({"method_declaration", "constructor_declaration", "compact_constructor_declaration"}),
    class_nodes=frozenset({"class_declaration", "enum_declaration", "record_declaration"}),
    interface_nodes=frozenset({"interface_declaration"}),
    call_nodes=frozenset({"method_invocation", "object_creation_expression"}),
    import_nodes=frozenset({"import_declaration"}),
    branch_nodes=frozenset({"if_statement", "for_statement", "enhanced_for_statement", "while_statement", "do_statement",
                            "switch_label", "catch_clause", "ternary_expression"}),
    boolean_nodes=frozenset({"binary_expression"}),
    boolean_operators=frozenset({"&&", "||"}),
    catch_nodes=frozenset({"catch_clause"}),
    string_nodes=frozenset({"string_literal"}),
    type_name_nodes=frozenset({"type_identifier"}),
    decorator_nodes=frozenset({"annotation", "marker_annotation"}),
    field_nodes=frozenset({"field_declaration", "constant_declaration"}),
    assignment_nodes={
        "variable_declarator": ("name",),
        "assignment_expression": ("left",),
        "field_declaration": ("declarator",),
        "local_variable_declaration": ("declarator",),
        "constant_declaration": ("declarator",),
    },
    parameter_fields=("parameters",),
    return_fields=("type",),
    base_nodes={"superclass": "extends", "super_interfaces": "implements", "extends_interfaces": "extends"},
    modifier_nodes=frozenset({"modifiers"}),
    modifier_keywords=frozenset({"public", "private", "protected", "static", "abstract", "final", "synchronized",
                                 "native", "default", "sealed"}),
    override_annotations=frozenset({"Override"}),
    data_structures={
        **{n: LIST for n in ("List", "ArrayList", "LinkedList", "Vector", "CopyOnWriteArrayList")},
        **{n: DICT for n in ("Map", "HashMap", "TreeMap", "LinkedHashMap", "Hashtable", "ConcurrentHashMap",
                             "SortedMap", "NavigableMap", "EnumMap")},
        **{n: SET for n in ("Set", "HashSet", "TreeSet", "LinkedHashSet", "SortedSet", "NavigableSet", "EnumSet")},
        "Stack": ("list", "stack"),
        "Deque": ("deque", None), "ArrayDeque": ("deque", None), "ConcurrentLinkedDeque": ("deque", None),
        "Queue": ("queue", None), "BlockingQueue": ("queue", None), "ArrayBlockingQueue": ("queue", None),
        "LinkedBlockingQueue": ("queue", None), "ConcurrentLinkedQueue": ("queue", None),
        "PriorityQueue": ("queue", "priority queue"), "PriorityBlockingQueue": ("queue", "priority queue"),
    },
    structure_nodes=frozenset({"object_creation_expression", "generic_type", "type_identifier", "scoped_type_identifier"}),
    node_structures={"array_creation_expression": ("list", None, False), "array_initializer": ("list", None, False)},
    role_rules=(
        ("deque", frozenset({"push", "pop"}), "stack", None),
        ("deque", frozenset({"offer", "poll"}), "queue", None),
        ("deque", frozenset({"addLast", "pollFirst"}), "queue", None),
        ("list", frozenset({"push", "pop"}), "stack", None),
        ("list", frozenset({"offer", "poll"}), "queue", None),
        ("queue", frozenset({"offer", "poll"}), "queue", None),
        ("queue", frozenset({"add", "poll"}), "queue", None),
        ("set", frozenset({"contains", "add"}), "visited set", "visit"),
        ("set", frozenset({"contains", "add"}), "visited set", "seen"),
        ("dict", frozenset({"containsKey", "put"}), "cache", "cache"),
        ("dict", frozenset({"get", "put"}), "cache", "cache"),
        ("dict", frozenset({"containsKey", "put"}), "cache", "memo"),
        ("dict", frozenset({"get", "put"}), "cache", "memo"),
    ),
    sorting_calls=frozenset({"sort", "Collections.sort", "Arrays.sort", "parallelSort"}),
    searching_calls=frozenset({"binarySearch"}),
    builtin_receivers=frozenset({"System", "Math", "Collections", "Arrays", "Objects", "Integer", "Long", "Double",
                                 "Float", "Boolean", "Character", "String", "List", "Map", "Set", "Optional", "Stream",
                                 "Thread", "Files", "Paths", "Path", "LocalDate", "LocalDateTime", "Duration", "UUID"}),
    builtin_methods=frozenset({"add", "addAll", "get", "put", "putAll", "remove", "contains", "containsKey", "containsValue",
                               "size", "isEmpty", "clear", "push", "pop", "peek", "offer", "poll", "addFirst", "addLast",
                               "pollFirst", "pollLast", "getOrDefault", "putIfAbsent", "computeIfAbsent", "keySet", "values",
                               "entrySet", "iterator", "hasNext", "next", "stream", "map", "filter", "collect", "forEach",
                               "reduce", "toList", "sort", "equals", "hashCode", "toString", "compareTo", "length",
                               "charAt", "substring", "trim", "split", "toUpperCase", "toLowerCase", "append", "format",
                               "println", "print", "printf", "apply", "accept", "test", "of", "valueOf", "parseInt"}),
    structure_passthrough=frozenset({"parenthesized_expression", "cast_expression"}),
    constructor_names=frozenset(),
    function_name=function_name,
    import_module=import_module,
    resolve_import=resolve_import,
    is_async=lambda node, src: False,
    extra_findings=extra_findings,
    library=library,
)
