"""FastAPI entry point. Run with: uvicorn app.main:app --reload (from backend/)."""

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.ingest import IngestError
from app.routes import explain, health, practice, projects, security
from app.storage import NotFound

app = FastAPI(title="Vibe Decoded", version="0.1.0")

# The Vite dev server proxies /api, so CORS only matters when the frontend is served elsewhere.
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(config.settings.cors_origins),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

UPLOAD_OVERHEAD = 256 * 1024  # multipart boundaries and form fields


@app.middleware("http")
async def reject_oversized_uploads(request: Request, call_next):
    """Refuse bodies that declare a size over the cap before reading them."""
    if request.method == "POST" and request.url.path.rstrip("/") == "/api/projects":
        length = request.headers.get("content-length")
        cap = config.settings.max_upload_bytes
        if length and length.isdigit() and int(length) > cap + UPLOAD_OVERHEAD:
            return JSONResponse(
                status_code=413,
                content={
                    "detail": f"The archive is larger than {cap / (1024 * 1024):g} MB. Remove virtual "
                    "environments, data files, and images, then upload it again."
                },
            )
    return await call_next(request)


@app.exception_handler(IngestError)
async def ingest_error(_: Request, exc: IngestError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


@app.exception_handler(NotFound)
async def not_found(_: Request, __: NotFound) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content={"detail": "This project was not found. It may have been removed; upload the project again."},
    )


app.include_router(health.router)
app.include_router(projects.router)
app.include_router(explain.router)
app.include_router(practice.router)
app.include_router(security.router)

# Production: serve the built frontend from the same origin (mounted last, so /api wins).
# In development the Vite dev server serves the frontend and proxies /api here instead.
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", config.REPO_ROOT / "frontend" / "dist"))
if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
