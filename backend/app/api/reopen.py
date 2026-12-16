"""Reopen requests (admin side): an investigator asks to reopen a closed case; an administrator approves or rejects.

Approving is the only way a CLOSED case changes status again (the decision endpoint refuses changes to closed
cases). Reopening sets the same case to REOPENED and clears the closure outcome; evidence, notes, findings,
reviews, timeline and audit history are untouched, and the current assignee is kept so the admin can keep or
reassign them. The investigator side (creating a request) lives in app/api/investigator.py.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import _audit, _get_case, case_dict
from app.database.session import get_db
from app.models import tables as T

router = APIRouter(prefix="/api/reopen-requests")
ADMIN = "investigator.demo"   # the admin app's acting user (no admin authentication in this prototype)


class DecideRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
    user_id: str = Field(default=ADMIN, min_length=1, max_length=60)


def request_dict(r: T.ReopenRequest) -> dict:
    return {"request_id": r.request_id, "case_id": r.case_id, "requested_by": r.requested_by, "reason": r.reason,
            "status": r.status, "requested_at": r.requested_at.isoformat(), "decided_by": r.decided_by,
            "decided_at": r.decided_at.isoformat() if r.decided_at else None, "decision_note": r.decision_note}


@router.get("")
def list_requests(db: Session = Depends(get_db), status: str | None = Query(None, pattern="^(PENDING|APPROVED|REJECTED)$"),
                  case_id: str | None = None):
    q = select(T.ReopenRequest).order_by(T.ReopenRequest.requested_at.desc(), T.ReopenRequest.request_id.desc())
    if status:
        q = q.where(T.ReopenRequest.status == status)
    if case_id:
        q = q.where(T.ReopenRequest.case_id == case_id)
    rows = db.scalars(q).all()
    names = {c.case_id: c.entity_name for c in db.scalars(select(T.Case).where(
        T.Case.case_id.in_({r.case_id for r in rows})))} if rows else {}
    return {"items": [{**request_dict(r), "entity_name": names.get(r.case_id)} for r in rows]}


def _pending(db: Session, request_id: int) -> T.ReopenRequest:
    r = db.get(T.ReopenRequest, request_id)
    if r is None:
        raise HTTPException(404, "Reopen request not found")
    if r.status != "PENDING":
        raise HTTPException(409, f"This request was already {r.status.lower()}.")
    return r


@router.post("/{request_id}/approve")
def approve(request_id: int, req: DecideRequest, db: Session = Depends(get_db)):
    r = _pending(db, request_id)
    c = _get_case(db, r.case_id)
    if c.status != "CLOSED":
        raise HTTPException(409, "Only a closed case can be reopened.")
    now, note = datetime.utcnow(), (req.note or "").strip() or None
    previous_outcome = c.closure_outcome
    r.status, r.decided_by, r.decided_at, r.decision_note = "APPROVED", req.user_id, now, note
    c.status, c.closure_outcome, c.updated_at = "REOPENED", None, now
    _audit(db, c.case_id, req.user_id, "REOPEN_APPROVED", note, request_id=r.request_id, requested_by=r.requested_by)
    _audit(db, c.case_id, req.user_id, "CASE_REOPENED", r.reason, from_status="CLOSED", to_status="REOPENED",
           previous_outcome=previous_outcome, request_id=r.request_id)
    db.commit()
    return {"request": request_dict(r), "case": case_dict(c)}


@router.post("/{request_id}/reject")
def reject(request_id: int, req: DecideRequest, db: Session = Depends(get_db)):
    r = _pending(db, request_id)
    now, note = datetime.utcnow(), (req.note or "").strip() or None
    r.status, r.decided_by, r.decided_at, r.decision_note = "REJECTED", req.user_id, now, note
    _audit(db, r.case_id, req.user_id, "REOPEN_REJECTED", note, request_id=r.request_id, requested_by=r.requested_by)
    db.commit()
    return {"request": request_dict(r)}
