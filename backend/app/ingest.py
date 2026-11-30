"""Turn an uploaded zip or a public GitHub repository into a folder of Python files.

Safety rules:
- The archive is never extracted with `extractall`. Each member path is validated and
  written by hand, inside the destination folder only (zip-slip and path traversal).
- Absolute paths, drive letters, and `..` reject the whole archive.
- Symlinks, directories, vendor folders (venv, node_modules, .git, ...), and files in unsupported
  languages are skipped. Source files are kept, plus the config files the security tests read
  (.env, .gitignore, requirements*.txt, package.json, Dockerfile, CI files); those are not counted as source.
- Caps: upload size, number of Python files, size of each file, total extracted size.
  Sizes are enforced while reading, so a forged header cannot cause a zip bomb.
- GitHub: only https://github.com/<owner>/<repo> URLs; the archive is downloaded over HTTPS
  from github.com / codeload.github.com only (no git clone, no hooks).
"""

from __future__ import annotations

import io
import re
import stat
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable
from urllib.parse import urlparse

from app.analyzer.parser import SKIP_DIRS
from app.analyzer.security import is_config_file

WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')
GITHUB_URL = re.compile(
    r"^https://github\.com/(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/(?P<repo>[A-Za-z0-9._-]{1,100}?)"
    r"(?:\.git)?(?:/tree/(?P<ref>[A-Za-z0-9._/-]{1,200}?))?/?$"
)
ALLOWED_DOWNLOAD_HOSTS = {"github.com", "codeload.github.com"}


class IngestError(Exception):
    """A problem with the user's upload. The message says what went wrong and how to fix it."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass(frozen=True)
class Limits:
    max_upload_bytes: int
    max_files: int
    max_file_bytes: int
    max_entries: int = 20_000
    max_total_bytes: int = 30 * 1024 * 1024

    @property
    def upload_mb(self) -> str:
        return f"{self.max_upload_bytes / (1024 * 1024):g} MB"

    @property
    def file_kb(self) -> str:
        return f"{self.max_file_bytes // 1024} KB"


# ---- zip ----------------------------------------------------------------------------


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def safe_member_path(name: str) -> list[str]:
    """Split a zip member name into safe path parts, or raise if it tries to escape."""
    name = name.replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or "\x00" in name:
        raise IngestError(
            f"The archive contains an unsafe path ({name[:80]}). "
            "Create the zip again from the project folder and upload it."
        )
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if ".." in parts:
        raise IngestError(
            f"The archive contains a path that points outside the project ({name[:80]}). "
            "Create the zip again from the project folder and upload it."
        )
    return parts


def _usable(parts: list[str]) -> bool:
    if any(p in SKIP_DIRS for p in parts[:-1]):
        return False
    for p in parts:
        if BAD_CHARS.search(p) or p.split(".")[0].lower() in WINDOWS_RESERVED or p.endswith((" ", ".")):
            return False
    return True


def _languages() -> tuple[set[str], dict[str, str], set[str]]:
    """Extensions any registered language adapter handles, extension -> language label, and
    extra non-source file names adapters read (package.json)."""
    from app.analyzer.languages.registry import get_registry

    registry = get_registry()
    labels = {}
    for a in registry.adapters:
        for ext in a.extensions:
            own = getattr(a, "language_for", None)
            labels[ext] = own(f"x{ext}")[1] if own else a.label
    return set(labels), labels, registry.extra_files()


def extract_zip(data: bytes, dest: Path, limits: Limits, skipped: list[str] | None = None) -> list[str]:
    """Write the archive's source files (every supported language) under `dest`.

    Returns their relative posix paths. Files in unsupported languages are not written; when
    `skipped` is given, their paths are appended to it so the project can list them.
    """
    extensions, labels, extras = _languages()
    if len(data) > limits.max_upload_bytes:
        raise IngestError(
            f"The archive is larger than {limits.upload_mb}. Remove virtual environments, "
            "data files, and images, then upload it again.",
            413,
        )
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = archive.infolist()
    except (zipfile.BadZipFile, ValueError, OSError):
        raise IngestError("This file is not a valid zip archive. Export the project as a .zip and try again.")
    if len(infos) > limits.max_entries:
        raise IngestError(
            f"The archive has more than {limits.max_entries} entries. Upload only the project's source folder.",
            413,
        )

    venv_roots = {
        tuple(safe_member_path(i.filename)[:-1]) for i in infos if i.filename.replace("\\", "/").endswith("pyvenv.cfg")
    }
    members: list[tuple[list[str], zipfile.ZipInfo]] = []
    unsupported: list[list[str]] = []
    extra_members: list[tuple[list[str], zipfile.ZipInfo]] = []
    for info in infos:
        parts = safe_member_path(info.filename)  # validates every entry, even skipped ones
        if info.is_dir() or not parts or _is_symlink(info):
            continue
        if not _usable(parts) or any(tuple(parts[: len(root)]) == root for root in venv_roots if root):
            continue
        if parts[-1] in extras or is_config_file("/".join(parts)):  # read by adapters or the security tests
            extra_members.append((parts, info))
            continue
        if Path(parts[-1]).suffix.lower() not in extensions:
            unsupported.append(parts)
            continue
        members.append((parts, info))

    others = sorted({label for label in labels.values() if label != "Python"})
    if not members:
        if others:
            raise IngestError(
                "No Python files or other supported source files (" + ", ".join(others) + ") were found in the "
                "archive. Zip the folder that contains your source code and try again."
            )
        raise IngestError(
            "No Python files were found in the archive. Vibe Decoded analyzes Python projects; "
            "zip the folder that contains your .py files and try again."
        )
    if len(members) > limits.max_files:
        per_language: dict[str, int] = {}
        for parts, _ in members:
            label = labels[Path(parts[-1]).suffix.lower()]
            per_language[label] = per_language.get(label, 0) + 1
        breakdown = ", ".join(f"{n} {label} files" for label, n in sorted(per_language.items(), key=lambda kv: -kv[1]))
        what = breakdown if len(per_language) == 1 else f"{len(members)} source files ({breakdown})"
        raise IngestError(
            f"The archive has {what} and the limit is {limits.max_files}. "
            "Upload a smaller part of the project, such as one package folder.",
            413,
        )
    members.extend(extra_members)  # package.json and similar: read by adapters, not counted as source

    # GitHub archives and "Compress folder" add one top folder; drop it so paths read naturally.
    tops = {parts[0] for parts, _ in members}
    strip = 1 if len(tops) == 1 and all(len(parts) > 1 for parts, _ in members) else 0
    if skipped is not None:
        for parts in unsupported:
            same_top = strip and len(parts) > 1 and parts[0] in tops
            skipped.append("/".join(parts[1:] if same_top else parts))

    dest = dest.resolve()
    written: list[str] = []
    total = 0
    for parts, info in members:
        rel_parts = parts[strip:]
        rel = "/".join(rel_parts)
        if info.file_size > limits.max_file_bytes:
            raise IngestError(
                f"{rel} is larger than {limits.file_kb}. Remove generated or data files from the archive and try again.",
                413,
            )
        with archive.open(info) as src:
            content = src.read(limits.max_file_bytes + 1)
        if len(content) > limits.max_file_bytes:
            raise IngestError(
                f"{rel} is larger than {limits.file_kb}. Remove generated or data files from the archive and try again.",
                413,
            )
        total += len(content)
        if total > limits.max_total_bytes:
            raise IngestError("The extracted project is too large. Upload only the source folder.", 413)
        target = dest.joinpath(*rel_parts).resolve()
        if dest not in target.parents:
            raise IngestError("The archive contains a path that points outside the project.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        written.append(PurePosixPath(*rel_parts).as_posix())
    return sorted(written)


def project_name_from_zip(filename: str | None) -> str:
    stem = Path(filename or "project.zip").stem
    return re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-") or "project"


# ---- GitHub ---------------------------------------------------------------------------


def parse_github_url(url: str) -> tuple[str, str, str | None]:
    """Return (owner, repo, ref) for a public GitHub repository URL."""
    match = GITHUB_URL.match(url.strip())
    if not match or ".." in (match.group("ref") or ""):
        raise IngestError(
            "That link is not a GitHub repository URL. Paste a link like https://github.com/name/project."
        )
    return match.group("owner"), match.group("repo"), match.group("ref")


class _GitHubOnlyRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_DOWNLOAD_HOSTS:
            raise IngestError("GitHub redirected the download somewhere unexpected. Upload the project as a zip instead.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_limited(url: str, max_bytes: int, timeout: float = 20.0) -> bytes:
    """HTTPS GET restricted to GitHub hosts, reading at most max_bytes + 1."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_DOWNLOAD_HOSTS:
        raise IngestError("Only GitHub downloads are allowed.")
    opener = urllib.request.build_opener(_GitHubOnlyRedirects())
    request = urllib.request.Request(url, headers={"User-Agent": "vibe-decoded"})
    with opener.open(request, timeout=timeout) as response:
        length = response.headers.get("Content-Length")
        if length and length.isdigit() and int(length) > max_bytes:
            return b"\x00" * (max_bytes + 1)
        return response.read(max_bytes + 1)


def download_github_zip(
    url: str, limits: Limits, fetch: Callable[[str, int], bytes] = fetch_limited
) -> tuple[str, bytes]:
    """Download a repository archive. Returns (project name, zip bytes)."""
    owner, repo, ref = parse_github_url(url)
    archive_url = f"https://github.com/{owner}/{repo}/archive/{ref or 'HEAD'}.zip"
    try:
        data = fetch(archive_url, limits.max_upload_bytes)
    except IngestError:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise IngestError(
                f"GitHub has no public repository at {owner}/{repo}"
                + (f" with branch {ref}" if ref else "")
                + ". Check the link and make sure the repository is public."
            )
        raise IngestError(f"GitHub refused the download (status {exc.code}). Try again in a minute or upload a zip.", 502)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise IngestError("GitHub could not be reached. Check your connection, then try again or upload a zip.", 502)
    if len(data) > limits.max_upload_bytes:
        raise IngestError(
            f"The repository archive is larger than {limits.upload_mb}. "
            "Download it, keep only the Python source folder, and upload that as a zip.",
            413,
        )
    return repo, data
