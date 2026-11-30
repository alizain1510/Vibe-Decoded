"""POST /api/projects/{id}/explain: a validated, cached explanation of one function or class.

When the LLM is unavailable this still returns 200 with `status: "unavailable"` and the
message "AI explanations are unavailable. Showing analysis only." so the UI can fall back.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import explain as explain_service
from app.storage import NotFound

router = APIRouter(prefix="/api/projects", tags=["explain"])


class ExplainRequest(BaseModel):
    node_id: str = Field(min_length=1, max_length=500)
    level: Literal["beginner", "exam", "interviewer"] = "beginner"
    language: Literal["en", "roman_urdu"] = "en"


@router.post("/{project_id}/explain")
def explain(project_id: str, body: ExplainRequest) -> dict[str, Any]:
    try:
        return explain_service.explain(project_id, body.node_id, body.level, body.language)
    except explain_service.NodeNotFound:
        raise HTTPException(
            404, "Only functions and classes can be explained. Pick one in the project tree or the table."
        )
    except NotFound:
        raise HTTPException(404, "This project was not found. It may have been removed; upload the project again.")
