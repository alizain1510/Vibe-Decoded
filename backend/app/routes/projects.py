"""Project endpoints: create (zip, GitHub URL, sample) and query stored analysis results."""

from __future__ import annotations

import io
import tokenize
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app import config, export, projects
from app.flow import DEFAULT_MAX_DEPTH, MAX_DEPTH_LIMIT, EntryNotFound, build_flow
from app.ingest import IngestError
from app.storage import NotFound

router = APIRouter(prefix="/api/projects", tags=["projects"])

PROJECT_NOT_FOUND = "This project was not found. It may have been removed; upload the project again."


def _created(meta: dict[str, Any]) -> dict[str, Any]:
    analysis = projects.load_analysis(meta["id"])
    return {"project_id": meta["id"], "name": meta["name"], "source": meta["source"], "summary": analysis["summary"]}


async def _read_upload(upload: UploadFile) -> bytes:
    limit = config.settings.max_upload_bytes
    chunks, size = [], 0
    while True:
        chunk = await upload.read(64 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise IngestError(
                f"The archive is larger than {limit / (1024 * 1024):g} MB. Remove virtual environments, "
                "data files, and images, then upload it again.",
                413,
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("", status_code=201)
async def create_project(request: Request) -> dict[str, Any]:
    """Multipart form with a `file` field (.zip), or a `url` field (form or JSON) for a public GitHub repo."""
    content_type = request.headers.get("content-type", "")
    upload, url = None, None
    if content_type.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
        form = await request.form(max_files=1, max_fields=4)
        field = form.get("file")
        upload = field if isinstance(field, UploadFile) else None
        url = form.get("url") if isinstance(form.get("url"), str) else None
    elif content_type.startswith("application/json"):
        try:
            body = await request.json()
        except ValueError:
            body = None
        url = body.get("url") if isinstance(body, dict) and isinstance(body.get("url"), str) else None

    if upload is not None and upload.filename:
        data = await _read_upload(upload)
        meta = await run_in_threadpool(projects.create_from_zip, data, upload.filename)
    elif url and url.strip():
        meta = await run_in_threadpool(projects.create_from_github, url)
    else:
        raise HTTPException(
            400, "Nothing to analyze. Choose a .zip file or paste a public GitHub link, then try again."
        )
    return _created(meta)


@router.post("/sample", status_code=201)
def create_sample_project() -> dict[str, Any]:
    return _created(projects.create_sample())


def _analysis(project_id: str) -> dict[str, Any]:
    try:
        return projects.load_analysis(project_id)
    except NotFound:
        raise HTTPException(404, PROJECT_NOT_FOUND)


@router.get("/{project_id}/summary")
def get_summary(project_id: str) -> dict[str, Any]:
    analysis = _analysis(project_id)
    meta = projects.load_meta(project_id)
    return {
        "project": {k: meta[k] for k in ("id", "name", "source", "url", "created_at")},
        "summary": analysis["summary"],
        "files": analysis["files"],
        "file_info": projects.file_info(project_id),
        "parse_errors": analysis["parse_errors"],
        "external_libraries": analysis["external_libraries"],
        "skipped_dirs": analysis["skipped_dirs"],
        "skipped_files": analysis.get("skipped_files", []),
        "skipped_file_count": analysis.get("skipped_file_count", 0),
    }


@router.get("/{project_id}/findings")
def get_findings(project_id: str, kind: str | None = None, file: str | None = None) -> dict[str, Any]:
    findings = _analysis(project_id)["findings"]
    if kind:
        findings = [f for f in findings if f["kind"] == kind]
    if file:
        findings = [f for f in findings if f["file"] == file]
    return {"findings": findings, "count": len(findings)}


@router.get("/{project_id}/graph")
def get_graph(project_id: str) -> dict[str, Any]:
    return _analysis(project_id)["graph"]


@router.get("/{project_id}/files/{path:path}")
def get_file(project_id: str, path: str) -> Response:
    """The original, unmodified bytes, so line numbers match the analysis exactly."""
    try:
        data = projects.read_source(project_id, path)
    except NotFound:
        raise HTTPException(
            404, f"No file named {path[:120]} in this project. Pick a file from the project tree."
        )
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
    except SyntaxError:
        encoding = "utf-8"
    charset = "utf-8" if encoding == "utf-8-sig" else encoding
    return Response(
        content=data,
        media_type=f"text/plain; charset={charset}",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
    )


@router.get("/{project_id}/export")
def get_export(
    project_id: str,
    format: str = Query("markdown", pattern="^(markdown|cheatsheet)$"),
    sections: str | None = Query(None, max_length=200),
) -> Response:
    """Markdown docs (format=markdown, optional sections=readme,description,...) or a one-page cheat sheet."""
    _analysis(project_id)
    wanted = [s for s in (sections.split(",") if sections else []) if s in export.SECTIONS] or None
    if sections is not None and not wanted:
        raise HTTPException(400, "Pick at least one section to export.")
    text = export.build_cheatsheet(project_id) if format == "cheatsheet" else export.build_markdown(project_id, wanted)
    name = projects.load_meta(project_id)["name"]
    filename = f"{name}-{'cheat-sheet' if format == 'cheatsheet' else 'docs'}.md"
    return Response(
        content=text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{project_id}/flow")
def get_flow(
    project_id: str,
    entry: str = Query(..., min_length=1, max_length=500),
    max_depth: int = Query(DEFAULT_MAX_DEPTH, ge=1, le=MAX_DEPTH_LIMIT),
) -> dict[str, Any]:
    analysis = _analysis(project_id)
    try:
        return build_flow(analysis, entry, max_depth)
    except EntryNotFound:
        raise HTTPException(
            404, "No function matches that entry. Pick an entry function from the list and try again."
        )
