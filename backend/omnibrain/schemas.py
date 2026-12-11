"""Pydantic schemas for the API (safety baseline, Phase 0/1).

Validates request payloads and serializes response models. No internal IDs,
prompts, or env secrets appear in any response.
"""
from __future__ import annotations

from pydantic import BaseModel, Field, validator


class QuestionRequest(BaseModel):
    question: str = Field(..., description="User's question about United Airlines")

    @validator("question")
    def question_must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("The 'question' field must not be empty.")
        if len(v) > 2000:
            raise ValueError(
                "The 'question' field must be at most 2000 characters."
            )
        return v.strip()


class AnswerResponse(BaseModel):
    answer: str
    route: str
    sql_query: str | None = None
    image_used: str | None = None
    source_pages: list | None = None
    error_code: str | None = None