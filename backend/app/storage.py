"""Storage adapter. Local disk by default; S3 when STORAGE_BACKEND=s3.

Both implementations share one interface, so swapping the backing service is a config change.
Layout (local root or S3 prefix):

    projects/<project_id>/meta.json
    projects/<project_id>/analysis.json
    projects/<project_id>/source/<relative path>.py   (original bytes, never modified)
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

PROJECT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{5,47}$")
JSON_NAME = re.compile(r"^[a-z0-9_.-]{1,64}\.json$")


class NotFound(Exception):
    pass


def check_project_id(project_id: str) -> str:
    if not PROJECT_ID.match(project_id or ""):
        raise NotFound(project_id)
    return project_id


def check_rel_path(rel: str) -> str:
    """A relative posix path with no traversal, absolute parts, or backslashes."""
    if not rel or "\\" in rel or "\x00" in rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        raise NotFound(rel)
    parts = PurePosixPath(rel).parts
    if any(p in ("..", ".", "") for p in parts):
        raise NotFound(rel)
    return "/".join(parts)


def check_json_name(name: str) -> str:
    if not JSON_NAME.match(name):
        raise ValueError(f"Invalid stored document name: {name}")
    return name


class Storage(Protocol):
    def save_source(self, project_id: str, rel_path: str, data: bytes) -> None: ...
    def read_source(self, project_id: str, rel_path: str) -> bytes: ...
    def save_json(self, project_id: str, name: str, obj: Any) -> None: ...
    def load_json(self, project_id: str, name: str) -> Any | None: ...
    def exists(self, project_id: str) -> bool: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def _project_dir(self, project_id: str) -> Path:
        return self.root / "projects" / check_project_id(project_id)

    def save_source(self, project_id: str, rel_path: str, data: bytes) -> None:
        base = (self._project_dir(project_id) / "source").resolve()
        target = (base / check_rel_path(rel_path)).resolve()
        if base not in target.parents:
            raise NotFound(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read_source(self, project_id: str, rel_path: str) -> bytes:
        base = (self._project_dir(project_id) / "source").resolve()
        target = (base / check_rel_path(rel_path)).resolve()
        if base not in target.parents or not target.is_file():
            raise NotFound(rel_path)
        return target.read_bytes()

    def save_json(self, project_id: str, name: str, obj: Any) -> None:
        path = self._project_dir(project_id) / check_json_name(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj), encoding="utf-8")
        tmp.replace(path)

    def load_json(self, project_id: str, name: str) -> Any | None:
        try:
            path = self._project_dir(project_id) / check_json_name(name)
        except NotFound:
            return None
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def exists(self, project_id: str) -> bool:
        try:
            return (self._project_dir(project_id) / "meta.json").is_file()
        except NotFound:
            return False


class S3Storage:
    """Same layout in an S3 bucket. `client` can be injected for tests."""

    def __init__(self, bucket: str, prefix: str = "", region: str | None = None, client: Any = None):
        if not bucket:
            raise ValueError("S3_BUCKET must be set when STORAGE_BACKEND=s3.")
        if client is None:
            import boto3

            client = boto3.client("s3", region_name=region)
        self.client = client
        self.bucket = bucket
        self.prefix = prefix if (not prefix or prefix.endswith("/")) else prefix + "/"

    def _key(self, project_id: str, *parts: str) -> str:
        return f"{self.prefix}projects/{check_project_id(project_id)}/" + "/".join(parts)

    def _get(self, key: str) -> bytes | None:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except Exception as exc:  # botocore ClientError NoSuchKey, or a missing key in a fake
            code = getattr(exc, "response", {}).get("Error", {}).get("Code") if hasattr(exc, "response") else None
            if code in (None, "NoSuchKey", "404"):
                return None
            raise

    def save_source(self, project_id: str, rel_path: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=self._key(project_id, "source", check_rel_path(rel_path)), Body=data)

    def read_source(self, project_id: str, rel_path: str) -> bytes:
        data = self._get(self._key(project_id, "source", check_rel_path(rel_path)))
        if data is None:
            raise NotFound(rel_path)
        return data

    def save_json(self, project_id: str, name: str, obj: Any) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=self._key(project_id, check_json_name(name)),
            Body=json.dumps(obj).encode("utf-8"),
            ContentType="application/json",
        )

    def load_json(self, project_id: str, name: str) -> Any | None:
        try:
            data = self._get(self._key(project_id, check_json_name(name)))
        except NotFound:
            return None
        return json.loads(data) if data is not None else None

    def exists(self, project_id: str) -> bool:
        try:
            return self._get(self._key(project_id, "meta.json")) is not None
        except NotFound:
            return False


_override: Storage | None = None
_default: Storage | None = None


def get_storage() -> Storage:
    """The configured storage backend (created once)."""
    global _default
    if _override is not None:
        return _override
    if _default is None:
        from app import config

        s = config.settings
        if s.storage_backend == "s3":
            _default = S3Storage(s.s3_bucket, s.s3_prefix, s.aws_region)
        elif s.storage_backend == "local":
            _default = LocalStorage(s.data_dir)
        else:
            raise ValueError(f"Unknown STORAGE_BACKEND {s.storage_backend!r}; use 'local' or 's3'.")
    return _default


def set_storage(storage: Storage | None) -> None:
    """Override the backend (tests, or a finale-day swap)."""
    global _override
    _override = storage
