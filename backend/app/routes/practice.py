"""Practice endpoints: questions from a module's own code, and answers graded against it."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import practice
from app.storage import NotFound

router = APIRouter(prefix="/api/projects", tags=["practice"])

PROJECT_NOT_FOUND = "This project was not found. It may have been removed; upload the project again."


class QuestionsRequest(BaseModel):
    module: str = Field(min_length=1, max_length=500)
    level: Literal["beginner", "exam", "interviewer"] = "exam"
    language: Literal["en", "roman_urdu"] = "en"


class GradeRequest(BaseModel):
    node_id: str = Field(min_length=1, max_length=500)
    question: str = Field(min_length=1, max_length=600)
    answer: str = Field(max_length=4000)
    level: Literal["beginner", "exam", "interviewer"] = "exam"
    language: Literal["en", "roman_urdu"] = "en"


@router.post("/{project_id}/practice/questions")
def questions(project_id: str, body: QuestionsRequest) -> dict[str, Any]:
    try:
        return practice.generate_questions(project_id, body.module, body.level, body.language)
    except NotFound:
        raise HTTPException(404, f"No module named {body.module[:120]} in this project. Pick a module from the list.")


@router.post("/{project_id}/practice/grade")
def grade(project_id: str, body: GradeRequest) -> dict[str, Any]:
    if not body.answer.strip():
        raise HTTPException(400, "Write an answer first, then check it.")
    try:
        return practice.grade_answer(project_id, body.node_id, body.question, body.answer, body.level, body.language)
    except practice.NodeNotFound:
        raise HTTPException(404, "That question no longer matches the code. Start practice again.")
    except NotFound:
        raise HTTPException(404, PROJECT_NOT_FOUND)
