from app.analyzer.parser import count_lines, module_name, parse_project

from .conftest import BASIC, write_tree


def test_parses_valid_files_and_records_syntax_error_without_crashing():
    project = parse_project(BASIC)
    assert [f.path for f in project.files] == ["helpers.py", "shop.py"]
    assert len(project.errors) == 1
    error = project.errors[0]
    assert error.file == "broken.py"
    assert error.line == 1
    assert error.message.startswith("Syntax error")


def test_skips_vendor_and_cache_directories(tmp_path):
    write_tree(
        tmp_path,
        {
            "app.py": "x = 1\n",
            "venv/lib/thing.py": "y = 2\n",
            ".git/hooks/hook.py": "z = 3\n",
            "node_modules/pkg/a.py": "a = 1\n",
            "src/__pycache__/cached.py": "b = 1\n",
            "custom_env/pyvenv.cfg": "home = /usr\n",
            "custom_env/lib/site.py": "c = 1\n",
            "src/real.py": "d = 1\n",
        },
    )
    project = parse_project(tmp_path)
    assert [f.path for f in project.files] == ["app.py", "src/real.py"]
    assert "venv" in project.skipped and "custom_env" in project.skipped


def test_bom_and_coding_cookie_do_not_shift_lines(tmp_path):
    (tmp_path / "bom.py").write_bytes(b"\xef\xbb\xbfdef f():\n    return 1\n")
    (tmp_path / "latin.py").write_bytes(b"# -*- coding: latin-1 -*-\ns = '\xe9'\ndef g():\n    pass\n")
    project = parse_project(tmp_path)
    assert not project.errors
    trees = {f.path: f.tree for f in project.files}
    assert trees["bom.py"].body[0].lineno == 1
    assert trees["latin.py"].body[1].lineno == 3


def test_undecodable_and_null_byte_files_are_errors_not_crashes(tmp_path):
    (tmp_path / "bad_utf8.py").write_bytes(b"x = '\xff\xfe'\n")
    (tmp_path / "null_byte.py").write_bytes(b"x = 1\x00\n")
    project = parse_project(tmp_path)
    assert project.files == []
    assert sorted(e.file for e in project.errors) == ["bad_utf8.py", "null_byte.py"]


def test_count_lines_matches_python_newline_rules():
    assert count_lines("") == 0
    assert count_lines("a\nb\n") == 2
    assert count_lines("a\nb") == 2
    assert count_lines("a\r\nb\rc\n") == 3
    assert count_lines("a\x0cb\n") == 1  # form feed is not a line break for Python


def test_module_names():
    assert module_name("pkg/sub/mod.py") == ("pkg.sub.mod", False)
    assert module_name("pkg/__init__.py") == ("pkg", True)
    assert module_name("app.py") == ("app", False)
