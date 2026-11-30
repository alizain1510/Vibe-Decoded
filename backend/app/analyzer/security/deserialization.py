"""Test 4: unsafe deserialization.

Python (AST): pickle / cPickle / dill / marshal / shelve loads, pandas.read_pickle, numpy.load with
allow_pickle=True, jsonpickle.decode, yaml.load without a safe loader, yaml.unsafe_load.
Java (tree-sitter): ObjectInputStream and XMLDecoder. JavaScript: node-serialize unserialize().
"""

from __future__ import annotations

import ast
from typing import Any

from app.analyzer.security.base import (
    SecurityProject, SourceFile, TestInfo, call_name, dotted, import_aliases, is_true, kwarg, make_finding, span, ts_calls,
    ts_lines, ts_statement, ts_walk,
)

PICKLE_LIKE = {
    "pickle.load", "pickle.loads", "cPickle.load", "cPickle.loads", "_pickle.load", "_pickle.loads", "dill.load", "dill.loads",
    "marshal.load", "marshal.loads", "shelve.open", "pandas.read_pickle", "jsonpickle.decode", "joblib.load",
}
SAFE_YAML_LOADERS = {"SafeLoader", "CSafeLoader", "BaseLoader"}
TEXT = dict(
    cwe="CWE-502", owasp="A08",
    why="Loading pickle-style data rebuilds arbitrary objects, and a crafted file can run code while it loads. "
        "Anyone who can supply the data can take over the process.",
)


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("python"):
        out += _python(f)
    for f in project.by_language("java"):
        out += _java(f)
    for f in project.by_language("javascript", "typescript"):
        if "node-serialize" in f.text:
            for call, callee in ts_calls(f):
                if callee.rsplit(".", 1)[-1] == "unserialize":
                    start, end = ts_lines(ts_statement(call))
                    out.append(make_finding(
                        TEST, f, start, end, title="node-serialize unserialize()", severity="high", confidence="high",
                        explanation=f"unserialize() on line {start} can run functions embedded in the data it reads.",
                        fix="Store and read plain JSON with JSON.parse, and validate its shape.",
                        safe_example="const data = JSON.parse(text);", **TEXT,
                    ))
    return out


def _python(f: SourceFile) -> list[dict[str, Any]]:
    tree = f.py()
    if tree is None:
        return []
    aliases = import_aliases(tree)
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = call_name(node, aliases)
        start, end = span(node)
        if name in PICKLE_LIKE:
            module = name.split(".")[0]
            out.append(make_finding(
                TEST, f, start, end, title=f"{name}()", severity="high", confidence="medium",
                explanation=f"{name}() on line {start} rebuilds Python objects from data. It is only safe if that data can never come from outside the program.",
                fix=f"Use a data-only format such as JSON for anything that crosses a trust boundary, or sign the {module} data and check the signature first.",
                safe_example="import json\nwith open(path) as fh:\n    data = json.load(fh)", **TEXT,
            ))
        elif name == "numpy.load" and is_true(kwarg(node, "allow_pickle")):
            out.append(make_finding(
                TEST, f, start, end, title="numpy.load(allow_pickle=True)", severity="medium", confidence="medium",
                explanation=f"numpy.load on line {start} allows pickled objects inside the file.",
                fix="Leave allow_pickle off (the default) and save plain arrays.", safe_example="arr = numpy.load(path)  # allow_pickle defaults to False",
                **TEXT,
            ))
        elif name in ("yaml.load", "yaml.load_all"):
            loader = kwarg(node, "Loader") or (node.args[1] if len(node.args) > 1 else None)
            loader_name = (dotted(loader) or "").rsplit(".", 1)[-1] if loader is not None else None
            if loader_name in SAFE_YAML_LOADERS:
                continue
            out.append(make_finding(
                TEST, f, start, end, title="yaml.load without a safe loader", severity="high", confidence="high",
                explanation=f"{name}() on line {start} uses " + (f"the {loader_name} loader" if loader_name else "no Loader argument")
                            + ", which can build arbitrary Python objects from YAML tags.",
                fix="Use yaml.safe_load, which only builds plain data (dicts, lists, strings, numbers).",
                safe_example="config = yaml.safe_load(text)", **TEXT,
            ))
        elif name in ("yaml.unsafe_load", "yaml.full_load", "yaml.unsafe_load_all"):
            out.append(make_finding(
                TEST, f, start, end, title=f"{name}()", severity="high" if "unsafe" in name else "medium", confidence="high",
                explanation=f"{name}() on line {start} can build Python objects from YAML tags.",
                fix="Use yaml.safe_load instead.", safe_example="config = yaml.safe_load(text)", **TEXT,
            ))
    return out


def _java(f: SourceFile) -> list[dict[str, Any]]:
    root = f.ts()
    if root is None:
        return []
    out = []
    for n in ts_walk(root):
        if n.type != "object_creation_expression":
            continue
        type_node = n.child_by_field_name("type")
        kind = f.node_text(type_node) if type_node is not None else ""
        if kind in ("ObjectInputStream", "XMLDecoder"):
            start, end = ts_lines(ts_statement(n))
            out.append(make_finding(
                TEST, f, start, end, title=f"new {kind}()", severity="high", confidence="medium",
                explanation=f"{kind} on line {start} rebuilds Java objects from a stream. A crafted stream can run code through gadget classes on the classpath.",
                fix="Exchange data as JSON with a fixed schema, or set an ObjectInputFilter that allows only the expected classes.",
                safe_example="ObjectInputFilter filter = ObjectInputFilter.Config.createFilter(\"com.example.Item;!*\");\nin.setObjectInputFilter(filter);",
                **TEXT,
            ))
    return out


TEST = TestInfo(
    id="unsafe_deserialization",
    name="Unsafe deserialization",
    checks="pickle, marshal, shelve, and similar loads; yaml.load without a safe loader; Java ObjectInputStream; node-serialize.",
    languages="Python (AST); Java and JavaScript (tree-sitter)",
    run=run,
)
