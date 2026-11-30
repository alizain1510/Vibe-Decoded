"""C and C++ (.c .h .cpp .cc .cxx .hpp .hh .hxx). Grammars: tree-sitter-language-pack "c" and "cpp".

One adapter serves both, so a C++ file calling a C function still links. Each file reports its own
language: .c is C, the C++ extensions are C++, and a .h header is C++ when the project has any C++
source and C otherwise.

Covers functions, classes and structs, inheritance, virtual/override and pure virtual methods,
public/protected/private sections, methods defined outside their class (`Circle::area`), templates,
STL containers, linked-list and tree nodes, manual memory (malloc/free, new/delete), and main.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from app.analyzer.context import concept_finding
from app.analyzer.languages.base import FileRecord
from app.analyzer.languages.treesitter import FileFacts, LanguageConfig, Node, Source, last_segment, walk
from app.analyzer.models import Finding

C_EXTENSIONS = (".c",)
CPP_EXTENSIONS = (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx")
HEADER = ".h"

C_HEADERS = {
    "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h", "inttypes.h", "iso646.h", "limits.h",
    "locale.h", "math.h", "setjmp.h", "signal.h", "stdalign.h", "stdarg.h", "stdatomic.h", "stdbool.h", "stddef.h",
    "stdint.h", "stdio.h", "stdlib.h", "stdnoreturn.h", "string.h", "tgmath.h", "threads.h", "time.h", "uchar.h",
    "wchar.h", "wctype.h",
}
CPP_HEADERS = {
    "algorithm", "any", "array", "atomic", "bitset", "cassert", "cctype", "cerrno", "cfloat", "chrono", "climits",
    "cmath", "complex", "condition_variable", "cstddef", "cstdint", "cstdio", "cstdlib", "cstring", "ctime",
    "deque", "exception", "filesystem", "forward_list", "fstream", "functional", "future", "initializer_list",
    "iomanip", "ios", "iosfwd", "iostream", "istream", "iterator", "limits", "list", "locale", "map", "memory",
    "mutex", "new", "numeric", "optional", "ostream", "queue", "random", "ranges", "ratio", "regex", "set",
    "shared_mutex", "span", "sstream", "stack", "stdexcept", "string", "string_view", "system_error", "thread",
    "tuple", "type_traits", "typeinfo", "unordered_map", "unordered_set", "utility", "valarray", "variant", "vector",
}
ALLOCATE = {"malloc", "calloc", "realloc", "aligned_alloc", "strdup"}
RELEASE = {"free"}


def file_language(path: str, paths: list[str]) -> str | None:
    """A .h header is C++ when the project has C++ sources, C otherwise."""
    if Path(path).suffix.lower() != HEADER:
        return None
    return ".hpp" if any(Path(p).suffix.lower() in CPP_EXTENSIONS for p in paths) else ".c"


def _function_declarator(node: Node) -> Node | None:
    """Follow declarator fields (pointer, reference) down to the function_declarator."""
    d = node.child_by_field_name("declarator")
    while d is not None and d.type != "function_declarator":
        d = d.child_by_field_name("declarator")
    return d


def function_name(node: Node, src: Source) -> str | None:
    if node.type == "function_definition":
        if node.child_by_field_name("body") is None:
            return None  # `virtual ~Shape() = default;` declares, it does not define
        fd = _function_declarator(node)
        inner = fd.child_by_field_name("declarator") if fd is not None else None
        return last_segment(src.text(inner)) if inner is not None else None
    if node.type in ("struct_specifier", "class_specifier") and node.child_by_field_name("name") is None:
        parent = node.parent  # typedef struct { ... } Point;
        if parent is not None and parent.type == "type_definition":
            declarator = parent.child_by_field_name("declarator")
            return src.text(declarator).strip() if declarator is not None else None
    return None


def owner_class(node: Node, src: Source) -> str | None:
    """`double Circle::area() const {...}` -> "Circle"."""
    if node.type != "function_definition":
        return None
    fd = _function_declarator(node)
    inner = fd.child_by_field_name("declarator") if fd is not None else None
    if inner is None or inner.type != "qualified_identifier":
        return None
    scope = inner.child_by_field_name("scope")
    if scope is None:
        return None
    return last_segment(re.sub(r"<.*>", "", src.text(scope)))


def declared_method(node: Node, src: Source) -> tuple[str, bool] | None:
    """`double area() const override;` or `virtual double area() const = 0;` inside a class body."""
    if node.type not in ("field_declaration", "declaration"):
        return None
    fd = _function_declarator(node)
    inner = fd.child_by_field_name("declarator") if fd is not None else None
    if inner is None:
        return None
    default = node.child_by_field_name("default_value")
    pure = default is not None and src.text(default).strip() == "0"
    return last_segment(src.text(inner)), pure


def member_modifiers(node: Node, src: Source) -> set[str]:
    """override/final from the declarator, abstract for `= 0`, and the access section a member sits in."""
    mods: set[str] = set()
    fd = _function_declarator(node)
    if fd is not None:
        for child in fd.children:
            if child.type == "virtual_specifier":
                mods.add(src.text(child).strip())
    member = node.parent if node.parent is not None and node.parent.type == "template_declaration" else node
    body = member.parent
    if body is not None and body.type == "field_declaration_list":
        access = None
        sibling = member.prev_sibling
        while sibling is not None:
            if sibling.type == "access_specifier":
                access = src.text(sibling).strip().rstrip(":")
                break
            sibling = sibling.prev_sibling
        if access is None:  # members of a class are private by default, of a struct public
            owner = body.parent
            access = "private" if owner is not None and owner.type == "class_specifier" else "public"
        if access in ("private", "protected"):
            mods.add(access)
    return mods


CHAR_TYPES = {"char", "wchar_t", "char8_t", "char16_t", "char32_t", "TCHAR"}


def keep_structure(node: Node, src: Source) -> bool:
    """`char name[32]` is a string buffer, not a list of values."""
    if node.type != "array_declarator":
        return True
    decl = node.parent
    while decl is not None and decl.type in ("init_declarator", "pointer_declarator", "array_declarator"):
        decl = decl.parent
    kind = decl.child_by_field_name("type") if decl is not None else None
    return kind is None or src.text(kind).split()[-1] not in CHAR_TYPES


def import_module(node: Node, src: Source) -> str | None:
    """`#include <vector>` -> "<vector>"; `#include "shapes.hpp"` -> "shapes.hpp"."""
    path = node.child_by_field_name("path")
    if path is None:
        return None
    text = src.text(path).strip()
    if text.startswith("<"):
        return text
    return text.strip('"') or None


def resolve_import(module: str, from_path: str, paths: set[str]) -> str | None:
    """A quoted include next to the file, or anywhere in the project by its path; "" when the header
    is not in the upload (a project header, not a library). Angle-bracket includes are libraries."""
    if module.startswith("<"):
        target = module.strip("<>")
        found = sorted(p for p in paths if p == target or p.endswith("/" + target))
        return found[0] if found else None
    local = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), module))
    if local in paths:
        return local
    found = sorted(p for p in paths if p == module or p.endswith("/" + module))
    return found[0] if found else ""


def library(module: str) -> tuple[str, bool] | None:
    if not module.startswith("<"):
        return None
    header = module.strip("<>").strip()
    if header in C_HEADERS or header in CPP_HEADERS:
        return header, True
    top = header.split("/")[0]
    return re.sub(r"\.(h|hpp|hh|hxx)$", "", top), False


def _record(ff: FileFacts) -> FileRecord:
    return FileRecord(ff.source.path, ff.source.lines.line_count, ff.source.language)


def main_functions(ff: FileFacts) -> list[Finding]:
    f = _record(ff)
    return [
        concept_finding("entry_point", "main_function", f, fn.start_line, fn.end_line, name=f"{ff.source.path} main",
                        evidence=f"main() in {ff.source.path} is where the program starts.", function_id=fn.id)
        for fn in ff.functions
        if fn.name == "main" and not fn.is_method and fn.parent_function is None
    ]


def manual_memory(ff: FileFacts) -> list[Finding]:
    """malloc/calloc/realloc and free, new and delete: memory the code must release by hand."""
    src = ff.source
    f = _record(ff)
    out = []
    for fn in ff.functions:
        if fn.parent_function is not None:
            continue
        uses: dict[str, list[int]] = {}
        for c in fn.calls:
            simple = re.sub(r"^std::", "", c["name"])
            if simple in ALLOCATE or simple in RELEASE:
                uses.setdefault(simple, []).append(c["line"])
        for n in walk(fn.node):
            if n.type == "new_expression":
                uses.setdefault("new", []).append(src.span(n)[0])
            elif n.type == "delete_expression":
                uses.setdefault("delete", []).append(src.span(n)[0])
        if not uses:
            continue
        parts = [f"{name} on line{'s' if len(set(lines)) > 1 else ''} {', '.join(map(str, sorted(set(lines))))}"
                 for name, lines in sorted(uses.items(), key=lambda u: min(u[1]))]
        out.append(concept_finding(
            "algorithm", "manual_memory", f, fn.start_line, fn.end_line, name=fn.qualname,
            evidence=f"{fn.qualname} manages memory by hand: " + "; ".join(parts) + ".",
            function_id=fn.id, uses={k: sorted(set(v)) for k, v in uses.items()},
            allocates=any(k in ALLOCATE or k == "new" for k in uses), releases=any(k in RELEASE or k == "delete" for k in uses),
        ))
    return out


def templates(ff: FileFacts) -> list[Finding]:
    """`template <typename T>` before a class or function: one definition for many types."""
    src = ff.source
    f = _record(ff)
    out = []
    items = [(c.node, c.qualname, c.start_line, c.end_line, "class", c.id) for c in ff.classes]
    items += [(fn.node, fn.qualname, fn.start_line, fn.end_line, "function", fn.id) for fn in ff.functions]
    for node, name, start, end, what, ident in items:
        parent = node.parent
        if parent is None or parent.type != "template_declaration":
            continue
        params = parent.child_by_field_name("parameters")
        names = [src.text(n) for p in (params.named_children if params is not None else [])
                 for n in p.named_children if n.type in ("type_identifier", "identifier")]
        over = ", ".join(names) or "its template parameters"
        out.append(concept_finding(
            "algorithm", "template", f, start, end, name=name,
            evidence=f"{name} is a {what} template over {over}: one definition works for many types.",
            parameters=names, **({"class_id": ident} if what == "class" else {"function_id": ident}),
        ))
    return out


def self_referencing(ff: FileFacts) -> list[Finding]:
    """A struct or class holding pointers to its own type: a linked-list node (next/prev) or a tree
    node (left and right, or children)."""
    f = _record(ff)
    out = []
    for c in ff.classes:
        own = {f["name"] for f in c.fields if c.name in f["types"]}
        if not own:
            continue
        if {"left", "right"} <= own:
            concept, role, how = "tree", "binary tree", "left and right point to other " + c.name + " nodes"
        elif own & {"children", "child", "kids"}:
            concept, role, how = "tree", "tree", f"{sorted(own & {'children', 'child', 'kids'})[0]} holds other {c.name} nodes"
        elif own & {"next", "prev", "previous"}:
            links = sorted(own & {"next", "prev", "previous"})
            concept, role = "linked_list", "doubly linked list" if len(links) > 1 else "linked list"
            how = f"{' and '.join(links)} point{'s' if len(links) == 1 else ''} to another {c.name}"
        else:
            continue
        out.append(concept_finding(
            "structure", concept, f, c.start_line, c.end_line, name=c.qualname,
            evidence=f"{c.qualname} is a {role} node: {how}.", role=role, owner=None, constructor=c.name,
            class_id=c.id, links=sorted(own),
        ))
    return out


def extra_findings(ff: FileFacts, cfg: LanguageConfig) -> list[Finding]:
    return main_functions(ff) + manual_memory(ff) + templates(ff) + self_referencing(ff)


LIST, DICT, SET = ("list", None), ("dict", None), ("set", None)

CONFIG = LanguageConfig(
    name="cpp",
    label="C and C++",
    extensions=C_EXTENSIONS + (HEADER,) + CPP_EXTENSIONS,
    grammar="cpp",
    grammar_by_extension={".c": "c", HEADER: "c"},
    language_by_extension={
        ".c": ("c", "C"), HEADER: ("c", "C"),
        **{e: ("cpp", "C++") for e in CPP_EXTENSIONS},
    },
    function_nodes=frozenset({"function_definition", "lambda_expression"}),  # lambdas only when bound to a name
    class_nodes=frozenset({"class_specifier", "struct_specifier"}),
    struct_nodes=frozenset({"struct_specifier"}),
    class_requires_body=True,
    wrapper_nodes=frozenset({"template_declaration"}),
    call_nodes=frozenset({"call_expression", "new_expression"}),
    import_nodes=frozenset({"preproc_include"}),
    branch_nodes=frozenset({"if_statement", "for_statement", "for_range_loop", "while_statement", "do_statement",
                            "case_statement", "catch_clause", "conditional_expression"}),
    boolean_nodes=frozenset({"binary_expression"}),
    boolean_operators=frozenset({"&&", "||", "and", "or"}),
    catch_nodes=frozenset({"catch_clause"}),
    string_nodes=frozenset({"string_literal", "raw_string_literal"}),
    identifier_nodes=frozenset({"identifier", "field_identifier"}),
    type_name_nodes=frozenset({"type_identifier"}),
    decorator_nodes=frozenset({"attribute_declaration"}),
    field_nodes=frozenset({"field_declaration", "declaration"}),
    assignment_nodes={
        "init_declarator": ("declarator",),
        "declaration": ("declarator",),
        "field_declaration": ("declarator",),
        "assignment_expression": ("left",),
    },
    parameter_fields=("parameters",),
    return_fields=("type",),
    base_nodes={"base_class_clause": "extends"},
    modifier_nodes=frozenset({"storage_class_specifier", "virtual_function_specifier"}),
    modifier_keywords=frozenset({"public", "private", "protected", "static", "virtual", "override", "final",
                                 "abstract", "inline", "constexpr"}),
    override_annotations=frozenset(),
    data_structures={
        "vector": LIST, "array": LIST,
        "list": ("linked_list", None), "forward_list": ("linked_list", None),
        "deque": ("deque", None),
        "stack": ("list", "stack"),
        "queue": ("queue", "queue"),
        "priority_queue": ("queue", "priority queue"),
        "map": DICT, "unordered_map": DICT, "multimap": DICT, "unordered_multimap": DICT,
        "set": SET, "unordered_set": SET, "multiset": SET, "unordered_multiset": SET,
    },
    structure_nodes=frozenset({"qualified_identifier", "template_type", "type_identifier"}),
    node_structures={"array_declarator": ("list", None, False)},
    role_rules=(
        ("list", frozenset({"push_back", "pop_back"}), "stack", None),
        ("deque", frozenset({"push_back", "pop_front"}), "queue", None),
        ("deque", frozenset({"push_back", "pop_back"}), "stack", None),
        ("deque", frozenset({"push_front", "pop_front"}), "stack", None),
        ("set", frozenset({"insert", "count"}), "visited set", "visit"),
        ("set", frozenset({"insert", "count"}), "visited set", "seen"),
        ("set", frozenset({"insert", "find"}), "visited set", "visit"),
        ("set", frozenset({"insert", "find"}), "visited set", "seen"),
        ("set", frozenset({"insert", "contains"}), "visited set", "visit"),
        ("set", frozenset({"insert", "contains"}), "visited set", "seen"),
        ("dict", frozenset({"count"}), "cache", "memo"),
        ("dict", frozenset({"find"}), "cache", "memo"),
        ("dict", frozenset({"count"}), "cache", "cache"),
        ("dict", frozenset({"find"}), "cache", "cache"),
    ),
    sorting_calls=frozenset({"std::sort", "std::stable_sort", "std::ranges::sort", "qsort", "sort", "stable_sort"}),
    searching_calls=frozenset({"std::binary_search", "std::lower_bound", "std::upper_bound", "bsearch", "binary_search",
                               "lower_bound", "upper_bound"}),
    builtin_receivers=frozenset({"std"}),
    builtin_methods=frozenset({"push_back", "pop_back", "push_front", "pop_front", "emplace_back", "emplace", "insert",
                               "erase", "find", "count", "contains", "size", "empty", "clear", "begin", "end", "front",
                               "back", "top", "push", "pop", "at", "data", "reserve", "resize", "c_str", "length",
                               "substr", "append", "first", "second", "get", "reset", "swap"}),
    structure_passthrough=frozenset({"parenthesized_expression"}),
    keep_structure=keep_structure,
    constructor_names=frozenset(),
    function_name=function_name,
    import_module=import_module,
    resolve_import=resolve_import,
    is_async=lambda node, src: False,
    extra_findings=extra_findings,
    member_access=member_modifiers,
    library=library,
    owner_class=owner_class,
    declared_method=declared_method,
    file_language=file_language,
)
