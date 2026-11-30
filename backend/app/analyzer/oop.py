"""Object-oriented concepts, each tied to lines with evidence naming the exact classes and methods.

Base classes and methods are resolved within the project only. When a base comes from a
library (e.g. `threading.Thread`), inheritance is still reported, but overriding and
polymorphism are not, because the library's methods cannot be seen statically.
"""

from __future__ import annotations

import ast
from collections import defaultdict

from app.analyzer.context import AnalysisContext, concept_finding, stmt_range
from app.analyzer.models import Finding, ParsedFile, make_id, node_range, unparse
from app.analyzer.scopes import dotted_name

KIND = "oop"
ABSTRACT_BASES = {"abc.ABC"}
ABSTRACT_METACLASSES = {"abc.ABCMeta"}
ABSTRACT_DECORATORS = {"abc.abstractmethod", "abc.abstractproperty"}
NON_INHERITANCE_BASES = {"object", "typing.Generic", "typing.Protocol", "typing_extensions.Protocol"}
PROPERTY_DECORATORS = {"property", "functools.cached_property"}


def _class_nodes(ctx: AnalysisContext):
    """Yield (file, class definition, class finding) for every class."""
    for f in ctx.files:
        for d in f.definitions:
            if isinstance(d.node, ast.ClassDef):
                yield f, d, ctx.class_by_key[(f.module, d.qualname)]


def _base_canonical(ctx: AnalysisContext, f: ParsedFile, base: ast.expr) -> str | None:
    target = base.value if isinstance(base, ast.Subscript) else base
    return ctx.canonical(f.module, target)


def detect_inheritance(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f, d, cls in _class_nodes(ctx):
        node = d.node
        bases = []
        for b in node.bases:
            canon = _base_canonical(ctx, f, b)
            if canon in ABSTRACT_BASES or canon in NON_INHERITANCE_BASES:
                continue
            key = ctx.index.resolve_class_expr(f.module, b)
            bases.append({"name": unparse(b), "id": ctx.index.classes[key].id if key else None})
        if not bases:
            continue
        names = ", ".join(b["name"] for b in bases)
        out.append(
            concept_finding(
                KIND, "inheritance", f, cls.start_line, cls.end_line,
                name=f"{d.qualname}({names})",
                evidence=f"{d.qualname} inherits from {names}.",
                class_id=cls.id, child=d.qualname, bases=bases,
            )
        )
    return out


def detect_overriding(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f, d, cls in _class_nodes(ctx):
        key = (f.module, d.qualname)
        for method in cls.details["methods"]:
            overridden = ctx.index.find_method(key, method["name"], include_self=False)
            if not overridden or overridden not in ctx.by_id:
                continue
            base_fn = ctx.by_id[overridden]
            base_name = f"{base_fn.details['parent_class']}.{method['name']}"
            out.append(
                concept_finding(
                    KIND, "overriding", f, method["start_line"], method["end_line"],
                    name=f"{d.qualname}.{method['name']}",
                    evidence=f"{d.qualname}.{method['name']} overrides {base_name}.",
                    method_id=method["id"], overridden_id=overridden,
                    overridden=base_name, overridden_file=base_fn.file,
                    overridden_start_line=base_fn.start_line, overridden_end_line=base_fn.end_line,
                )
            )
    return out


def _is_private(name: str) -> bool:
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def _is_property(ctx: AnalysisContext, f: ParsedFile, method: ast.AST) -> bool:
    for dec in getattr(method, "decorator_list", []):
        if ctx.canonical(f.module, dec) in PROPERTY_DECORATORS:
            return True
        parts = dotted_name(dec)
        if parts and len(parts) == 2 and parts[1] in ("setter", "getter", "deleter"):
            return True
    return False


def detect_encapsulation(ctx: AnalysisContext) -> list[Finding]:
    """Private (underscore) attributes and methods, and properties, grouped per class."""
    out = []
    for f, d, cls in _class_nodes(ctx):
        members = []
        for attr in cls.details["instance_attributes"]:
            if _is_private(attr["name"]):
                members.append({"name": attr["name"], "how": "private attribute",
                                "start_line": attr["line"], "end_line": attr["line"]})
        for attr in cls.details["class_attributes"]:
            if _is_private(attr["name"]):
                members.append({"name": attr["name"], "how": "private class attribute",
                                "start_line": attr["line"], "end_line": attr["line"]})
        for item in d.node.body:
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            start, end = node_range(item)
            if _is_property(ctx, f, item):
                members.append({"name": item.name, "how": "property", "start_line": start, "end_line": end})
            elif _is_private(item.name):
                members.append({"name": item.name, "how": "private method", "start_line": start, "end_line": end})
        if not members:
            continue
        members.sort(key=lambda m: m["start_line"])
        hidden = [m["name"] for m in members if m["how"] != "property"]
        props = sorted({m["name"] for m in members if m["how"] == "property"})
        parts = []
        if hidden:
            parts.append("keeps " + ", ".join(hidden) + " private")
        if props:
            parts.append("exposes " + ", ".join(props) + (" as a property" if len(props) == 1 else " as properties"))
        out.append(
            concept_finding(
                KIND, "encapsulation", f, cls.start_line, cls.end_line,
                name=d.qualname,
                evidence=f"{d.qualname} " + " and ".join(parts) + ".",
                class_id=cls.id, members=members,
            )
        )
    return out


def detect_polymorphism(ctx: AnalysisContext) -> list[Finding]:
    """The same method name defined in two or more sibling subclasses of a project class."""
    children: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for key in ctx.index.classes:
        for base in ctx.index.base_classes(key):
            children[base].append(key)

    out = []
    for base_key, kids in children.items():
        if len(kids) < 2:
            continue
        by_method: dict[str, list[Finding]] = defaultdict(list)
        for kid in kids:
            for name, fid in ctx.index.classes[kid].methods.items():
                if name != "__init__" and fid in ctx.by_id:
                    by_method[name].append(ctx.by_id[fid])
        base_cls = ctx.class_by_key.get(base_key)
        if base_cls is None:
            continue
        f = next(x for x in ctx.files if x.path == base_cls.file)
        for name, impls in sorted(by_method.items()):
            if len(impls) < 2:
                continue
            anchor_id = ctx.index.find_method(base_key, name)
            anchor = ctx.by_id.get(anchor_id) if anchor_id else None
            start, end = (anchor.start_line, anchor.end_line) if anchor else (base_cls.start_line, base_cls.end_line)
            classes = [fn.details["parent_class"] for fn in impls]
            out.append(
                concept_finding(
                    KIND, "polymorphism", f, start, end,
                    name=f"{base_key[1]}.{name}",
                    evidence=f"{name}() has its own version in {', '.join(classes)}, "
                    f"which all inherit from {base_key[1]}.",
                    base_class=base_key[1], base_class_id=base_cls.id, method=name,
                    implementations=[
                        {"class": fn.details["parent_class"], "id": fn.id, "file": fn.file,
                         "start_line": fn.start_line, "end_line": fn.end_line}
                        for fn in impls
                    ],
                )
            )
    return out


def detect_abstraction(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f, d, cls in _class_nodes(ctx):
        node = d.node
        via = []
        if any(_base_canonical(ctx, f, b) in ABSTRACT_BASES for b in node.bases):
            via.append("inherits ABC")
        if any(k.arg == "metaclass" and ctx.canonical(f.module, k.value) in ABSTRACT_METACLASSES for k in node.keywords):
            via.append("uses ABCMeta")
        abstract = []
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                ctx.canonical(f.module, dec) in ABSTRACT_DECORATORS for dec in item.decorator_list
            ):
                start, end = node_range(item)
                abstract.append({"name": item.name, "id": make_id("function", f.path, f"{d.qualname}.{item.name}", start),
                                 "start_line": start, "end_line": end})
        if not via and not abstract:
            continue
        text = f"{d.qualname} is an abstract class"
        if abstract:
            text += " that requires subclasses to implement " + ", ".join(a["name"] for a in abstract)
        out.append(
            concept_finding(
                KIND, "abstraction", f, cls.start_line, cls.end_line,
                name=d.qualname, evidence=text + ".",
                class_id=cls.id, via=via, abstract_methods=abstract,
            )
        )
    return out


def _annotation_names(annotation: ast.expr) -> list[ast.expr]:
    """Name/Attribute nodes inside an annotation, including string annotations."""
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        try:
            annotation = ast.parse(annotation.value, mode="eval").body
        except SyntaxError:
            return []
    out = []
    for n in ast.walk(annotation):
        if isinstance(n, (ast.Name, ast.Attribute)) and dotted_name(n):
            out.append(n)
    return out


def detect_composition(ctx: AnalysisContext) -> list[Finding]:
    """A class that holds an instance of another project class (`self.x = Other()` or `x: Other`)."""
    out = []
    for f, d, cls in _class_nodes(ctx):
        seen: set[tuple[str, str]] = set()

        def add(stmt: ast.AST, attr: str, part_key: tuple[str, str], how: str) -> None:
            if part_key == (f.module, d.qualname) or (attr, part_key[1]) in seen:
                return
            seen.add((attr, part_key[1]))
            part = ctx.index.classes[part_key]
            start, end = stmt_range(stmt)
            out.append(
                concept_finding(
                    KIND, "composition", f, start, end,
                    name=f"{d.qualname}.{attr}",
                    evidence=f"{d.qualname} has a {part.qualname} in {attr} ({how}).",
                    class_id=cls.id, owner=d.qualname, attribute=attr,
                    part=part.qualname, part_id=part.id, how=how,
                )
            )

        for stmt in d.node.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                for n in _annotation_names(stmt.annotation):
                    key = ctx.index.resolve_class_expr(f.module, n)
                    if key:
                        add(stmt, stmt.target.id, key, "declared type")
        for method in d.node.body:
            if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            args = [*method.args.posonlyargs, *method.args.args]
            if not args:
                continue
            self_name = args[0].arg
            for stmt in ast.walk(method):
                if not isinstance(stmt, (ast.Assign, ast.AnnAssign)) or stmt.value is None:
                    continue
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                for t in targets:
                    if not (isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == self_name):
                        continue
                    if isinstance(stmt.value, ast.Call):
                        key = ctx.index.resolve_class_expr(f.module, stmt.value.func)
                        if key:
                            add(stmt, t.attr, key, f"created in {method.name}")
    out.sort(key=lambda x: (x.file, x.start_line))
    return out


DETECTORS = (
    detect_inheritance,
    detect_overriding,
    detect_encapsulation,
    detect_polymorphism,
    detect_abstraction,
    detect_composition,
)


def detect_oop(ctx: AnalysisContext) -> list[Finding]:
    return [finding for detector in DETECTORS for finding in detector(ctx)]
