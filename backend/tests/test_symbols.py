"""Import and call resolution across a package, including an extra top-level folder."""

from app.analyzer.parser import parse_project
from app.analyzer.runner import analyze_project
from app.analyzer.symbols import SymbolIndex

from .conftest import write_tree

PACKAGE = {
    # Uploaded repos often have an extra top folder; imports are written without it.
    "repo-main/shop/__init__.py": "from .core import Cart\n",
    "repo-main/shop/core.py": (
        "from . import util\n"            # 1
        "from .util import slug as make_slug\n"  # 2
        "import shop.util\n"              # 3
        "\n"                              # 4
        "class Cart:\n"                   # 5
        "    def add(self, x):\n"         # 6
        "        util.slug(x)\n"          # 7
        "        make_slug(x)\n"          # 8
        "        shop.util.slug(x)\n"     # 9
        "        self.save()\n"           # 10
        "\n"                              # 11
        "    def save(self):\n"           # 12
        "        def inner():\n"          # 13
        "            return 1\n"          # 14
        "        return inner()\n"        # 15
    ),
    "repo-main/shop/util.py": (
        "def slug(x):\n"                  # 1
        "    return str(x)\n"             # 2
    ),
    "repo-main/main.py": (
        "from shop import Cart\n"         # 1
        "import json\n"                   # 2
        "\n"                              # 3
        "def run():\n"                    # 4
        "    Cart().add(1)\n"             # 5
        "    json.dumps({})\n"            # 6
    ),
}


def _by_qualname(result):
    return {
        f"{f['file']}:{f['details']['qualname']}": f for f in result["findings"] if f["kind"] == "function"
    }


def test_relative_absolute_and_aliased_imports_resolve(tmp_path):
    fns = _by_qualname(analyze_project(write_tree(tmp_path, PACKAGE)))
    callers = [(c["name"], c["call_line"]) for c in fns["repo-main/shop/util.py:slug"]["details"]["callers"]]
    assert callers == [("Cart.add", 7), ("Cart.add", 8), ("Cart.add", 9)]


def test_self_method_and_nested_helper_resolve(tmp_path):
    fns = _by_qualname(analyze_project(write_tree(tmp_path, PACKAGE)))
    save_callers = [(c["name"], c["call_line"]) for c in fns["repo-main/shop/core.py:Cart.save"]["details"]["callers"]]
    assert save_callers == [("Cart.add", 10)]
    inner_callers = fns["repo-main/shop/core.py:Cart.save.inner"]["details"]["callers"]
    assert [(c["name"], c["call_line"]) for c in inner_callers] == [("Cart.save", 15)]


def test_external_and_unknown_calls_stay_unresolved(tmp_path):
    fns = _by_qualname(analyze_project(write_tree(tmp_path, PACKAGE)))
    run_calls = fns["repo-main/main.py:run"]["details"]["calls"]
    # `Cart().add` has a call as its base, so it has no static name and is not listed.
    # Cart defines no __init__, and json is not a project module: both stay unresolved.
    assert run_calls == [
        {"name": "Cart", "line": 5, "target": None},
        {"name": "json.dumps", "line": 6, "target": None},
    ]


def test_reexport_through_package_init_resolves_to_class(tmp_path):
    root = write_tree(tmp_path, PACKAGE)
    index = SymbolIndex(parse_project(root).files)
    sym = index.resolve_path("repo-main.main", ["Cart"])
    assert sym is not None and sym.kind == "class"
    assert (sym.module, sym.qualname) == ("repo-main.shop.core", "Cart")
    assert index.resolve_path("repo-main.main", ["json"]) is None
