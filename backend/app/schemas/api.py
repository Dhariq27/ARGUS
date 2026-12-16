"""Request schemas (validated by Pydantic)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

CLOSURE_OUTCOMES = ["No issue identified", "Insufficient evidence", "Potential FWA", "Substantiated",
                    "Referred for further investigation"]
ACTIONS = Literal["ASSIGN", "ADD_NOTE", "MARK_UNDER_REVIEW", "ESCALATE", "MONITOR", "CLOSE"]


class AnalyzeRequest(BaseModel):
    source: Literal["demo", "uploaded"] = "demo"
    user_id: str = Field(default="investigator.demo", max_length=60)


class BriefRequest(BaseModel):
    user_id: str = Field(default="investigator.demo", max_length=60)
    regenerate: bool = False


class DecisionRequest(BaseModel):
    action: ACTIONS
    user_id: str = Field(default="investigator.demo", min_length=1, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)
    assignee: str | None = Field(default=None, max_length=60)
    closure_outcome: str | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.action == "CLOSE" and self.closure_outcome not in CLOSURE_OUTCOMES:
            raise ValueError(f"closure_outcome must be one of {CLOSURE_OUTCOMES}")
        if self.action == "ASSIGN" and not self.assignee:
            raise ValueError("assignee is required for ASSIGN")
        if self.action == "ADD_NOTE" and not (self.notes and self.notes.strip()):
            raise ValueError("notes are required for ADD_NOTE")
        return self


class AuditViewRequest(BaseModel):
    user_id: str = Field(default="investigator.demo", max_length=60)
    action: Literal["CASE_VIEWED", "EVIDENCE_VIEWED", "BRIEF_VIEWED", "NETWORK_VIEWED"]
