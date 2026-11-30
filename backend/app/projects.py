"""Create projects (zip, GitHub, sample), analyze them, and load stored results."""

from __future__ import annotations

import hashlib
import secrets
import shutil
import tempfile
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app import config
from app.analyzer.parser import discover_python_files
from app.analyzer.runner import analyze_project
from app.ingest import Limits, download_github_zip, extract_zip, project_name_from_zip
from app.storage import NotFound, check_project_id, get_storage

SAMPLE_DIR = config.REPO_ROOT / "sample_project"
SAMPLE_NAME = "library-manager"


def limits() -> Limits:
    s = config.settings
    return Limits(max_upload_bytes=s.max_upload_bytes, max_files=s.max_files, max_file_bytes=s.max_file_bytes)


def new_project_id() -> str:
    return secrets.token_hex(8)


def _store(
    project_id: str, folder: Path, name: str, source: str, url: str | None = None, dropped: list[str] | None = None
) -> dict[str, Any]:
    """Analyze a local folder, then persist its source files, the results, and metadata.
    `dropped` lists upload entries that were not extracted (unsupported languages)."""
    result = analyze_project(folder)
    result["root"] = name
    if dropped:
        listed = [{"path": d, "reason": "Not a supported language"} for d in sorted(dropped)]
        result["skipped_files"] = (listed + result.get("skipped_files", []))[:500]
        result["skipped_file_count"] = result.get("skipped_file_count", 0) + len(dropped)
    paths = sorted(
        {f["path"] for f in result["files"]} | {e["file"] for e in result["parse_errors"]}
    )
    storage = get_storage()
    for rel in paths:
        storage.save_source(project_id, rel, (folder / rel).read_bytes())
    meta = {
        "id": project_id,
        "name": name,
        "source": source,
        "url": url,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": paths,
    }
    storage.save_json(project_id, "analysis.json", result)
    storage.save_json(project_id, "meta.json", meta)  # written last: its presence marks a complete project
    _cache_put(project_id, meta, result)
    return meta


def create_from_zip(data: bytes, filename: str | None) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="vd-") as tmp:
        folder = Path(tmp)
        dropped: list[str] = []
        extract_zip(data, folder, limits(), skipped=dropped)
        return _store(new_project_id(), folder, project_name_from_zip(filename), "zip", dropped=dropped)


def create_from_github(url: str) -> dict[str, Any]:
    name, data = download_github_zip(url, limits())
    with tempfile.TemporaryDirectory(prefix="vd-") as tmp:
        folder = Path(tmp)
        dropped: list[str] = []
        extract_zip(data, folder, limits(), skipped=dropped)
        return _store(new_project_id(), folder, name, "github", url=url.strip(), dropped=dropped)


ANALYZER_DIR = Path(__file__).resolve().parent / "analyzer"


def sample_project_id() -> str:
    """Stable id that changes when the sample's source or the analyzer's code changes,
    so a stored sample analysis is never served from an older analyzer."""
    digest = hashlib.sha256()
    for root in (SAMPLE_DIR, ANALYZER_DIR):
        paths, _ = discover_python_files(root)
        for p in paths:
            digest.update(p.relative_to(root).as_posix().encode())
            digest.update(p.read_bytes())
    return f"sample-{digest.hexdigest()[:12]}"


def create_sample() -> dict[str, Any]:
    project_id = sample_project_id()
    storage = get_storage()
    if storage.exists(project_id):
        return load_meta(project_id)
    with tempfile.TemporaryDirectory(prefix="vd-") as tmp:
        folder = Path(tmp) / SAMPLE_NAME
        shutil.copytree(SAMPLE_DIR, folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        return _store(project_id, folder, SAMPLE_NAME, "sample")


# ---- loading, with a small in-memory cache ------------------------------------------

_CACHE_SIZE = 16
_cache: "OrderedDict[str, tuple[dict, dict]]" = OrderedDict()
_lock = threading.Lock()


def _cache_put(project_id: str, meta: dict, analysis: dict) -> None:
    with _lock:
        _cache[project_id] = (meta, analysis)
        _cache.move_to_end(project_id)
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _load(project_id: str) -> tuple[dict, dict]:
    check_project_id(project_id)
    with _lock:
        if project_id in _cache:
            _cache.move_to_end(project_id)
            return _cache[project_id]
    storage = get_storage()
    meta = storage.load_json(project_id, "meta.json")
    analysis = storage.load_json(project_id, "analysis.json")
    if meta is None or analysis is None:
        raise NotFound(project_id)
    _cache_put(project_id, meta, analysis)
    return meta, analysis


def load_meta(project_id: str) -> dict[str, Any]:
    return _load(project_id)[0]


def load_analysis(project_id: str) -> dict[str, Any]:
    return _load(project_id)[1]


def read_source(project_id: str, rel_path: str) -> bytes:
    """Original bytes of a stored file. Only paths listed in the project's manifest are served."""
    meta = load_meta(project_id)
    if rel_path not in set(meta["files"]):
        raise NotFound(rel_path)
    return get_storage().read_source(project_id, rel_path)
