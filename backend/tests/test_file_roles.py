"""File roles: one fixture file per role, the fallback purpose sentence, and dependency lists."""

from pathlib import Path

import pytest

from app.analyzer.files import ROLES, describe_files, fallback_purpose
from app.analyzer.runner import analyze_project

FIXTURES = Path(__file__).parent / "fixtures"
ROLE_FIXTURE = FIXTURES / "file_roles"
SAMPLE = Path(__file__).resolve().parents[2] / "sample_project"


@pytest.fixture(scope="module")
def roles():
    return analyze_project(ROLE_FIXTURE)["file_info"]


@pytest.fixture(scope="module")
def sample():
    return analyze_project(SAMPLE)["file_info"]


def evidence(info):
    return [(e["text"], e["start_line"], e["end_line"]) for e in info["evidence"]]


# ---- one test per role ----------------------------------------------------------------------


def test_entry_point_from_main_block(roles):
    f = roles["runner.py"]
    assert f["role"] == "entry_point" and f["role_label"] == "Entry point"
    assert evidence(f) == [("runner.py runs this block when it is started directly, calling run.", 9, 10)]
    assert f["entry_points"][0]["concept"] == "main_block"


def test_entry_point_from_file_name_only(roles):
    f = roles["main.py"]
    assert f["role"] == "entry_point"
    assert evidence(f) == [("The file is named main.py, a common name for a program's starting file.", None, None)]


def test_api_layer(roles):
    f = roles["routes.py"]
    assert f["role"] == "api"
    assert evidence(f) == [
        ("It handles the web route GET /users.", 9, 11),
        ("It defines an APIRouter, which groups web routes.", 6, 6),
    ]


def test_data_models(roles):
    f = roles["models.py"]
    assert f["role"] == "models"
    assert evidence(f) == [("User is a dataclass.", 4, 7), ("Order is a dataclass.", 10, 13)]


def test_configuration(roles):
    f = roles["settings.py"]
    assert f["role"] == "config"
    assert evidence(f) == [
        ("It reads environment variables at lines 3, 4.", 3, 3),
        ("It defines 3 constants: DEBUG, DATABASE_URL and PAGE_SIZE.", 3, 3),
        ("The file is named settings.py, a common name for configuration.", None, None),
    ]


def test_utilities(roles):
    f = roles["helpers.py"]
    assert f["role"] == "utilities"
    assert evidence(f)[0] == ("It defines 3 standalone functions averaging 2 lines, and no classes.", 1, 10)


def test_database_access(roles):
    f = roles["db.py"]
    assert f["role"] == "database"
    assert evidence(f) == [
        ("It imports the database library sqlite3.", 1, 1),
        ("It contains an SQL statement at line 9.", 9, 9),
    ]


def test_tests(roles):
    f = roles["tests/test_helpers.py"]
    assert f["role"] == "tests"
    assert evidence(f) == [
        ("The file name test_helpers.py follows a test naming convention.", None, None),
        ("It defines 2 test functions: test_slug and test_clamp.", 4, 5),
        ("It has 3 assertions at lines 5, 9, 10.", 5, 5),
    ]


def test_ui_view(roles):
    f = roles["window.py"]
    assert f["role"] == "ui"
    assert evidence(f) == [("It imports the UI library tkinter.", 1, 1)]


def test_weak_evidence_is_general_not_a_guess(roles):
    f = roles["service.py"]  # one class and one function: no role has enough evidence
    assert f["role"] == "general"
    assert evidence(f) == [("No role has enough evidence, so none is guessed.", None, None)]


def test_empty_file_is_other(roles):
    f = roles["pkg/__init__.py"]
    assert f["role"] == "other"
    assert f["purpose"] == "Defines no functions or classes."


def test_every_role_is_covered_by_the_fixture(roles):
    assert {f["role"] for f in roles.values()} == set(ROLES)


def test_ui_component_in_tsx():
    info = analyze_project(FIXTURES / "typescript")["file_info"]
    w = info["Widget.tsx"]
    assert w["role"] == "ui"
    assert w["evidence"][0]["text"] == "It defines the UI component Widget."


def test_java_and_c_roles():
    java = analyze_project(FIXTURES / "java")["file_info"]
    assert java["src/main/java/com/shop/App.java"]["role"] == "entry_point"
    assert java["src/main/java/com/shop/ProductController.java"]["role"] == "api"
    c = analyze_project(FIXTURES / "c")["file_info"]
    assert c["list.h"]["role"] == "models"
    assert c["list.h"]["purpose"] == "Defines 2 structs (Node and Tree). Used by list.c and main.c."
    assert c["main.c"]["role"] == "entry_point"


def test_sample_project_roles(sample):
    assert {p: f["role"] for p, f in sample.items()} == {
        "admin.py": "database",  # intentional security examples: sqlite3 and SQL
        "app.py": "entry_point",
        "config.py": "config",
        "library.py": "general",
        "models.py": "models",
        "search.py": "utilities",
        "utils.py": "utilities",
    }


# ---- fallback sentence -----------------------------------------------------------------------


def test_fallback_sentences(roles, sample):
    assert sample["models.py"]["purpose"] == (
        "Defines 8 classes (Person, Member, Librarian and 5 more) with 22 methods. Used by app.py and library.py."
    )
    assert sample["library.py"]["purpose"] == (
        "Defines 1 class (Library) with 9 methods. Depends on config.py, models.py and utils.py. Used by app.py."
    )
    assert sample["app.py"]["purpose"] == (
        "Defines 4 functions. The program can start here (line 54). "
        "Depends on library.py, models.py, search.py and 1 more."
    )
    assert roles["routes.py"]["purpose"] == (
        "Defines 1 function. Handles 1 web route (GET /users). Depends on db.py and models.py."
    )
    assert roles["settings.py"]["purpose"] == (
        "Defines 3 constants (DEBUG, DATABASE_URL and PAGE_SIZE) and no functions or classes."
    )


def test_fallback_matches_the_example_shape():
    info = {
        "classes": [{"name": n, "type_kind": "class"} for n in ("Library", "Book", "Member")],
        "method_count": 0, "standalone_function_count": 5, "entry_points": [], "depends_on": [],
        "used_by": [{"file": "app.py", "lines": [1]}, {"file": "search.py", "lines": [2]}],
    }
    assert fallback_purpose(info) == "Defines 3 classes (Library, Book and Member) and 5 functions. Used by app.py and search.py."


# ---- dependency lists ------------------------------------------------------------------------


def test_depends_on_and_used_by_with_import_lines(roles):
    assert roles["routes.py"]["depends_on"] == [{"file": "db.py", "lines": [3]}, {"file": "models.py", "lines": [4]}]
    assert roles["routes.py"]["used_by"] == []
    assert roles["models.py"]["used_by"] == [{"file": "db.py", "lines": [3]}, {"file": "routes.py", "lines": [4]}]
    assert roles["service.py"]["used_by"] == [{"file": "main.py", "lines": [1]}, {"file": "runner.py", "lines": [2]}]
    assert roles["helpers.py"]["used_by"] == [{"file": "tests/test_helpers.py", "lines": [1]}]


def test_dependency_lists_agree_with_each_other(sample):
    for path, f in sample.items():
        for d in f["depends_on"]:
            assert path in [u["file"] for u in sample[d["file"]]["used_by"]]
    assert [d["file"] for d in sample["app.py"]["depends_on"]] == ["library.py", "models.py", "search.py", "utils.py"]
    assert [u["file"] for u in sample["utils.py"]["used_by"]] == ["app.py", "library.py"]


def test_definitions_libraries_and_key_items(roles, sample):
    db = roles["db.py"]
    assert [f["name"] for f in db["functions"]] == ["fetch_users"]
    assert db["libraries"] == [{"name": "sqlite3", "stdlib": True}]
    lib = sample["library.py"]
    assert [k["name"] for k in lib["key_items"]] == ["Library"]
    assert lib["class_count"] == 1 and lib["method_count"] == 9 and lib["function_count"] == 9
    assert sample["app.py"]["entry_points"][0]["start_line"] == 54


def test_describe_files_never_reads_missing_text():
    """A file whose text cannot be read still gets a role from its findings (no crash)."""
    analysis = analyze_project(ROLE_FIXTURE)
    info = describe_files(analysis, lambda path: None)
    assert info["runner.py"]["role"] == "entry_point"
    assert info["pkg/__init__.py"]["role"] == "other"
