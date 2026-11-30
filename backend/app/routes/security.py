"""Security tab endpoints.

GET  /api/projects/{id}/security          every test (what it checks, languages, Passed / N issues / Not run) and all findings
POST /api/projects/{id}/security/explain  a validated AI explanation and fix for one finding; falls back to the
                                          deterministic text with "AI explanations are unavailable. Showing analysis only."
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import security_explain
from app.storage import NotFound

router = APIRouter(prefix="/api/projects", tags=["security"])

PROJECT_NOT_FOUND = "This project was not found. It may have been removed; upload the project again."


@router.get("/{project_id}/security")
def get_security(project_id: str) -> dict[str, Any]:
    try:
        return security_explain.report(project_id)
    except NotFound:
        raise HTTPException(404, PROJECT_NOT_FOUND)


class SecurityExplainRequest(BaseModel):
    finding_id: str = Field(min_length=1, max_length=1000)
    level: Literal["beginner", "exam", "interviewer"] = "beginner"
    language: Literal["en", "roman_urdu"] = "en"


@router.post("/{project_id}/security/explain")
def explain_finding(project_id: str, body: SecurityExplainRequest) -> dict[str, Any]:
    try:
        return security_explain.explain_finding(project_id, body.finding_id, body.level, body.language)
    except security_explain.FindingNotFound:
        raise HTTPException(404, "That finding is not in this project's security results. Reload the Security tab and pick it again.")
    except NotFound:
        raise HTTPException(404, PROJECT_NOT_FOUND)
