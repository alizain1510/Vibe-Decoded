"""Liveness route."""

from typing import Any

from fastapi import APIRouter

router = APIRouter()


@router.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/api/languages")
def languages() -> dict[str, list[dict[str, Any]]]:
    """Languages that can be analyzed right now (grammar installed), with their extensions."""
    from app.analyzer.languages.registry import get_registry

    out = []
    for adapter in get_registry().adapters:
        labels: dict[str, list[str]] = {}
        own = getattr(adapter, "language_for", None)
        for ext in adapter.extensions:
            label = own(f"x{ext}")[1] if own else adapter.label
            labels.setdefault(label, []).append(ext)
        for label, exts in labels.items():
            out.append({"label": label, "extensions": exts, "ready": not adapter.missing_grammars()})
    return {"languages": out}
