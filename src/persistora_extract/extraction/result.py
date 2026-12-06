"""Per-field result records shared by all extraction modes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..models import BBoxT


class Evidence(BaseModel):
    page: int | None = None
    text: str | None = None
    bbox: BBoxT | None = None


class Quality(BaseModel):
    """Heuristic quality indicator. NOT a calibrated probability."""

    kind: str = "heuristic"
    score: float = 0.0
    level: str = "low"
    signals: list[str] = Field(default_factory=list)


class FieldValidation(BaseModel):
    status: str = "not_validated"  # valid | invalid | rule_failed | missing_required | not_validated
    messages: list[str] = Field(default_factory=list)


class FieldResult(BaseModel):
    path: str
    value: Any = None
    status: str = "missing"  # extracted | missing
    method: str | None = None
    evidence: Evidence | None = None
    validation: FieldValidation = Field(default_factory=FieldValidation)
    quality: Quality = Field(default_factory=Quality)
    grounded: bool | None = None
    notes: list[str] = Field(default_factory=list)
    # Why a person should check this value even though it was extracted and no rule failed:
    # the document was ambiguous (two candidate suppliers, a rate but no amount, ...). Empty
    # when the extractor has no doubt of its own. The review screen raises each reason as an issue.
    review: list[str] = Field(default_factory=list)


def level_for(score: float) -> str:
    if score >= 0.8:
        return "high"
    if score >= 0.55:
        return "medium"
    return "low"
