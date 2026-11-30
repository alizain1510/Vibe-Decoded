"""One generic tree-sitter extractor, driven by a per-language LanguageConfig.

Each language is described by data: which node types are functions, methods, classes,
interfaces, calls, imports, and branch points; which type or constructor names are data
structures; and which keywords mean extends, implements, override, abstract, private,
protected. Language-specific quirks go through a few optional hooks.

Rules shared with the Python analyzer:
- Static analysis only: files are parsed, never executed.
- Line numbers come from byte offsets (see LineMap), 1-based, matching the code viewer.
- Findings have the same shape: {id, kind, name, file, start_line, end_line, details}.
- Calls are matched by name, so every call edge is marked approximate.
- Fewer, correct detections: a role is None unless the type name states it.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from app.analyzer.context import concept_finding, ensure_unique_ids
from app.analyzer.health import NOT_A_SECRET_NAME, SECRET_NAME, SECRET_VALUE, issue
from app.analyzer.languages import grammars
from app.analyzer.languages.base import FileRecord, LanguageResult, LineMap
from app.analyzer.models import Finding, ParseError, make_id

COMPLEXITY_LIMIT = 10
LENGTH_LIMIT = 60
MIN_DUPLICATE_TOKENS = 24  # about three short statements; smaller bodies are too generic to call duplicates
APPROXIMATE_NOTE = "Calls are matched by name, so some links may be approximate."


Node = Any  # tree_sitter.Node


@dataclass(frozen=True)
class LanguageConfig:
    name: str
    label: str
    extensions: tuple[str, ...]
    grammar: str  # default grammar name in tree-sitter-language-pack
    grammar_by_extension: dict[str, str] = field(default_factory=dict)  # e.g. {".tsx": "tsx"}
    # One adapter can serve related languages; files report their own language, e.g. .ts -> TypeScript.
    language_by_extension: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Non-source files the adapter reads (kept at upload, never listed as skipped), e.g. package.json.
    extra_files: tuple[str, ...] = ()

    function_nodes: frozenset[str] = frozenset()
    method_nodes: frozenset[str] = frozenset()
    class_nodes: frozenset[str] = frozenset()  # classes, structs
    interface_nodes: frozenset[str] = frozenset()
    call_nodes: frozenset[str] = frozenset()
    import_nodes: frozenset[str] = frozenset()
    branch_nodes: frozenset[str] = frozenset()  # +1 complexity each: if, loops, case, catch, ternary
    boolean_nodes: frozenset[str] = frozenset()  # binary expressions; +1 when the operator is boolean
    boolean_operators: frozenset[str] = frozenset({"&&", "||", "??", "and", "or"})
    catch_nodes: frozenset[str] = frozenset()
    string_nodes: frozenset[str] = frozenset({"string", "string_literal"})
    identifier_nodes: frozenset[str] = frozenset({"identifier"})
    type_name_nodes: frozenset[str] = frozenset({"identifier", "type_identifier"})
    comment_nodes: frozenset[str] = frozenset({"comment", "line_comment", "block_comment"})
    decorator_nodes: frozenset[str] = frozenset()  # decorators or annotations
    field_nodes: frozenset[str] = frozenset()  # field or property declarations in a class body
    # Node type -> field names that hold the assigned name (variable declarators, assignments, pairs).
    assignment_nodes: dict[str, tuple[str, ...]] = field(default_factory=dict)
    parameter_fields: tuple[str, ...] = ("parameters",)
    return_fields: tuple[str, ...] = ("return_type",)
    export_nodes: frozenset[str] = frozenset()  # a declaration under one of these is exported
    await_nodes: frozenset[str] = frozenset()
    body_fields: tuple[str, ...] = ("body",)
    # Child node types inside a class header that name a base type, mapped to "extends" or "implements".
    base_nodes: dict[str, str] = field(default_factory=dict)
    # Child node types that hold modifiers, and the words that count.
    modifier_nodes: frozenset[str] = frozenset()
    modifier_keywords: frozenset[str] = frozenset(
        {"public", "private", "protected", "static", "abstract", "override", "virtual", "final", "async", "readonly", "get", "set"}
    )
    override_annotations: frozenset[str] = frozenset({"Override"})
    # Type or constructor name -> (concept, role). Concepts reuse the Python vocabulary where it fits.
    data_structures: dict[str, tuple[str, str | None]] = field(default_factory=dict)
    # Node types whose name may be a data-structure type or constructor (new X(), X<T> y, X y).
    structure_nodes: frozenset[str] = frozenset()
    # Node types that are a structure by themselves: node type -> (concept, role, must_be_empty),
    # e.g. an array literal or an array type. Like every structure, counted only where it is bound.
    node_structures: dict[str, tuple[str, str | None, bool]] = field(default_factory=dict)
    # Usage-based roles: (concept, methods that must all be called on it, role, name hint or None).
    role_rules: tuple[tuple[str, frozenset[str], str, str | None], ...] = ()
    sorting_calls: frozenset[str] = frozenset()
    # Receivers that are language built-ins (Math, console, System): calls on them never resolve.
    builtin_receivers: frozenset[str] = frozenset()
    # Standard collection and promise methods (push, get, add, then): obj.m() with these names is not
    # matched to a project method by name; this.m() still is.
    builtin_methods: frozenset[str] = frozenset()
    # Wrappers allowed between a structure and the name it is bound to (type annotations, parentheses).
    structure_passthrough: frozenset[str] = frozenset(
        {"type_annotation", "parenthesized_expression", "as_expression", "satisfies_expression", "non_null_expression"}
    )
    # Methods that are never "overrides" by name alone (constructors).
    constructor_names: frozenset[str] = frozenset({"constructor", "__init__"})
    searching_calls: frozenset[str] = frozenset()

    # Optional hooks for language quirks.
    function_name: Callable[[Node, "Source"], str | None] | None = None
    import_module: Callable[[Node, "Source"], str | None] | None = None
    resolve_import: Callable[[str, str, set[str]], str | None] | None = None
    is_async: Callable[[Node, "Source"], bool] | None = None
    extra_findings: Callable[["FileFacts", "LanguageConfig"], list[Finding]] | None = None
    # Project-level findings after calls are resolved: (root, files, config) -> findings.
    project_findings: Callable[[Path, list["FileFacts"], "LanguageConfig"], list[Finding]] | None = None
    member_access: Callable[[Node, "Source"], set[str]] | None = None
    # Import text -> (library name, is standard library), or None to leave it out. Default: the first
    # path segment, never standard library.
    library: Callable[[str], tuple[str, bool] | None] | None = None
    # C and C++:
    struct_nodes: frozenset[str] = frozenset()  # class nodes reported as "struct"
    class_requires_body: bool = False  # `struct Node *next;` names a type, it does not define one
    wrapper_nodes: frozenset[str] = frozenset()  # `template <typename T>`: part of the wrapped declaration's range
    # A method defined outside its class (`double Circle::area() {...}`): the owner's name, or None.
    owner_class: Callable[[Node, "Source"], str | None] | None = None
    # A method declared, not defined, in a class body (`double area() const override;`): (name, is_pure) or None.
    declared_method: Callable[[Node, "Source"], tuple[str, bool] | None] | None = None
    # Veto for a structure candidate (a C `char name[32]` array is a string buffer, not a list).
    keep_structure: Callable[[Node, "Source"], bool] | None = None
    # Extension to analyze a file as, given every path in the project (a .h file is C or C++).
    file_language: Callable[[str, list[str]], str | None] | None = None


# ---- source helpers --------------------------------------------------------------------


@dataclass
class Source:
    path: str
    data: bytes
    lines: LineMap
    language: str = ""

    def text(self, node: Node) -> str:
        return self.data[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    def span(self, node: Node) -> tuple[int, int]:
        return self.lines.span(node.start_byte, node.end_byte)


def walk(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def last_segment(name: str) -> str:
    return re.split(r"\.|::|->|\\", name.strip())[-1]


# ---- per-file facts --------------------------------------------------------------------


@dataclass
class FunctionFacts:
    node: Node
    name: str
    qualname: str
    is_method: bool
    parent_class: str | None
    parent_function: str | None
    start_line: int
    end_line: int
    def_line: int
    params: list[dict[str, Any]]
    decorators: list[str]
    modifiers: set[str]
    is_async: bool
    has_doc: bool
    return_annotation: str | None = None
    exported: bool = False
    complexity: int = 1
    awaits: list[int] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    fingerprint: str | None = None
    id: str = ""
    path: str = ""
    detached: bool = False  # defined outside its class body (C++ `Circle::area`)


@dataclass
class ClassFacts:
    node: Node
    name: str
    qualname: str
    kind: str  # "class" or "interface"
    start_line: int
    end_line: int
    def_line: int
    bases: list[tuple[str, str]]  # (name, "extends" | "implements")
    modifiers: set[str]
    decorators: list[str]
    methods: list[FunctionFacts] = field(default_factory=list)
    fields: list[dict[str, Any]] = field(default_factory=list)
    exported: bool = False
    id: str = ""
    path: str = ""
    declared: dict[str, set[str]] = field(default_factory=dict)  # method name -> modifiers on its declaration


@dataclass
class FileFacts:
    source: Source
    functions: list[FunctionFacts] = field(default_factory=list)
    classes: list[ClassFacts] = field(default_factory=list)
    module_calls: list[dict[str, Any]] = field(default_factory=list)
    imports: list[tuple[str, int]] = field(default_factory=list)  # (module text, line)
    structures: list[dict[str, Any]] = field(default_factory=list)
    secrets: list[tuple[str, int, int]] = field(default_factory=list)  # (name, start, end)
    empty_catches: list[tuple[int, int, str | None]] = field(default_factory=list)
    tree: Any = None


class FileExtractor:
    def __init__(self, cfg: LanguageConfig, src: Source, tree: Any):
        self.cfg = cfg
        self.src = src
        self.facts = FileFacts(src, tree=tree)

    # -- names and ranges --

    def node_name(self, node: Node) -> str | None:
        if self.cfg.function_name:
            name = self.cfg.function_name(node, self.src)
            if name:
                return name
        named = node.child_by_field_name("name")
        if named is not None:
            return self.src.text(named)
        # Anonymous function assigned to a name: const f = () => {}, obj.f = function () {}
        parent = node.parent
        if parent is not None and parent.type in self.cfg.assignment_nodes:
            for fld in self.cfg.assignment_nodes[parent.type]:
                target = parent.child_by_field_name(fld)
                if target is not None and target is not node:
                    return last_segment(self.src.text(target))
        return None

    def range_with_decorators(self, node: Node) -> tuple[int, int, int]:
        """(start, end, def_line). Includes preceding decorators and, for assigned functions,
        the declaration line, the same way Python includes the first decorator."""
        start, end = self.src.span(node)
        def_line = start
        if node.parent is not None and node.parent.type in self.cfg.wrapper_nodes:
            start = min(start, self.src.span(node.parent)[0])  # `template <typename T>` on the line above
        sibling = node.prev_named_sibling
        while sibling is not None and sibling.type in self.cfg.decorator_nodes:
            start = min(start, self.src.span(sibling)[0])
            sibling = sibling.prev_named_sibling
        parent = node.parent
        if parent is not None and parent.type in self.cfg.assignment_nodes:
            start = min(start, self.src.span(parent)[0])
            grand = parent.parent
            if grand is not None and grand.type.endswith("declaration"):
                start = min(start, self.src.span(grand)[0])
        return start, end, def_line

    def decorators_of(self, node: Node) -> list[str]:
        found = []
        sibling = node.prev_named_sibling
        while sibling is not None and sibling.type in self.cfg.decorator_nodes:
            found.insert(0, self.src.text(sibling).strip())
            sibling = sibling.prev_named_sibling
        for child in node.children:
            if child.type in self.cfg.decorator_nodes:
                found.append(self.src.text(child).strip())
            elif child.type in self.cfg.modifier_nodes:
                found.extend(self.src.text(c).strip() for c in child.children if c.type in self.cfg.decorator_nodes)
        return found

    def modifiers_of(self, node: Node) -> set[str]:
        mods: set[str] = set()
        body = self.body_of(node)
        for child in node.children:
            if body is not None and child.start_byte >= body.start_byte:
                break
            if child.type in self.cfg.modifier_nodes:
                # Annotations can sit inside a modifier list (Java); their arguments are not modifiers.
                parts = [c for c in child.children if c.type not in self.cfg.decorator_nodes] if child.children else [child]
                words = re.findall(r"[A-Za-z_]+", " ".join(self.src.text(c) for c in parts))
                mods.update(w for w in words if w in self.cfg.modifier_keywords)
            elif not child.is_named and child.type in self.cfg.modifier_keywords:
                mods.add(child.type)
            elif child.type in self.cfg.modifier_keywords:
                mods.add(child.type)
        for dec in self.decorators_of(node):
            if last_segment(dec.lstrip("@").split("(")[0]) in self.cfg.override_annotations:
                mods.add("override")
        if self.cfg.member_access:
            mods |= self.cfg.member_access(node, self.src)
        return mods

    def body_of(self, node: Node) -> Node | None:
        for fld in self.cfg.body_fields:
            body = node.child_by_field_name(fld)
            if body is not None:
                return body
        return None

    def params_of(self, node: Node) -> list[dict[str, Any]]:
        params = []
        holder = node
        # C and C++ keep parameters on the declarator: function_definition -> function_declarator.
        while holder is not None and not any(holder.child_by_field_name(f) is not None for f in self.cfg.parameter_fields):
            holder = holder.child_by_field_name("declarator")
        node = holder if holder is not None else node
        for fld in self.cfg.parameter_fields:
            plist = node.child_by_field_name(fld)
            if plist is None:
                continue
            if plist.type in self.cfg.identifier_nodes:  # single arrow parameter: x => x + 1
                return [{"name": self.src.text(plist), "kind": "positional_or_keyword", "annotation": None, "default": None}]
            for p in plist.named_children:
                if p.type in self.cfg.comment_nodes:
                    continue
                params.append(self.param(p))
            break
        return [p for p in params if p["name"]]

    def param(self, p: Node) -> dict[str, Any]:
        target = p.child_by_field_name("pattern") or p.child_by_field_name("name") or p.child_by_field_name("left")
        default = p.child_by_field_name("value") or p.child_by_field_name("right")
        annotation = p.child_by_field_name("type")
        kind = "positional_or_keyword"
        if target is None:
            if p.type in self.cfg.identifier_nodes:
                target = p
            else:
                target = next((n for n in walk(p) if n.type in self.cfg.identifier_nodes), None)
        if p.type in ("rest_pattern", "rest_parameter", "spread_parameter", "variadic_parameter"):
            kind = "var_positional"
        name = re.sub(r"\s+", " ", self.src.text(target)).strip() if target is not None else None
        if name and len(name) > 40:
            name = name[:37] + "..."
        type_text = self.src.text(annotation).lstrip(":").strip() if annotation is not None else None
        if type_text is not None:
            type_text += self._pointer_marks(p)
        return {
            "name": name,
            "kind": kind,
            "annotation": type_text,
            "default": self.src.text(default).strip()[:60] if default is not None else None,
        }

    def return_annotation(self, node: Node) -> str | None:
        for fld in self.cfg.return_fields:
            r = node.child_by_field_name(fld)
            if r is not None:
                return (self.src.text(r).lstrip(":").strip()[:80] + self._pointer_marks(node)) or None
        return None

    def _pointer_marks(self, node: Node) -> str:
        """C and C++ put `*` and `&` on the declarator, not the type: `Node *head`, `const T& value`."""
        marks = ""
        d = node.child_by_field_name("declarator")
        while d is not None and d.type in ("pointer_declarator", "reference_declarator", "abstract_pointer_declarator",
                                           "abstract_reference_declarator"):
            marks += "*" if "pointer" in d.type else ("&&" if self.src.text(d).lstrip().startswith("&&") else "&")
            d = d.child_by_field_name("declarator") or next((c for c in d.named_children if "declarator" in c.type), None)
        return marks

    def exported(self, node: Node) -> bool:
        current = node
        for _ in range(4):
            current = current.parent
            if current is None:
                return False
            if current.type in self.cfg.export_nodes:
                return True
        return False

    def has_doc(self, node: Node) -> bool:
        prev = node.prev_sibling
        target = node.parent if node.parent is not None and node.parent.type in self.cfg.assignment_nodes else None
        if (prev is None or prev.type not in self.cfg.comment_nodes) and target is not None:
            prev = target.parent.prev_sibling if target.parent is not None else None
        if prev is None or prev.type not in self.cfg.comment_nodes:
            return False
        text = self.src.text(prev)
        return text.startswith(("/**", "///", "#")) or '"""' in text

    def bases_of(self, node: Node) -> list[tuple[str, str]]:
        bases: list[tuple[str, str]] = []
        body = self.body_of(node)
        for child in node.children:
            if body is not None and child.start_byte >= body.start_byte:
                break
            for n in walk(child):
                relation = self.cfg.base_nodes.get(n.type)
                if relation is None:
                    continue
                for name in self.type_names_in(n, skip=frozenset(self.cfg.base_nodes)):
                    if all(name != b for b, _ in bases):
                        bases.append((name, relation))
        return bases

    def type_names_in(self, node: Node, skip: frozenset[str] = frozenset()) -> list[str]:
        """Top-level type names in a clause, skipping generic arguments and nested clauses in `skip`."""
        names: list[str] = []
        stack = list(reversed(node.named_children)) or [node]
        while stack:
            n = stack.pop()
            if "argument" in n.type or n.type in skip:  # type_arguments, template_argument_list
                continue
            if n.type in self.cfg.type_name_nodes or n.type in ("scoped_type_identifier", "qualified_identifier", "member_expression", "nested_identifier"):
                names.append(self.src.text(n).strip())
                continue
            stack.extend(reversed(n.named_children))
        return names

    # -- extraction --

    def run(self) -> FileFacts:
        cfg = self.cfg
        root = self.facts.tree.root_node
        # stack of (node, class qualname, function facts or None, scope prefix)
        stack: list[tuple[Node, ClassFacts | None, FunctionFacts | None, str]] = [(root, None, None, "")]
        while stack:
            node, cls, fn, prefix = stack.pop()
            t = node.type
            child_cls, child_fn, child_prefix = cls, fn, prefix

            is_class = t in cfg.class_nodes or t in cfg.interface_nodes
            if is_class and cfg.class_requires_body and self.body_of(node) is None:
                is_class = False  # `struct Node *next;` refers to a type; it does not define one
            if is_class:
                name = self.node_name(node)
                if name:
                    start, end, def_line = self.range_with_decorators(node)
                    qual = f"{prefix}.{name}" if prefix else name
                    kind = "interface" if t in cfg.interface_nodes else "struct" if t in cfg.struct_nodes else "class"
                    child_cls = ClassFacts(
                        node, name, qual, kind, start, end, def_line,
                        self.bases_of(node), self.modifiers_of(node), self.decorators_of(node),
                    )
                    child_cls.exported = self.exported(node)
                    child_cls.path = self.src.path
                    self.facts.classes.append(child_cls)
                    child_fn, child_prefix = None, qual

            elif t in cfg.function_nodes or t in cfg.method_nodes:
                name = self.node_name(node)
                if name:
                    start, end, def_line = self.range_with_decorators(node)
                    is_method = cls is not None and fn is None  # defined directly in a class body
                    owner = cls.qualname if is_method and cls else None
                    detached = False
                    if cls is None and fn is None and cfg.owner_class:
                        owner = cfg.owner_class(node, self.src)  # `Circle::area`; resolved to a class later
                        is_method = detached = owner is not None
                    qual = f"{owner}.{name}" if detached else (f"{prefix}.{name}" if prefix else name)
                    mods = self.modifiers_of(node)
                    facts = FunctionFacts(
                        node, name, qual, is_method, owner if is_method else None,
                        fn.qualname if fn else None, start, end, def_line, self.params_of(node),
                        self.decorators_of(node), mods,
                        cfg.is_async(node, self.src) if cfg.is_async else ("async" in mods or self.src.text(node).lstrip().startswith("async")),
                        self.has_doc(node),
                    )
                    facts.fingerprint = self.fingerprint(node)
                    facts.return_annotation = self.return_annotation(node)
                    facts.exported = self.exported(node)
                    facts.path, facts.detached = self.src.path, detached
                    self.facts.functions.append(facts)
                    if is_method and cls is not None and not detached:
                        cls.methods.append(facts)
                    child_fn, child_prefix = facts, qual

            elif t in cfg.field_nodes and cls is not None and fn is None:
                declared = cfg.declared_method(node, self.src) if cfg.declared_method else None
                if declared:
                    name, pure = declared
                    mods = self.modifiers_of(node)
                    cls.declared[name] = mods
                    if pure:  # `virtual double area() const = 0;` is the abstract method itself
                        start, end = self.src.span(node)
                        facts = FunctionFacts(node, name, f"{cls.qualname}.{name}", True, cls.qualname, None, start, end, start,
                                              self.params_of(node), self.decorators_of(node), mods | {"abstract"}, False,
                                              self.has_doc(node))
                        facts.return_annotation = self.return_annotation(node)
                        facts.path = self.src.path
                        self.facts.functions.append(facts)
                        cls.methods.append(facts)
                else:
                    name = None
                    for fld in ("name", "declarator", "property"):
                        target = node.child_by_field_name(fld)
                        if target is not None:
                            name = last_segment(re.split(r"[=\s;\[{(]", self.src.text(target).strip().lstrip("*&^ "))[0])
                            break
                    if name:
                        start, end = self.src.span(node)
                        cls.fields.append({"name": name, "line": start, "end_line": end, "modifiers": sorted(self.modifiers_of(node)),
                                           "types": self.type_names_in(node)})

            if t in cfg.call_nodes:
                callee = self.call_name(node)
                if callee:
                    line = self.src.span(node)[0]
                    call = {"name": callee, "line": line, "target": None, "approximate": True}
                    (fn.calls if fn else self.facts.module_calls).append(call)

            if fn is not None and t in cfg.await_nodes and child_fn is fn:
                fn.awaits.append(self.src.span(node)[0])
            if fn is not None and child_fn is fn:  # complexity counts only inside the function itself
                if t in cfg.branch_nodes:
                    if not self.src.text(node).lstrip().startswith("default"):  # `default:` adds no path, as in radon
                        fn.complexity += 1
                elif t in cfg.boolean_nodes and self.boolean_operator(node):
                    fn.complexity += 1

            if t in cfg.import_nodes:
                module = cfg.import_module(node, self.src) if cfg.import_module else self.default_import(node)
                if module:
                    self.facts.imports.append((module, self.src.span(node)[0]))

            if t in cfg.catch_nodes:
                self.check_catch(node, fn)

            if t in cfg.string_nodes:
                self.check_secret(node)

            if t in cfg.structure_nodes or t in cfg.node_structures:
                self.check_structure(node, fn, cls)

            for child in reversed(node.children):
                stack.append((child, child_cls, child_fn, child_prefix))
        return self.facts

    def call_name(self, node: Node) -> str | None:
        if node.type.startswith("jsx_"):  # <Child /> renders a component; <div> is not a call
            tag = node.child_by_field_name("name")
            text = self.src.text(tag).strip() if tag is not None else ""
            return text if text[:1].isupper() and re.fullmatch(r"[\w.]+", text) else None
        for fld in ("function", "name", "method", "callee", "constructor", "type"):
            target = node.child_by_field_name(fld)
            if target is None:
                continue
            obj = node.child_by_field_name("object")
            text = self.src.text(target).strip()
            if obj is not None and fld in ("name", "method"):
                text = f"{self.src.text(obj).strip()}.{text}"
            text = re.sub(r"\s+", "", text)
            if fld == "type":  # Java `new ArrayList<>()`: the class being constructed, without type arguments
                text = re.sub(r"<.*>$", "", text)
            if re.fullmatch(r"[\w$.:>\-\\]+", text) and len(text) <= 120:
                return text.replace("->", ".")
            return None
        return None

    def boolean_operator(self, node: Node) -> bool:
        op = node.child_by_field_name("operator")
        if op is not None:
            return self.src.text(op).strip() in self.cfg.boolean_operators
        return any(not c.is_named and c.type in self.cfg.boolean_operators for c in node.children)

    def default_import(self, node: Node) -> str | None:
        for n in walk(node):
            if n.type in self.cfg.string_nodes:
                return self.string_value(n)
        text = self.src.text(node).strip().rstrip(";")
        words = text.split()
        return words[-1] if len(words) > 1 else None

    def string_value(self, node: Node) -> str:
        text = self.src.text(node)
        m = re.match(r'^[A-Za-z@$]*(["\'`])(.*)\1$', text, re.S)
        return m.group(2) if m else text.strip("\"'`")

    def assigned_name(self, node: Node) -> str | None:
        """Name a value is assigned to, looking at most three levels up."""
        current = node
        for _ in range(3):
            parent = current.parent
            if parent is None:
                return None
            fields = self.cfg.assignment_nodes.get(parent.type)
            if fields:
                for fld in fields:
                    target = parent.child_by_field_name(fld)
                    if target is not None and target is not current and target.start_byte < current.start_byte:
                        # C declarators carry pointer and array marks: `*API_TOKEN`, `KEY[]`.
                        text = self.src.text(target).split("=")[0].strip().lstrip("*&^ ")
                        return last_segment(re.split(r"[\[({]", text)[0].strip())
                return None
            current = parent
        return None

    def check_secret(self, node: Node) -> None:
        value = self.string_value(node)
        if SECRET_VALUE.search(value):
            name = self.assigned_name(node) or "A string"
        else:
            name = self.assigned_name(node)
            if not name or not SECRET_NAME.search(name) or NOT_A_SECRET_NAME.search(name):
                return
            if len(value) < 8 or " " in value or value.startswith(("http://", "https://", "/", "${", "{{")):
                return
        stmt = node
        while stmt.parent is not None and stmt.parent.type not in ("program", "source_file", "translation_unit",
                                                                    "compilation_unit", "class_body", "declaration_list",
                                                                    "statement_block", "block", "compound_statement"):
            stmt = stmt.parent
        start, end = self.src.span(stmt)
        if all(s[1] != start for s in self.facts.secrets):
            self.facts.secrets.append((name, start, end))

    def check_catch(self, node: Node, fn: FunctionFacts | None) -> None:
        body = self.body_of(node)
        if body is None:
            blocks = [c for c in node.named_children if c.type in ("block", "statement_block", "compound_statement")]
            body = blocks[-1] if blocks else None
        if body is None:
            return
        meaningful = [c for c in body.named_children if c.type not in self.cfg.comment_nodes]
        if not meaningful:
            start, end = self.src.span(node)
            self.facts.empty_catches.append((start, end, fn.qualname if fn else None))

    def check_structure(self, node: Node, fn: FunctionFacts | None, cls: ClassFacts | None) -> None:
        """A data structure where it is bound to a name: `const m = new Map()`, `List<T> xs = ...`,
        `private ids: string[] = []`. Unbound uses (arguments, return types) are not counted."""
        if self.cfg.keep_structure and not self.cfg.keep_structure(node, self.src):
            return
        if node.type in self.cfg.node_structures:
            concept, role, must_be_empty = self.cfg.node_structures[node.type]
            if must_be_empty and any(c.type not in self.cfg.comment_nodes for c in node.named_children):
                return
            base = "array" if "array" in node.type else "object" if "object" in node.type else node.type
        else:
            name_node = None
            for fld in ("constructor", "type", "name"):
                name_node = node.child_by_field_name(fld)
                if name_node is not None:
                    break
            raw = self.src.text(name_node if name_node is not None else node).strip()
            base = last_segment(re.split(r"[<\[(\s]", raw)[0])
            if base not in self.cfg.data_structures:
                return
            concept, role = self.cfg.data_structures[base]

        # The structure must be the value (or the declared type) of a binding: `x = new Map()`,
        # `x: Map<K, V>`. Only thin wrappers are allowed in between, so an array passed as an
        # argument to a call (`x = f([1, 2])`) is not counted as x's structure.
        current = node
        while current.parent is not None and current.parent.type in self.cfg.structure_passthrough:
            current = current.parent
        binding = current.parent
        if binding is None or binding.type not in self.cfg.assignment_nodes:
            return
        target, on_instance = None, False
        declared = binding.child_by_field_name("type")
        # Java and C declare the type before the name: `List<String> names = ...`.
        is_declared_type = declared is not None and (declared.start_byte, declared.end_byte) == (current.start_byte, current.end_byte)
        for fld in self.cfg.assignment_nodes[binding.type]:
            t = binding.child_by_field_name(fld)
            d = t
            while d is not None and d.type != "function_declarator":  # `std::vector<int> make();` returns one
                d = d.child_by_field_name("declarator")
            if d is not None:
                return
            if t is not None and (t.start_byte <= node.start_byte or is_declared_type):
                raw = re.split(r"[=\s\[{(]", self.src.text(t).strip().lstrip("*&^ "))[0]
                on_instance = raw.startswith(("this.", "self.", "this->"))
                target = last_segment(raw) or None
                break
        if not target:
            return
        # `this.items = []` in a constructor is used by the whole class, so roles are looked up there.
        class_scope = cls is not None and (fn is None or on_instance or binding.type in self.cfg.field_nodes)
        stmt = binding
        # `const x = ...` -> the whole declaration; never a block (`compound_statement` is not a statement wrapper).
        if stmt.parent is not None and (stmt.parent.type.endswith("declaration") or stmt.parent.type == "expression_statement"):
            stmt = stmt.parent
        start, end = self.src.span(stmt)
        for existing in self.facts.structures:
            if existing["start_line"] == start and existing["name"] == target:
                if existing["role"] is None and role:
                    existing.update(concept=concept, role=role, type=base)
                return  # `Map<K,V> m = new HashMap<>()` is one structure, not two
        self.facts.structures.append({
            "concept": concept, "role": role, "type": base, "name": target, "start_line": start, "end_line": end,
            "owner": cls.qualname if class_scope else (fn.qualname if fn else None),
            "owner_is_class": class_scope,
        })

    def fingerprint(self, node: Node) -> str | None:
        """Hash of the body's token stream with names and literals normalized."""
        body = self.body_of(node) or node
        tokens: list[str] = []
        for n in walk(body):
            if n.child_count:
                continue
            if n.type in self.cfg.comment_nodes:
                continue
            if n.type in self.cfg.identifier_nodes or n.type in self.cfg.type_name_nodes or n.type.endswith("identifier"):
                tokens.append("ID")
            elif n.type in self.cfg.string_nodes or "string" in n.type or "number" in n.type or "literal" in n.type:
                tokens.append("LIT")
            else:
                tokens.append(n.type)
        if len(tokens) < MIN_DUPLICATE_TOKENS:
            return None
        return hashlib.sha1(" ".join(tokens).encode()).hexdigest()


# ---- the adapter -----------------------------------------------------------------------


class TreeSitterAdapter:
    def __init__(self, cfg: LanguageConfig):
        self.cfg = cfg
        self.name = cfg.name
        self.label = cfg.label
        self.extensions = cfg.extensions

    def grammar_for(self, path: str) -> str:
        ext = Path(path).suffix.lower()
        return self.cfg.grammar_by_extension.get(ext, self.cfg.grammar)

    def grammars(self) -> set[str]:
        return {self.cfg.grammar, *self.cfg.grammar_by_extension.values()}

    def language_for(self, path: str) -> tuple[str, str]:
        """(language id, label) for one file; related languages can share an adapter."""
        return self.cfg.language_by_extension.get(Path(path).suffix.lower(), (self.name, self.label))

    def missing_grammars(self) -> set[str]:
        return self.grammars() - grammars.installed()

    @property
    def extra_files(self) -> tuple[str, ...]:
        return self.cfg.extra_files

    def analyze(self, root: Path, paths: list[str]) -> LanguageResult:
        result = LanguageResult(language=self.name, label=self.label)
        result.labels = {self.name: self.label, **{lid: lab for lid, lab in self.cfg.language_by_extension.values()}}
        self._root = root
        facts: list[FileFacts] = []
        for rel in paths:
            data = (root / rel).read_bytes()
            lines = LineMap(data)
            # A file can be analyzed as another extension of the same adapter (a .h header in a C++ project).
            ext = self.cfg.file_language(rel, paths) if self.cfg.file_language else None
            as_path = str(Path(rel).with_suffix(ext)) if ext else rel
            try:
                tree = grammars.new_parser(self.grammar_for(as_path)).parse(data)
            except Exception as exc:  # grammar failed to load or parse crashed
                result.errors.append(ParseError(rel, None, f"Could not parse file: {type(exc).__name__}"))
                continue
            language, _ = self.language_for(as_path)
            src = Source(rel, data, lines, language)
            result.files.append(FileRecord(rel, lines.line_count, language))
            if tree.root_node.has_error:
                bad = next((n for n in walk(tree.root_node) if n.type == "ERROR" or n.is_missing), tree.root_node)
                result.errors.append(ParseError(
                    rel, src.span(bad)[0],
                    "Syntax error: results for this file may be incomplete.",
                ))
            facts.append(FileExtractor(self.cfg, src, tree).run())

        result.findings = self._findings(facts, result)
        ensure_unique_ids(result.findings)
        return result

    # -- assembling findings --

    def _findings(self, files: list[FileFacts], result: LanguageResult) -> list[Finding]:
        cfg = self.cfg
        findings: list[Finding] = []
        by_name: dict[str, list[FunctionFacts]] = defaultdict(list)
        classes_by_name: dict[str, list[ClassFacts]] = defaultdict(list)
        file_of: dict[int, str] = {}
        self._records = {ff.source.path: FileRecord(ff.source.path, ff.source.lines.line_count, ff.source.language)
                         for ff in files}

        # C++ methods defined outside their class (`double Circle::area() {...}`, often in another
        # file than the class) join that class; `shop::fib` (a namespace, not a class) stays a function.
        all_classes: dict[str, list[ClassFacts]] = defaultdict(list)
        for ff in files:
            for c in ff.classes:
                all_classes[c.name].append(c)
        for ff in files:
            for fn in ff.functions:
                if not fn.detached:
                    continue
                owners = all_classes.get(last_segment(fn.parent_class or ""), [])
                if len(owners) == 1:
                    c = owners[0]
                    old = fn.qualname
                    fn.parent_class, fn.qualname = c.qualname, f"{c.qualname}.{fn.name}"
                    fn.modifiers |= c.declared.get(fn.name, set())
                    c.methods.append(fn)
                    for inner in ff.functions:  # lambdas defined inside it follow the new name
                        if inner.parent_function == old:
                            inner.parent_function = fn.qualname
                        if inner.qualname.startswith(old + "."):
                            inner.qualname = fn.qualname + inner.qualname[len(old):]
                else:
                    fn.is_method, fn.parent_class, fn.detached = False, None, False
        for group in all_classes.values():
            for c in group:
                for m in c.methods:
                    m.modifiers |= c.declared.get(m.name, set())

        for ff in files:
            for fn in ff.functions:
                fn.id = make_id("function", ff.source.path, fn.qualname, fn.start_line)
                by_name[fn.name].append(fn)
                file_of[id(fn)] = ff.source.path
            for c in ff.classes:
                c.id = make_id("class", ff.source.path, c.qualname, c.start_line)
                classes_by_name[c.name].append(c)

        def resolve(call: dict[str, Any], path: str, owner: FunctionFacts | None) -> FunctionFacts | None:
            """Name-based: prefer the caller's own class, then its file, then a unique project match."""
            simple = last_segment(call["name"])
            candidates = by_name.get(simple, [])
            if not candidates:
                return None
            head = re.split(r"\.|::", call["name"])[0]
            if head in cfg.builtin_receivers:
                return None
            if "::" in call["name"]:  # C++ `Item::describe()`: the qualifier names the class
                scope = last_segment(call["name"].rsplit("::", 1)[0])
                named = [c for c in candidates if c.parent_class and last_segment(c.parent_class) == scope]
                if len(named) == 1:
                    return named[0]
            if owner and owner.parent_class and head in ("this", "self", "super"):
                same = [c for c in candidates if c.parent_class == owner.parent_class]
                same.sort(key=lambda c: file_of[id(c)] != path)  # the caller's own file first
                if same:
                    return same[0]
            if "." in call["name"] and head not in ("this", "self", "super") and simple in cfg.builtin_methods:
                return None
            if "." in call["name"] and head not in ("this", "self", "super"):
                # obj.m(): a method, or a module-level function in another file (module.f()).
                # Never a nested function, and never a plain function in the caller's own file.
                candidates = [c for c in candidates if not c.parent_function and (c.is_method or file_of[id(c)] != path)]
                if not candidates:
                    return None
            same_file = [c for c in candidates if file_of[id(c)] == path and not c.is_method]
            if len(same_file) == 1:
                return same_file[0]
            if len(candidates) == 1:
                return candidates[0]
            return None

        callers: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for ff in files:
            path = ff.source.path
            for fn in ff.functions:
                for call in fn.calls:
                    target = resolve(call, path, fn)
                    if target:
                        call["target"] = target.id
                        callers[target.id].append({"id": fn.id, "name": fn.qualname, "file": path,
                                                   "start_line": fn.start_line, "end_line": fn.end_line,
                                                   "call_line": call["line"], "approximate": True})
            for call in ff.module_calls:
                target = resolve(call, path, None)
                if target:
                    call["target"] = target.id
                    callers[target.id].append({"id": None, "name": "<module>", "file": path, "start_line": call["line"],
                                               "end_line": call["line"], "call_line": call["line"], "approximate": True})

        for ff in files:
            path = ff.source.path
            lang = {"language": ff.source.language}
            fobj = FileRecord(path, ff.source.lines.line_count, ff.source.language)
            for fn in ff.functions:
                calls = [{k: v for k, v in c.items()} for c in fn.calls]
                findings.append(Finding(fn.id, "function", fn.name, path, fn.start_line, fn.end_line, {
                    **lang, "qualname": fn.qualname, "module": None, "def_line": fn.def_line, "is_async": fn.is_async,
                    "is_method": fn.is_method, "parent_class": fn.parent_class, "parent_function": fn.parent_function,
                    "is_nested": fn.parent_function is not None, "decorators": fn.decorators, "params": fn.params,
                    "return_annotation": fn.return_annotation, "size_lines": fn.end_line - fn.start_line + 1,
                    "complexity": fn.complexity, "exported": fn.exported, "await_lines": sorted(set(fn.awaits)),
                    "has_docstring": fn.has_doc, "modifiers": sorted(fn.modifiers), "calls": calls,
                    "callers": sorted(callers.get(fn.id, []), key=lambda c: (c["file"], c["call_line"])),
                    "calls_approximate": True,
                }))
            for c in ff.classes:
                findings.append(Finding(c.id, "class", c.name, path, c.start_line, c.end_line, {
                    **lang, "qualname": c.qualname, "module": None, "def_line": c.def_line, "type_kind": c.kind,
                    "bases": [b for b, rel in c.bases if rel == "extends"],
                    "interfaces": [b for b, rel in c.bases if rel == "implements"],
                    "metaclass": None, "decorators": c.decorators, "is_dataclass": False, "has_docstring": False,
                    "modifiers": sorted(c.modifiers), "exported": c.exported, "parent_class": None, "parent_function": None,
                    "methods": [{"name": m.name, "id": m.id, "start_line": m.start_line, "end_line": m.end_line} for m in c.methods],
                    "class_attributes": [{"name": f["name"], "line": f["line"], "annotation": None} for f in c.fields],
                    "instance_attributes": [], "size_lines": c.end_line - c.start_line + 1,
                }))
            findings.extend(self._oop(ff, fobj, classes_by_name))
            findings.extend(self._structures(ff, fobj))
            findings.extend(self._algorithms(ff, fobj))
            findings.extend(self._health(ff, fobj))
            if cfg.extra_findings:
                findings.extend(cfg.extra_findings(ff, cfg))
        findings.extend(self._duplicates(files))
        if cfg.project_findings:
            findings.extend(cfg.project_findings(self._root, files, cfg))
        language_of = {ff.source.path: ff.source.language for ff in files}
        for f in findings:
            f.details.setdefault("language", language_of.get(f.file, self.name))

        self._graph(files, result, classes_by_name)
        return findings

    def _resolve_class(self, name: str, classes_by_name: dict[str, list[ClassFacts]]) -> ClassFacts | None:
        found = classes_by_name.get(last_segment(name), [])
        return found[0] if len(found) == 1 else None

    def _oop(self, ff: FileFacts, f: FileRecord, classes_by_name: dict[str, list[ClassFacts]]) -> list[Finding]:
        out: list[Finding] = []
        children_of: dict[str, list[ClassFacts]] = defaultdict(list)
        for group in classes_by_name.values():
            for c in group:
                for base, rel in c.bases:
                    resolved = self._resolve_class(base, classes_by_name)
                    if resolved and rel == "extends":
                        children_of[resolved.id].append(c)
        for c in ff.classes:
            extends = [b for b, rel in c.bases if rel == "extends"]
            implements = [b for b, rel in c.bases if rel == "implements"]
            if extends or implements:
                bases = []
                for b, rel in c.bases:
                    resolved = self._resolve_class(b, classes_by_name)
                    bases.append({"name": b, "relation": rel, "id": resolved.id if resolved else None})
                parts = []
                if extends:
                    parts.append("extends " + ", ".join(extends))
                if implements:
                    parts.append("implements " + ", ".join(implements))
                out.append(concept_finding("oop", "inheritance", f, c.start_line, c.end_line,
                                           name=f"{c.qualname}({', '.join(extends + implements)})",
                                           evidence=f"{c.qualname} " + " and ".join(parts) + ".",
                                           class_id=c.id, child=c.qualname, bases=bases))
            abstract_methods = [m for m in c.methods if "abstract" in m.modifiers]
            if c.kind == "interface" or "abstract" in c.modifiers or abstract_methods:
                what = "an interface" if c.kind == "interface" else "an abstract class"
                out.append(concept_finding("oop", "abstraction", f, c.start_line, c.end_line, name=c.qualname,
                                           evidence=f"{c.qualname} is {what}: it says what must be done, not how.",
                                           class_id=c.id, via=[what],
                                           abstract_methods=[{"name": m.name, "id": m.id, "start_line": m.start_line,
                                                              "end_line": m.end_line} for m in abstract_methods]))
            members = []
            for m in c.methods:
                hidden = {"private", "protected"} & m.modifiers or m.name.startswith("#")
                if hidden:
                    members.append({"name": m.name, "how": "private method" if "private" in m.modifiers or m.name.startswith("#") else "protected method",
                                    "start_line": m.start_line, "end_line": m.end_line})
                elif {"get", "set"} & m.modifiers:
                    members.append({"name": m.name, "how": "property", "start_line": m.start_line, "end_line": m.end_line})
            for fld in c.fields:
                mods = set(fld["modifiers"])
                if {"private", "protected"} & mods or fld["name"].startswith("#"):
                    members.append({"name": fld["name"], "how": "private attribute" if "protected" not in mods else "protected attribute",
                                    "start_line": fld["line"], "end_line": fld["end_line"]})
            if members:
                members.sort(key=lambda m: m["start_line"])
                names = ", ".join(m["name"] for m in members)
                out.append(concept_finding("oop", "encapsulation", f, c.start_line, c.end_line, name=c.qualname,
                                           evidence=f"{c.qualname} restricts access to {names}.",
                                           class_id=c.id, members=members))
            # Methods of every project ancestor, nearest first: Bug -> Task -> Estimable.
            base_methods: dict[str, tuple[ClassFacts, FunctionFacts]] = {}
            pending, visited = [b for b, _ in c.bases], {c.id}
            while pending:
                resolved = self._resolve_class(pending.pop(0), classes_by_name)
                if resolved is None or resolved.id in visited:
                    continue
                visited.add(resolved.id)
                for m in resolved.methods:
                    base_methods.setdefault(m.name, (resolved, m))
                pending.extend(b for b, _ in resolved.bases)
            for m in c.methods:
                marked = "override" in m.modifiers
                if marked or (m.name in base_methods and m.name not in self.cfg.constructor_names):
                    base, bm = base_methods.get(m.name, (None, None))
                    # A C++ method can be defined in another file than its class: cite where it is defined.
                    out.append(concept_finding("oop", "overriding", self._records.get(m.path, f), m.start_line, m.end_line,
                                               name=f"{c.qualname}.{m.name}",
                                               evidence=f"{c.qualname}.{m.name} overrides "
                                               + (f"{base.qualname}.{m.name}." if base else "a method it inherits."),
                                               method_id=m.id, overridden_id=bm.id if bm else None,
                                               overridden=f"{base.qualname}.{m.name}" if base else None))
            for fld in c.fields:
                for t in fld["types"]:
                    part = self._resolve_class(t, classes_by_name)
                    if part and part is not c:
                        out.append(concept_finding("oop", "composition", f, fld["line"], fld["end_line"],
                                                   name=f"{c.qualname}.{fld['name']}",
                                                   evidence=f"{c.qualname} has {'an' if part.name[:1].lower() in 'aeiou' else 'a'} "
                                                   f"{part.qualname} in {fld['name']}.",
                                                   class_id=c.id, owner=c.qualname, attribute=fld["name"], part=part.qualname,
                                                   part_id=part.id, how="declared type"))
                        break
            kids = children_of.get(c.id, [])
            if len(kids) >= 2:
                counts: dict[str, list[FunctionFacts]] = defaultdict(list)
                for k in kids:
                    for m in k.methods:
                        counts[m.name].append(m)
                for name, impls in sorted(counts.items()):
                    if len(impls) >= 2 and name not in ("constructor", "__init__", c.name):
                        anchor = next((m for m in c.methods if m.name == name), None)
                        start, end = (anchor.start_line, anchor.end_line) if anchor else (c.start_line, c.end_line)
                        where = self._records.get(anchor.path, f) if anchor else f
                        out.append(concept_finding("oop", "polymorphism", where, start, end, name=f"{c.qualname}.{name}",
                                                   evidence=f"{name}() has its own version in "
                                                   + ", ".join(m.parent_class or "" for m in impls)
                                                   + f", which all inherit from {c.qualname}.",
                                                   base_class=c.qualname, base_class_id=c.id, method=name,
                                                   implementations=[{"class": m.parent_class, "id": m.id, "file": m.path,
                                                                     "start_line": m.start_line, "end_line": m.end_line}
                                                                    for m in impls]))
        return out

    def _usage(self, ff: FileFacts, s: dict[str, Any]) -> set[str]:
        """Methods called on a structure's name in the scope that owns it."""
        if s["owner_is_class"]:
            scope = [fn for fn in ff.functions if fn.parent_class == s["owner"]]
        else:
            scope = [fn for fn in ff.functions if fn.qualname == s["owner"]]
        prefixes = (f"{s['name']}.", f"this.{s['name']}.", f"self.{s['name']}.", f"{s['name']}->")
        methods = set()
        for fn in scope:
            for c in fn.calls:
                for prefix in prefixes:
                    rest = c["name"][len(prefix):] if c["name"].startswith(prefix) else None
                    if rest and "." not in rest:
                        methods.add(rest)
        return methods

    def _structures(self, ff: FileFacts, f: FileRecord) -> list[Finding]:
        out = []
        for s in ff.structures:
            role, reason = s["role"], None
            if role is None and self.cfg.role_rules:
                used = self._usage(ff, s)
                for concept, methods, rule_role, hint in self.cfg.role_rules:
                    if concept != s["concept"] or not methods <= used:
                        continue
                    if hint and hint not in s["name"].lower():
                        continue
                    role, reason = rule_role, " and ".join(sorted(f"{m}()" for m in methods)) + " are used on it"
                    break
            evidence = f"{s['name']} is {'an' if s['type'][:1].lower() in 'aeiou' else 'a'} {s['type']}"
            if role:
                evidence += f" used as {'an' if role[0] in 'aeiou' else 'a'} {role}" + (f": {reason}" if reason else "")
            out.append(concept_finding("structure", s["concept"], f, s["start_line"], s["end_line"], name=s["name"],
                                       evidence=evidence + ".", role=role, owner=s["owner"], constructor=s["type"]))
        return out

    def _algorithms(self, ff: FileFacts, f: FileRecord) -> list[Finding]:
        cfg = self.cfg
        out = []
        for fn in ff.functions:
            # Exactly f(...) or this.f(...)/self.f(...): this.items.add() is not a call to add().
            own_names = {fn.name, f"this.{fn.name}", f"self.{fn.name}"} if fn.is_method else {fn.name}
            own_names.add(fn.qualname.replace(".", "::"))  # C++ `shop::fib(...)` inside shop::fib
            own = [c["line"] for c in fn.calls if c["name"] in own_names]
            if own:
                lines = sorted(set(own))
                out.append(concept_finding("algorithm", "recursion", f, fn.start_line, fn.end_line, name=fn.qualname,
                                           evidence=f"{fn.qualname} calls itself on line{'s' if len(lines) > 1 else ''} "
                                           + ", ".join(map(str, lines)) + ".", function_id=fn.id, call_lines=lines))
            if fn.is_async:
                out.append(concept_finding("algorithm", "async", f, fn.start_line, fn.end_line, name=fn.qualname,
                                           evidence=f"{fn.qualname} is asynchronous"
                                           + (f" and awaits on line{'s' if len(set(fn.awaits)) > 1 else ''} "
                                              + ", ".join(map(str, sorted(set(fn.awaits)))) if fn.awaits else "") + ".",
                                           function_id=fn.id, await_lines=sorted(set(fn.awaits)),
                                           async_for_lines=[], async_with_lines=[]))
            for c in fn.calls:
                simple = last_segment(c["name"])
                if simple in cfg.sorting_calls or c["name"] in cfg.sorting_calls:
                    out.append(concept_finding("algorithm", "sorting", f, c["line"], c["line"], name=c["name"],
                                               evidence=f"{c['name']}() sorts items.", method=c["name"], owner=fn.qualname))
                elif simple in cfg.searching_calls or c["name"] in cfg.searching_calls:
                    out.append(concept_finding("algorithm", "searching", f, c["line"], c["line"], name=c["name"],
                                               evidence=f"{c['name']}() runs a binary search.",
                                               technique="binary search (library call)", owner=fn.qualname))
        return out

    def _health(self, ff: FileFacts, f: FileRecord) -> list[Finding]:
        out = []
        for fn in ff.functions:
            if fn.complexity > COMPLEXITY_LIMIT:
                out.append(issue(f, "high_complexity", "high" if fn.complexity > 2 * COMPLEXITY_LIMIT else "medium",
                                 fn.start_line, fn.end_line, name=fn.qualname, title="Function is too complex",
                                 explanation=f"{fn.qualname} has a cyclomatic complexity of {fn.complexity} (the limit used "
                                 f"here is {COMPLEXITY_LIMIT}). Every extra branch is another path to test and to explain.",
                                 fix="Split independent checks into small helper functions.", function_id=fn.id,
                                 complexity=fn.complexity))
            size = fn.end_line - fn.start_line + 1
            if size > LENGTH_LIMIT:
                out.append(issue(f, "long_function", "medium" if size > 2 * LENGTH_LIMIT else "low", fn.start_line,
                                 fn.end_line, name=fn.qualname, title="Function is too long",
                                 explanation=f"{fn.qualname} is {size} lines long (the limit used here is {LENGTH_LIMIT}).",
                                 fix="Move each separate step into its own well-named function.", function_id=fn.id,
                                 size_lines=size))
        for name, start, end in ff.secrets:
            out.append(issue(f, "hardcoded_secret", "high", start, end, name=name, title="Hardcoded secret",
                             explanation=f"{name} holds a key or password written directly in the code. Anyone who can "
                             "read the file, or the repository history, can use it.",
                             fix="Read it from an environment variable or a secrets manager, rotate the exposed value, "
                             "and remove it from the repository history."))
        for start, end, owner in ff.empty_catches:
            out.append(issue(f, "empty_catch", "medium", start, end, name=f"empty catch in {owner}" if owner else "empty catch",
                             title="Empty catch block",
                             explanation="This catches an error and does nothing with it, so failures disappear silently.",
                             fix="Log the error, handle the specific case you expect, or let it propagate.", owner=owner))
        return out

    def _duplicates(self, files: list[FileFacts]) -> list[Finding]:
        groups: dict[str, list[tuple[FileFacts, FunctionFacts]]] = defaultdict(list)
        for ff in files:
            for fn in ff.functions:
                if fn.fingerprint:
                    groups[fn.fingerprint].append((ff, fn))
        out = []
        for members in groups.values():
            if len(members) < 2:
                continue
            members.sort(key=lambda m: (m[0].source.path, m[1].start_line))
            first_ff, first = members[0]
            for ff, fn in members[1:]:
                f = FileRecord(ff.source.path, ff.source.lines.line_count, self.name)
                out.append(issue(f, "duplicate_body", "medium", fn.start_line, fn.end_line, name=fn.qualname,
                                 title="Duplicated function body",
                                 explanation=f"{fn.qualname} does the same thing as {first.qualname}, only with different "
                                 "names. A fix made in one copy will be missing from the other.",
                                 fix=f"Keep {first.qualname} and call it wherever {fn.qualname} was used.", function_id=fn.id,
                                 related=[{"name": first.qualname, "id": first.id, "file": first_ff.source.path,
                                           "start_line": first.start_line, "end_line": first.end_line}]))
        return out

    def _graph(self, files: list[FileFacts], result: LanguageResult, classes_by_name: dict[str, list[ClassFacts]]) -> None:
        paths = {ff.source.path for ff in files}
        libs: dict[str, dict[str, Any]] = {}
        for ff in files:
            path = ff.source.path
            file_id = f"file:{path}"
            result.graph_nodes.append({"id": file_id, "kind": "file", "label": path, "file": path, "start_line": 1,
                                       "end_line": max(ff.source.lines.line_count, 1), "parent": None, "language": ff.source.language})
            class_ids = {c.qualname: c.id for c in ff.classes}
            fn_ids = {fn.qualname: fn.id for fn in ff.functions}
            for c in ff.classes:
                result.graph_nodes.append({"id": c.id, "kind": "class", "label": c.qualname, "file": path,
                                           "start_line": c.start_line, "end_line": c.end_line, "parent": file_id,
                                           "language": ff.source.language})
                for base, rel in c.bases:
                    resolved = self._resolve_class(base, classes_by_name)
                    if resolved:
                        result.graph_edges.append({"id": f"inherits:{c.id}->{resolved.id}", "kind": "inherits",
                                                   "source": c.id, "target": resolved.id, "file": path,
                                                   "lines": [c.def_line], "approximate": True})
            for fn in ff.functions:
                parent = class_ids.get(fn.parent_class or "") or fn_ids.get(fn.parent_function or "") or file_id
                result.graph_nodes.append({"id": fn.id, "kind": "function", "label": fn.qualname, "file": path,
                                           "start_line": fn.start_line, "end_line": fn.end_line, "parent": parent,
                                           "language": ff.source.language})
                lines_by_target: dict[str, list[int]] = defaultdict(list)
                for call in fn.calls:
                    if call["target"]:
                        lines_by_target[call["target"]].append(call["line"])
                for target, lines in lines_by_target.items():
                    result.graph_edges.append({"id": f"calls:{fn.id}->{target}", "kind": "calls", "source": fn.id,
                                               "target": target, "file": path, "lines": sorted(set(lines)), "approximate": True})
            imported: dict[str, list[int]] = defaultdict(list)
            for module, line in ff.imports:
                internal = self.cfg.resolve_import(module, path, paths) if self.cfg.resolve_import else None
                if internal is not None:  # "" means a project package with no single file (Java `com.shop.*`)
                    if internal and internal != path:
                        imported[internal].append(line)
                elif self.cfg.library:
                    named = self.cfg.library(module)
                    if named:
                        top, stdlib = named
                        entry = libs.setdefault(top, {"name": top, "stdlib": stdlib, "files": set(), "occurrences": [],
                                                      "language": self.name})
                        entry["files"].add(path)
                        entry["occurrences"].append({"file": path, "line": line})
                else:
                    top = re.split(r"[/.:\\]", module.lstrip("@").lstrip("."))[0] if module else ""
                    if module.startswith("@"):
                        top = "/".join(module.split("/")[:2])
                    if top and not module.startswith("."):
                        entry = libs.setdefault(top, {"name": top, "stdlib": False, "files": set(), "occurrences": [],
                                                      "language": self.name})
                        entry["files"].add(path)
                        entry["occurrences"].append({"file": path, "line": line})
            for target, lines in imported.items():
                result.graph_edges.append({"id": f"imports:{path}->{target}", "kind": "imports", "source": file_id,
                                           "target": f"file:{target}", "file": path, "lines": sorted(set(lines))})
        for entry in sorted(libs.values(), key=lambda e: e["name"]):
            entry["files"] = sorted(entry["files"])
            result.external_libraries.append(entry)
