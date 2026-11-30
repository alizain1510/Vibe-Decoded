"""Project-wide symbol index and static name resolution.

Resolves a dotted callee such as `helpers.fmt`, `self.save`, or `super().__init__` to a
function defined in the project. Resolution is deliberately conservative: when the target
cannot be determined from the source alone (for example `obj.method()` on a local variable),
the result is None rather than a guess.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from app.analyzer.models import ParsedFile, make_id, node_range
from app.analyzer.scopes import dotted_name

MAX_DEPTH = 8


@dataclass(frozen=True)
class ImportRef:
    kind: str  # "module" (import x.y [as z]) or "from" (from x import y [as z])
    target: str  # dotted module for "module"; source module for "from"
    name: str | None = None  # imported name for "from"
    level: int = 0  # relative import level for "from"


@dataclass
class ClassEntry:
    id: str
    module: str
    qualname: str
    bases: list[ast.expr]
    methods: dict[str, str] = field(default_factory=dict)  # method name -> function id


@dataclass(frozen=True)
class Symbol:
    kind: str  # "module", "function", or "class"
    module: str
    qualname: str = ""
    id: str | None = None


class SymbolIndex:
    def __init__(self, files: list[ParsedFile]):
        self.files = {f.module: f for f in files}
        self.functions: dict[tuple[str, str], str] = {}  # (module, qualname) -> id
        self.classes: dict[tuple[str, str], ClassEntry] = {}
        self.imports: dict[str, dict[str, ImportRef]] = {}
        # Every dotted suffix of every module name -> modules ending with it, for O(1) matching.
        self._by_suffix: dict[str, list[str]] = {}
        for name in self.files:
            parts = name.split(".")
            for i in range(1, len(parts)):
                self._by_suffix.setdefault(".".join(parts[i:]), []).append(name)
        self._module_cache: dict[tuple[str, str, int], str | None] = {}
        for f in files:
            self._index_file(f)

    # ---- indexing -------------------------------------------------------------

    def _index_file(self, f: ParsedFile) -> None:
        for d in f.definitions:
            start, _ = node_range(d.node)
            if isinstance(d.node, ast.ClassDef):
                self.classes[(f.module, d.qualname)] = ClassEntry(
                    id=make_id("class", f.path, d.qualname, start),
                    module=f.module,
                    qualname=d.qualname,
                    bases=list(d.node.bases),
                )
        for d in f.definitions:
            if isinstance(d.node, ast.ClassDef):
                continue
            start, _ = node_range(d.node)
            fid = make_id("function", f.path, d.qualname, start)
            self.functions[(f.module, d.qualname)] = fid  # later redefinitions win, as at runtime
            owner = d.enclosing_class
            if owner is not None:
                self.classes[(f.module, owner)].methods[d.node.name] = fid
        self.imports[f.module] = self._collect_imports(f.all_nodes())

    @staticmethod
    def _collect_imports(nodes: list[ast.AST]) -> dict[str, ImportRef]:
        """Imports anywhere in the file, keyed by the local name they bind."""
        aliases: dict[str, ImportRef] = {}
        for node in nodes:
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.asname:
                        aliases[a.asname] = ImportRef("module", a.name)
                    else:
                        top = a.name.split(".")[0]
                        aliases[top] = ImportRef("module", top)
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    if a.name == "*":
                        continue
                    aliases[a.asname or a.name] = ImportRef(
                        "from", node.module or "", a.name, node.level
                    )
        return aliases

    # ---- modules --------------------------------------------------------------

    def resolve_module(self, importer: str, target: str, level: int = 0) -> str | None:
        """Map an import to a project module name, or None if it is external."""
        key = (importer, target, level)
        if key not in self._module_cache:
            self._module_cache[key] = self._resolve_module(importer, target, level)
        return self._module_cache[key]

    def _resolve_module(self, importer: str, target: str, level: int) -> str | None:
        if level > 0:
            f = self.files.get(importer)
            parts = importer.split(".")
            if not (f and f.is_package):
                parts = parts[:-1]
            if level - 1 > len(parts):
                return None
            parts = parts[: len(parts) - (level - 1)]
            if target:
                parts += target.split(".")
            name = ".".join(parts)
            return name if name in self.files else None

        if not target:
            return None
        if target in self.files:
            return target
        # Uploaded projects often sit under an extra top folder (repo-main/pkg/mod.py), so
        # `import pkg.mod` is matched by dotted suffix. The extra prefix must be a folder the
        # importer lives in (a plausible sys.path root); otherwise `import json` from app.py
        # would wrongly match utils/json.py. The closest such folder wins.
        f = self.files.get(importer)
        importer_dir = importer.split(".") if (f and f.is_package) else importer.split(".")[:-1]
        target_len = len(target.split("."))
        best: str | None = None
        best_prefix = -1
        for candidate in self._by_suffix.get(target, []):
            prefix = candidate.split(".")[:-target_len]
            if importer_dir[: len(prefix)] == prefix and len(prefix) > best_prefix:
                best, best_prefix = candidate, len(prefix)
        return best

    # ---- symbols --------------------------------------------------------------

    def resolve_path(self, module: str, parts: list[str], depth: int = 0) -> Symbol | None:
        """Resolve a dotted path as seen from the top level of `module`."""
        if depth > MAX_DEPTH:
            return None
        if not parts:
            return Symbol("module", module)
        head, rest = parts[0], parts[1:]

        if (module, head) in self.functions:
            fid = self.functions[(module, head)]
            return Symbol("function", module, head, fid) if not rest else None
        if (module, head) in self.classes:
            return self._resolve_in_class((module, head), rest)

        sub = f"{module}.{head}"
        if sub in self.files:
            return self.resolve_path(sub, rest, depth + 1)

        ref = self.imports.get(module, {}).get(head)
        if ref is None:
            return None
        if ref.kind == "module":
            return self._resolve_dotted_module(module, ref.target.split(".") + rest, depth)
        source = self.resolve_module(module, ref.target, ref.level)
        if source is None:
            # `from . import helpers` binds a submodule of the current package.
            if ref.level > 0 and not ref.target:
                sub_mod = self.resolve_module(module, ref.name or "", ref.level)
                if sub_mod:
                    return self.resolve_path(sub_mod, rest, depth + 1)
            return None
        sub_mod = f"{source}.{ref.name}"
        if sub_mod in self.files:
            return self.resolve_path(sub_mod, rest, depth + 1)
        return self.resolve_path(source, [ref.name or ""] + rest, depth + 1)

    def _resolve_dotted_module(self, importer: str, parts: list[str], depth: int) -> Symbol | None:
        # Longest prefix that names a project module, then walk the rest inside it.
        for k in range(len(parts), 0, -1):
            mod = self.resolve_module(importer, ".".join(parts[:k]))
            if mod is not None:
                return self.resolve_path(mod, parts[k:], depth + 1)
        return None

    def _resolve_in_class(self, key: tuple[str, str], rest: list[str]) -> Symbol | None:
        entry = self.classes[key]
        if not rest:
            return Symbol("class", entry.module, entry.qualname, entry.id)
        if len(rest) == 1:
            fid = self.find_method(key, rest[0])
            return Symbol("function", entry.module, "", fid) if fid else None
        return None

    def resolve_class_expr(self, module: str, expr: ast.expr) -> tuple[str, str] | None:
        """Resolve a base-class expression to a project class key."""
        parts = dotted_name(expr)
        if not parts or parts[0] == "super()":
            return None
        sym = self.resolve_path(module, parts)
        if sym and sym.kind == "class":
            return (sym.module, sym.qualname)
        return None

    def base_classes(self, key: tuple[str, str]) -> list[tuple[str, str]]:
        entry = self.classes[key]
        out = []
        for b in entry.bases:
            resolved = self.resolve_class_expr(entry.module, b)
            if resolved and resolved in self.classes and resolved != key:
                out.append(resolved)
        return out

    def find_method(self, key: tuple[str, str], name: str, include_self: bool = True) -> str | None:
        """Look a method up on a class, then on its project-internal bases (breadth first)."""
        queue = [key] if include_self else self.base_classes(key)
        seen: set[tuple[str, str]] = set()
        while queue and len(seen) <= 50:
            current = queue.pop(0)
            if current in seen or current not in self.classes:
                continue
            seen.add(current)
            fid = self.classes[current].methods.get(name)
            if fid:
                return fid
            queue.extend(self.base_classes(current))
        return None

    # ---- calls ----------------------------------------------------------------

    def resolve_call(
        self,
        module: str,
        parts: list[str],
        enclosing_class: str | None = None,
        function_scopes: tuple[str, ...] = (),
    ) -> str | None:
        """Resolve a call's dotted callee to a project function id.

        `function_scopes` lists the qualnames of the calling function and its enclosing
        functions (innermost first) so calls to nested helpers resolve. `enclosing_class`
        is the class whose method is calling, which enables `self.x()` and `super().x()`.
        Calling a class resolves to its `__init__` when the project defines one.
        """
        if not parts:
            return None
        head = parts[0]

        if head in ("self", "cls") and len(parts) == 2 and enclosing_class:
            return self.find_method((module, enclosing_class), parts[1])
        if head == "super()" and len(parts) == 2 and enclosing_class:
            return self.find_method((module, enclosing_class), parts[1], include_self=False)

        if len(parts) == 1:
            for scope in function_scopes:
                local = (module, f"{scope}.{head}")
                if local in self.functions:
                    return self.functions[local]
                if local in self.classes:
                    return self.find_method(local, "__init__")

        sym = self.resolve_path(module, parts)
        if sym is None:
            return None
        if sym.kind == "function":
            return sym.id
        if sym.kind == "class":
            return self.find_method((sym.module, sym.qualname), "__init__")
        return None
