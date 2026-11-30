"""Walk a project folder and parse every .py file with `ast`.

Static analysis only: files are read as bytes and parsed. Nothing is imported or executed.
Parse failures are recorded, never raised.
"""

from __future__ import annotations

import ast
import io
import os
import re
import tokenize
from pathlib import Path

from app.analyzer.models import ParsedFile, ParseError, Project
from app.analyzer.scopes import walk_definitions

SKIP_DIRS = {
    "venv",
    ".venv",
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    "site-packages",
    ".tox",
    ".nox",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
}

_NEWLINE = re.compile(r"\r\n|\r|\n")


def count_lines(source: str) -> int:
    """Count lines the way Python's tokenizer does (\\n, \\r\\n, \\r), not str.splitlines()."""
    if not source:
        return 0
    n = len(_NEWLINE.findall(source))
    if not source.endswith(("\n", "\r")):
        n += 1
    return n


def module_name(rel_path: str) -> tuple[str, bool]:
    """'pkg/sub/mod.py' -> ('pkg.sub.mod', False); 'pkg/__init__.py' -> ('pkg', True)."""
    parts = rel_path[:-3].split("/")
    is_package = parts[-1] == "__init__"
    if is_package:
        parts = parts[:-1]
    return (".".join(parts) or "__init__"), is_package


def _is_virtualenv(dirpath: Path) -> bool:
    return (dirpath / "pyvenv.cfg").is_file()


def discover_python_files(root: Path) -> tuple[list[Path], list[str]]:
    """Return .py files under root (sorted) and the relative paths of skipped directories."""
    found: list[Path] = []
    skipped: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        keep = []
        for d in sorted(dirnames):
            full = current / d
            if d in SKIP_DIRS or full.is_symlink() or _is_virtualenv(full):
                skipped.append(full.relative_to(root).as_posix())
            else:
                keep.append(d)
        dirnames[:] = keep
        for name in filenames:
            full = current / name
            if name.endswith(".py") and full.is_file() and not full.is_symlink():
                found.append(full)
    found.sort(key=lambda p: p.relative_to(root).as_posix())
    return found, sorted(skipped)


def decode_source(data: bytes) -> str:
    """Decode using the PEP 263 coding cookie or BOM, defaulting to UTF-8."""
    encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
    return data.decode(encoding)


def parse_file(root: Path, path: Path) -> ParsedFile | ParseError:
    rel = path.relative_to(root).as_posix()
    try:
        data = path.read_bytes()
    except OSError as exc:
        return ParseError(file=rel, line=None, message=f"Could not read file: {exc.strerror or exc}")
    try:
        source = decode_source(data)
    except (SyntaxError, UnicodeDecodeError, LookupError) as exc:
        return ParseError(file=rel, line=None, message=f"Could not decode file: {exc}")
    try:
        tree = ast.parse(source, filename=rel, type_comments=False)
    except SyntaxError as exc:
        return ParseError(file=rel, line=exc.lineno, message=f"Syntax error: {exc.msg}")
    except (ValueError, RecursionError, MemoryError) as exc:
        return ParseError(file=rel, line=None, message=f"Could not parse file: {type(exc).__name__}")
    module, is_package = module_name(rel)
    return ParsedFile(
        path=rel,
        module=module,
        is_package=is_package,
        source=source,
        tree=tree,
        line_count=count_lines(source),
        definitions=list(walk_definitions(tree)),
    )


def parse_project(root: Path | str) -> Project:
    root = Path(root).resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Project root is not a folder: {root}")
    paths, skipped = discover_python_files(root)
    files: list[ParsedFile] = []
    errors: list[ParseError] = []
    for path in paths:
        result = parse_file(root, path)
        if isinstance(result, ParseError):
            errors.append(result)
        else:
            files.append(result)
    return Project(root_name=root.name, files=files, errors=errors, skipped=skipped)
