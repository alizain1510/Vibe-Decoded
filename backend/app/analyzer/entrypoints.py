"""Entry points: `if __name__ == "__main__"` blocks, FastAPI/Flask routes, argparse and click CLIs."""

from __future__ import annotations

import ast

from app.analyzer.context import AnalysisContext, concept_finding, stmt_range
from app.analyzer.functions import extract_calls
from app.analyzer.models import Finding, ParsedFile, node_range, unparse
from app.analyzer.scopes import dotted_name

KIND = "entry_point"
HTTP_METHODS = {"get", "post", "put", "delete", "patch", "head", "options", "websocket"}
ROUTE_ATTRS = HTTP_METHODS | {"route", "api_route"}
APP_FACTORIES = {
    "fastapi.FastAPI": "FastAPI",
    "fastapi.APIRouter": "FastAPI",
    "flask.Flask": "Flask",
    "flask.Blueprint": "Flask",
}
CLICK_DECORATORS = {"click.command", "click.group"}


def _is_main_guard(test: ast.expr) -> bool:
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
        return False
    sides = [test.left, test.comparators[0]]
    has_name = any(isinstance(s, ast.Name) and s.id == "__name__" for s in sides)
    has_main = any(isinstance(s, ast.Constant) and s.value == "__main__" for s in sides)
    return has_name and has_main


def detect_main_blocks(ctx: AnalysisContext) -> list[Finding]:
    out = []
    for f in ctx.files:
        for stmt in f.tree.body:
            if isinstance(stmt, ast.If) and _is_main_guard(stmt.test):
                start, end = stmt_range(stmt)
                calls = []
                for call in extract_calls(stmt.body):
                    target = ctx.index.resolve_call(f.module, call["parts"])
                    calls.append({"name": call["name"], "line": call["line"], "target": target})
                runs = [c["name"] for c in calls if c["target"]]
                evidence = f"{f.path} runs this block when it is started directly"
                if runs:
                    evidence += ", calling " + ", ".join(dict.fromkeys(runs))
                out.append(
                    concept_finding(
                        KIND, "main_block", f, start, end, name=f"{f.path} __main__",
                        evidence=evidence + ".", calls=calls,
                    )
                )
    return out


def _app_framework(ctx: AnalysisContext, f: ParsedFile, name: str, depth: int = 0) -> str | None:
    """Framework of the object a route decorator hangs off, e.g. `app = FastAPI()`."""
    if depth > 3:
        return None
    for stmt in f.tree.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)) and isinstance(stmt.value, ast.Call):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            if any(isinstance(t, ast.Name) and t.id == name for t in targets):
                return APP_FACTORIES.get(ctx.canonical(f.module, stmt.value.func) or "")
    ref = ctx.index.imports.get(f.module, {}).get(name)
    if ref and ref.kind == "from":
        source = ctx.index.resolve_module(f.module, ref.target, ref.level)
        if source and source in ctx.index.files:
            return _app_framework(ctx, ctx.index.files[source], ref.name or "", depth + 1)
    return None


def detect_routes(ctx: AnalysisContext) -> list[Finding]:
    """Functions decorated with app.get("/path"), router.post(...), app.route(...)."""
    out = []
    for f in ctx.files:
        for d in f.definitions:
            if isinstance(d.node, ast.ClassDef):
                continue
            for dec in d.node.decorator_list:
                if not isinstance(dec, ast.Call):
                    continue
                parts = dotted_name(dec.func)
                if not parts or len(parts) < 2 or parts[-1] not in ROUTE_ATTRS:
                    continue
                path = dec.args[0].value if dec.args and isinstance(dec.args[0], ast.Constant) else None
                framework = _app_framework(ctx, f, parts[0]) if len(parts) == 2 else None
                if framework is None and not (isinstance(path, str) and path.startswith("/")):
                    continue
                if parts[-1] in HTTP_METHODS:
                    methods = [parts[-1].upper()]
                else:
                    kw = next((k.value for k in dec.keywords if k.arg == "methods"), None)
                    methods = (
                        [str(e.value).upper() for e in kw.elts if isinstance(e, ast.Constant)]
                        if isinstance(kw, (ast.List, ast.Tuple)) else ["GET"]
                    )
                start, _ = node_range(d.node)
                fn = ctx.function_for(f, d.qualname, start)
                if fn is None:
                    continue
                out.append(
                    concept_finding(
                        KIND, "route", f, fn.start_line, fn.end_line,
                        name=f"{' '.join(methods)} {path}",
                        evidence=f"{d.qualname} handles {' '.join(methods)} requests to {path}"
                        + (f" ({framework})." if framework else "."),
                        function_id=fn.id, methods=methods, path=path, framework=framework,
                        decorator=unparse(dec),
                    )
                )
    return out


def detect_clis(ctx: AnalysisContext) -> list[Finding]:
    """argparse parsers and click commands or groups."""
    out = []
    for f in ctx.files:
        add_args = [
            n for n in f.all_nodes()
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_argument"
        ]
        options = [
            a.value for n in add_args for a in n.args[:1] if isinstance(a, ast.Constant) and isinstance(a.value, str)
        ]
        for n in f.all_nodes():
            if isinstance(n, ast.Call) and ctx.canonical(f.module, n.func) == "argparse.ArgumentParser":
                start, end = stmt_range(n)
                owner = ctx.owner_at(f, start)
                out.append(
                    concept_finding(
                        KIND, "cli", f, start, end,
                        name=f"argparse in {owner}" if owner else "argparse",
                        evidence="argparse.ArgumentParser reads command-line options"
                        + (f": {', '.join(options)}." if options else "."),
                        framework="argparse", owner=owner, options=options,
                    )
                )

        groups = {
            d.node.name for d in f.definitions
            if not isinstance(d.node, ast.ClassDef)
            and any(
                ctx.canonical(f.module, dec.func if isinstance(dec, ast.Call) else dec) == "click.group"
                for dec in d.node.decorator_list
            )
        }
        for d in f.definitions:
            if isinstance(d.node, ast.ClassDef):
                continue
            for dec in d.node.decorator_list:
                target = dec.func if isinstance(dec, ast.Call) else dec
                canon = ctx.canonical(f.module, target)
                parts = dotted_name(target) or []
                via_group = len(parts) == 2 and parts[0] in groups and parts[1] in ("command", "group")
                if canon in CLICK_DECORATORS or via_group:
                    fn = ctx.function_for(f, d.qualname, node_range(d.node)[0])
                    if fn is None:
                        continue
                    what = "group" if parts[-1] == "group" else "command"
                    out.append(
                        concept_finding(
                            KIND, "cli", f, fn.start_line, fn.end_line,
                            name=f"click {what} {d.node.name}",
                            evidence=f"{d.qualname} is a click {what} run from the command line.",
                            framework="click", function_id=fn.id,
                        )
                    )
                    break
    out.sort(key=lambda x: (x.file, x.start_line))
    return out


DETECTORS = (detect_main_blocks, detect_routes, detect_clis)


def detect_entry_points(ctx: AnalysisContext) -> list[Finding]:
    return [finding for detector in DETECTORS for finding in detector(ctx)]
