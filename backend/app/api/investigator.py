"""Investigator API, used only by the Investigator PWA (investigator/).

Every case endpoint is scoped to the signed-in investigator: a case is visible only while the admin has it
assigned to them (cases.assigned_to == investigator name). Reads and decisions delegate to the existing
functions in routes.py, so scoring, guardrails and audit logging live in one place for both apps.
Responses are sent with `Cache-Control: no-store` so case data is not kept in browser or proxy caches.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import routes
from app.api.reopen import request_dict
from app.database.session import get_db
from app.models import tables as T
from app.schemas.api import BriefRequest, DecisionRequest
from app.services.investigator_auth import (current_investigator, ensure_roster, hash_password, issue_token,
                                            verify_password)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/investigator", dependencies=[Depends(_no_store)])
# Read by the admin app (no investigator sign-in): who can be assigned a case.
directory_router = APIRouter(prefix="/api", dependencies=[Depends(_no_store)])


@directory_router.get("/investigators")
def list_investigators(db: Session = Depends(get_db)):
    """Active investigators from the shared database (seeded roster + self-registered accounts)."""
    ensure_roster(db)
    rows = db.scalars(select(T.Investigator).where(T.Investigator.active.is_(True)).order_by(T.Investigator.name)).all()
    return {"items": [{"investigator_id": i.investigator_id, "name": i.name, "title": i.title, "email": i.email}
                      for i in rows]}

VERDICTS = ("CONFIRMED", "DISPUTED", "NEEDS_RECORDS")
FINDING_CATEGORIES = ["Records review", "Billing pattern", "Member contact", "Provider contact", "Site visit",
                      "Referral / ownership", "Other"]


# ----------------------------------------------------------------- schemas
class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=200)


class ActionRequest(BaseModel):
    # ASSIGN is deliberately absent: assignment is the admin's responsibility.
    action: Literal["ADD_NOTE", "MARK_UNDER_REVIEW", "MONITOR", "ESCALATE", "CLOSE"]
    notes: str | None = Field(default=None, max_length=4000)
    closure_outcome: str | None = None


class ReopenBody(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)


class ReviewRequest(BaseModel):
    verdict: Literal["CONFIRMED", "DISPUTED", "NEEDS_RECORDS"] | None   # null clears the review
    note: str | None = Field(default=None, max_length=2000)


class FindingRequest(BaseModel):
    category: str = Field(min_length=1, max_length=40)
    summary: str = Field(min_length=5, max_length=4000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    claim_ids: list[str] = Field(default_factory=list, max_length=200)


# ----------------------------------------------------------------- helpers
def _my_case(db: Session, case_id: str, inv: T.Investigator) -> T.Case:
    c = routes._get_case(db, case_id)
    if c.assigned_to != inv.name:
        raise HTTPException(403, "This case is not assigned to you. Ask an administrator to assign it.")
    return c


def _assigned_at(db: Session, case_ids: list[str], name: str) -> dict[str, str]:
    """When each case was (last) assigned to this investigator, from the audit log."""
    out: dict[str, str] = {}
    rows = db.scalars(select(T.AuditLog).where(T.AuditLog.action == "CASE_ASSIGNED",
                                               T.AuditLog.case_id.in_(case_ids))
                      .order_by(T.AuditLog.timestamp)).all()
    for r in rows:
        if (r.details or {}).get("assignee") == name:
            out[r.case_id] = r.timestamp.isoformat()
    return out


def _checklist(db: Session, case_ids: list[str]) -> tuple[dict[str, list[str]], dict[str, dict[str, T.EvidenceReview]]]:
    """Checklist evidence ids per case (forecasts excluded: they cannot be verified) and the latest reviews."""
    items: dict[str, list[str]] = {}
    for e in db.scalars(select(T.Evidence).where(T.Evidence.case_id.in_(case_ids), T.Evidence.method != "PREDICTION")):
        items.setdefault(e.case_id, []).append(e.evidence_id)
    reviews: dict[str, dict[str, T.EvidenceReview]] = {}
    for r in db.scalars(select(T.EvidenceReview).where(T.EvidenceReview.case_id.in_(case_ids))
                        .order_by(T.EvidenceReview.reviewed_at)):
        reviews.setdefault(r.case_id, {})[r.evidence_id] = r
    return items, reviews


def _review_dict(r: T.EvidenceReview) -> dict:
    return {"evidence_id": r.evidence_id, "verdict": r.verdict, "note": r.note, "reviewed_by": r.reviewed_by,
            "reviewed_at": r.reviewed_at.isoformat()}


def _finding_dict(f: T.CaseFinding) -> dict:
    return {"finding_id": f.finding_id, "category": f.category, "summary": f.summary,
            "evidence_ids": f.evidence_ids or [], "claim_ids": f.claim_ids or [], "created_by": f.created_by,
            "created_at": f.created_at.isoformat()}


def _next_steps(c: T.Case, evidence: list[T.Evidence], reviews: dict[str, T.EvidenceReview],
                findings: int, has_brief: bool, reopen_status: str | None = None) -> list[dict]:
    """Workflow suggestions derived from the case state. Guidance only: the investigator decides."""
    steps: list[dict] = []
    checklist = [e for e in evidence if e.method != "PREDICTION"]
    open_items = sorted([e for e in checklist if e.evidence_id not in reviews], key=lambda e: -e.strength)
    verdicts = [r.verdict for r in reviews.values()]
    if c.status == "CLOSED":
        text = f"Case closed ({c.closure_outcome or 'no outcome'}). It is read-only; you can still add notes."
        if reopen_status == "PENDING":
            text += " Your reopen request is waiting for an administrator."
        else:
            text += " If it was closed by mistake, request a reopen."
        return [{"key": "closed", "text": text}]
    if c.status in ("NEW", "ASSIGNED"):
        steps.append({"key": "start", "text": "Mark the case under review so the SIU team can see you've started.",
                      "action": "MARK_UNDER_REVIEW"})
    if open_items:
        steps.append({"key": "review", "text": f"Review {len(open_items)} evidence item(s) in the checklist, "
                                               f"starting with “{open_items[0].title}”.",
                      "tab": "evidence", "evidence_id": open_items[0].evidence_id})
    needs = [e.title for e in checklist if reviews.get(e.evidence_id) and reviews[e.evidence_id].verdict == "NEEDS_RECORDS"]
    if needs:
        steps.append({"key": "records", "text": f"Request supporting records for {len(needs)} item(s): "
                                                + "; ".join(needs[:2]) + ("…" if len(needs) > 2 else "."),
                      "tab": "evidence"})
    if not has_brief:
        steps.append({"key": "brief", "text": "Generate the investigation brief for a structured, cited summary.",
                      "tab": "brief"})
    if verdicts and not findings:
        steps.append({"key": "findings", "text": "Document what you found before recording a decision.",
                      "tab": "findings"})
    if checklist and not open_items:
        confirmed, disputed = verdicts.count("CONFIRMED"), verdicts.count("DISPUTED")
        if disputed > confirmed:
            steps.append({"key": "close", "text": "Most reviewed evidence is disputed. Consider closing with "
                                                  "“No issue identified” or “Insufficient evidence”.",
                          "action": "CLOSE"})
        elif confirmed and c.status != "ESCALATED":
            text = ("Evidence is reviewed and largely confirmed. Consider escalating to SIU."
                    if c.evidence_strength != "LOW" else
                    "Evidence is reviewed. This case has LOW system evidence strength: escalation needs a written "
                    "justification.")
            steps.append({"key": "escalate", "text": text, "action": "ESCALATE"})
    return steps[:4]


def _related_cases(db: Session, c: T.Case, inv: T.Investigator) -> list[dict]:
    """Other cases sharing providers, network or facilities with this case."""
    mine = set(c.provider_ids)
    facilities = set(db.scalars(select(T.Provider.facility_id).where(T.Provider.provider_id.in_(mine)))) - {None}
    fac_providers = set(db.scalars(select(T.Provider.provider_id).where(T.Provider.facility_id.in_(facilities)))) \
        if facilities else set()
    out = []
    for o in db.scalars(select(T.Case).where(T.Case.case_id != c.case_id)):
        shared = mine & set(o.provider_ids)
        if shared:
            reason = "Shares provider " + ", ".join(sorted(shared))
        elif c.network_id and o.network_id == c.network_id:
            reason = f"Same network {c.network_id}"
        elif fac_providers & set(o.provider_ids):
            reason = "Provider works at a facility linked to this case"
        else:
            continue
        out.append({"case_id": o.case_id, "entity_name": o.entity_name, "risk_score": o.risk_score,
                    "severity": o.severity, "status": o.status, "reason": reason,
                    "assignment": "you" if o.assigned_to == inv.name else ("other" if o.assigned_to else "unassigned")})
    return sorted(out, key=lambda r: -r["risk_score"])[:12]


# ------------------------------------------------------------- auth & me
def _session(inv: T.Investigator) -> dict:
    token, exp = issue_token(inv)
    return {"token": token, "expires_at": exp,
            "investigator": {"investigator_id": inv.investigator_id, "name": inv.name, "title": inv.title}}


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    ensure_roster(db)
    u = req.username.strip().lower()
    inv = (db.get(T.Investigator, u)
           or db.scalars(select(T.Investigator).where(T.Investigator.email == u)).first()
           or db.scalars(select(T.Investigator).where(T.Investigator.name.ilike(u))).first())
    if inv is None or not inv.active or not verify_password(req.password, inv.password_hash):
        raise HTTPException(401, "Incorrect username or password.")
    routes._audit(db, None, inv.name, "INVESTIGATOR_SIGNED_IN")
    db.commit()
    return _session(inv)


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]*[A-Za-z.]$")


@router.post("/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    """Self-registration. The new investigator appears in the admin assignment dropdown immediately; they only see
    cases once an administrator assigns them one."""
    ensure_roster(db)
    name = " ".join(req.name.split())
    email = req.email.strip().lower()
    if not NAME_RE.match(name):
        raise HTTPException(422, "Enter your full name using letters, spaces, hyphens or apostrophes.")
    if not EMAIL_RE.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    if not (re.search(r"[A-Za-z]", req.password) and re.search(r"\d", req.password)):
        raise HTTPException(422, "Use a password of at least 8 characters with letters and numbers.")
    if db.scalars(select(T.Investigator).where(T.Investigator.email == email)).first():
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    if db.scalars(select(T.Investigator).where(func.lower(T.Investigator.name) == name.lower())).first():
        raise HTTPException(409, "An investigator with this name already exists. Add a middle initial to tell you apart.")
    # Cases are assigned by name: a new account must not inherit cases assigned to someone without an account.
    if db.scalars(select(T.Case.case_id).where(func.lower(T.Case.assigned_to) == name.lower())).first():
        raise HTTPException(409, "This name is already used on existing case assignments. Ask an administrator.")
    base = re.sub(r"[^a-z0-9._-]", "", email.split("@")[0])[:30] or "investigator"
    inv_id, n = base, 1
    while db.get(T.Investigator, inv_id) is not None:
        n += 1
        inv_id = f"{base}{n}"
    inv = T.Investigator(investigator_id=inv_id, name=name, title="SIU Investigator", email=email,
                         password_hash=hash_password(req.password), active=True)
    db.add(inv)
    routes._audit(db, None, name, "INVESTIGATOR_REGISTERED", None, investigator_id=inv_id)
    db.commit()
    return _session(inv)


@router.get("/me")
def me(inv: T.Investigator = Depends(current_investigator)):
    return {"investigator_id": inv.investigator_id, "name": inv.name, "title": inv.title}


@router.get("/meta")
def meta():
    return {"closure_outcomes": routes.CLOSURE_OUTCOMES, "finding_categories": FINDING_CATEGORIES,
            "verdicts": list(VERDICTS)}


# ------------------------------------------------------------------ cases
@router.get("/cases")
def my_cases(inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    """All cases currently assigned to the signed-in investigator (closed ones included, flagged)."""
    cases = db.scalars(select(T.Case).where(T.Case.assigned_to == inv.name)
                       .order_by(T.Case.priority_score.desc())).all()
    ids = [c.case_id for c in cases]
    if not ids:
        return {"items": []}
    assigned = _assigned_at(db, ids, inv.name)
    items, reviews = _checklist(db, ids)
    last_view: dict[str, datetime] = {}
    for r in db.scalars(select(T.AuditLog).where(T.AuditLog.case_id.in_(ids), T.AuditLog.user_id == inv.name)):
        if r.action == "CASE_VIEWED" and (r.case_id not in last_view or r.timestamp > last_view[r.case_id]):
            last_view[r.case_id] = r.timestamp
    findings: dict[str, int] = {}
    for f in db.scalars(select(T.CaseFinding.case_id).where(T.CaseFinding.case_id.in_(ids))):
        findings[f] = findings.get(f, 0) + 1
    reopen = _latest_reopen(db, ids)
    out = []
    for c in cases:
        at = assigned.get(c.case_id)
        seen = last_view.get(c.case_id)
        out.append({**routes.case_dict(c), "assigned_at": at,
                    "is_new": seen is None or (at is not None and datetime.fromisoformat(at) > seen),
                    "progress": {"reviewed": sum(1 for e in items.get(c.case_id, []) if e in reviews.get(c.case_id, {})),
                                 "total": len(items.get(c.case_id, []))},
                    "findings": findings.get(c.case_id, 0),
                    "reopen_status": reopen[c.case_id].status if c.case_id in reopen else None})
    return {"items": out}


def _latest_reopen(db: Session, case_ids: list[str]) -> dict[str, T.ReopenRequest]:
    out: dict[str, T.ReopenRequest] = {}
    for r in db.scalars(select(T.ReopenRequest).where(T.ReopenRequest.case_id.in_(case_ids))
                        .order_by(T.ReopenRequest.requested_at, T.ReopenRequest.request_id)):
        out[r.case_id] = r
    return out


@router.get("/cases/{case_id}")
def case_workspace(case_id: str, inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    c = _my_case(db, case_id, inv)
    detail = routes.get_case(case_id, db, log_view=True, user_id=inv.name)
    evidence = db.scalars(select(T.Evidence).where(T.Evidence.case_id == case_id)).all()
    _, reviews = _checklist(db, [case_id])
    rv = reviews.get(case_id, {})
    findings = db.scalars(select(T.CaseFinding).where(T.CaseFinding.case_id == case_id)
                          .order_by(T.CaseFinding.created_at.desc())).all()
    has_brief = db.scalars(select(T.InvestigationBrief.brief_id).where(T.InvestigationBrief.case_id == case_id)).first()
    reopen = db.scalars(select(T.ReopenRequest).where(T.ReopenRequest.case_id == case_id)
                        .order_by(T.ReopenRequest.requested_at.desc(), T.ReopenRequest.request_id.desc())).all()
    return {**detail, "assigned_at": _assigned_at(db, [case_id], inv.name).get(case_id),
            "reviews": {k: _review_dict(r) for k, r in rv.items()},
            "findings": [_finding_dict(f) for f in findings],
            "next_steps": _next_steps(c, evidence, rv, len(findings), has_brief is not None,
                                      reopen[0].status if reopen else None),
            "related_cases": _related_cases(db, c, inv),
            "reopen_requests": [request_dict(r) for r in reopen]}


@router.get("/cases/{case_id}/evidence")
def evidence(case_id: str, inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    _my_case(db, case_id, inv)
    return routes.case_evidence(case_id, db, log_view=True, user_id=inv.name)


@router.get("/evidence/{evidence_id}/records")
def evidence_records(evidence_id: str, inv: T.Investigator = Depends(current_investigator),
                     db: Session = Depends(get_db), limit: int = Query(25, ge=1, le=200)):
    e = db.get(T.Evidence, evidence_id)
    if e is None:
        raise HTTPException(404, "Evidence item not found")
    _my_case(db, e.case_id, inv)
    return routes.evidence_records(evidence_id, db, limit)


@router.get("/cases/{case_id}/timeline")
def timeline(case_id: str, inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    _my_case(db, case_id, inv)
    return routes.case_timeline(case_id, db)


@router.get("/cases/{case_id}/network")
def network(case_id: str, inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    _my_case(db, case_id, inv)
    return routes.case_network(case_id, db)


@router.get("/cases/{case_id}/brief")
def brief(case_id: str, inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    _my_case(db, case_id, inv)
    return routes.get_brief(case_id, db)


@router.post("/cases/{case_id}/brief")
def generate_brief(case_id: str, inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    _my_case(db, case_id, inv)
    return routes.create_brief(case_id, BriefRequest(user_id=inv.name), db)


@router.get("/cases/{case_id}/claims")
def suspicious_claims(case_id: str, inv: T.Investigator = Depends(current_investigator),
                      db: Session = Depends(get_db), limit: int = Query(150, ge=1, le=500)):
    """Rule-flagged claims for the case's providers, one row per claim, with member context."""
    c = _my_case(db, case_id, inv)
    flags = db.scalars(select(T.ClaimFlag).where(T.ClaimFlag.provider_id.in_(c.provider_ids))).all()
    by_claim: dict[str, dict] = {}
    by_rule: dict[str, dict] = {}
    for f in flags:
        row = by_claim.setdefault(f.claim_id, {"rules": [], "details": [], "amount_at_risk": 0.0})
        row["rules"].append(f.rule)
        row["details"].append(f.detail)
        row["amount_at_risk"] = max(row["amount_at_risk"], f.amount_at_risk or 0)   # count each claim once
        r = by_rule.setdefault(f.rule, {"rule": f.rule, "claims": 0, "amount_at_risk": 0.0})
        r["claims"] += 1
        r["amount_at_risk"] += f.amount_at_risk or 0
    top = sorted(by_claim.items(), key=lambda kv: -kv[1]["amount_at_risk"])[:limit]
    claims = {x.claim_id: x for x in db.scalars(select(T.Claim).where(T.Claim.claim_id.in_([k for k, _ in top])))}
    members = {m.member_id: m for m in db.scalars(select(T.Member).where(
        T.Member.member_id.in_({x.member_id for x in claims.values()})))}
    rows = []
    for cid, f in top:
        cl = claims.get(cid)
        if cl is None:
            continue
        m = members.get(cl.member_id)
        rows.append({"claim_id": cid, "provider_id": cl.provider_id, "member_id": cl.member_id,
                     "service_date": str(cl.service_date), "procedure_code": cl.procedure_code,
                     "claim_amount": cl.claim_amount, "quantity": cl.quantity, "status": cl.status,
                     "facility_id": cl.facility_id, "referral_provider_id": cl.referral_provider_id,
                     "rules": sorted(set(f["rules"])), "details": f["details"][:3],
                     "amount_at_risk": round(f["amount_at_risk"], 2),
                     "member": None if m is None else {"age": m.age, "gender": m.gender, "location": m.location,
                                                       "enrollment_date": str(m.enrollment_date) if m.enrollment_date else None}})
    member_counts: dict[str, int] = {}
    for r in rows:
        member_counts[r["member_id"]] = member_counts.get(r["member_id"], 0) + 1
    return {"total_flagged_claims": len(by_claim), "shown": len(rows),
            "amount_at_risk": round(sum(v["amount_at_risk"] for v in by_claim.values()), 2),
            "by_rule": sorted(({**v, "amount_at_risk": round(v["amount_at_risk"], 2)} for v in by_rule.values()),
                              key=lambda v: -v["amount_at_risk"]),
            "top_members": sorted(({"member_id": k, "flagged_claims": n, **(
                {"location": members[k].location, "age": members[k].age} if k in members else {})}
                for k, n in member_counts.items()), key=lambda m: -m["flagged_claims"])[:10],
            "items": rows}


@router.get("/cases/{case_id}/providers/{provider_id}")
def provider_profile(case_id: str, provider_id: str, inv: T.Investigator = Depends(current_investigator),
                     db: Session = Depends(get_db)):
    """Provider history (billing by month, flags, prior investigations, facility) for a provider in this case."""
    c = _my_case(db, case_id, inv)
    if provider_id not in c.provider_ids:
        raise HTTPException(404, "That provider is not part of this case.")
    return routes.provider(provider_id, db)


@router.get("/cases/{case_id}/activity")
def activity(case_id: str, inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    _my_case(db, case_id, inv)
    return routes.case_audit(case_id, db)


# ---------------------------------------------------------------- actions
def _not_closed(c: T.Case) -> None:
    if c.status == "CLOSED":
        raise HTTPException(409, "This case is closed and read-only. Request a reopen to continue the investigation.")


@router.post("/cases/{case_id}/reopen-request")
def request_reopen(case_id: str, req: ReopenBody, inv: T.Investigator = Depends(current_investigator),
                   db: Session = Depends(get_db)):
    """Ask an administrator to reopen a closed case (e.g. it was submitted by mistake)."""
    c = _my_case(db, case_id, inv)
    if c.status != "CLOSED":
        raise HTTPException(409, "Only a closed case can be reopened.")
    if db.scalars(select(T.ReopenRequest).where(T.ReopenRequest.case_id == case_id,
                                                T.ReopenRequest.status == "PENDING")).first():
        raise HTTPException(409, "A reopen request for this case is already pending.")
    r = T.ReopenRequest(case_id=case_id, requested_by=inv.name, reason=req.reason.strip(), status="PENDING",
                        requested_at=datetime.utcnow())
    db.add(r)
    db.flush()
    routes._audit(db, case_id, inv.name, "REOPEN_REQUESTED", r.reason, request_id=r.request_id)
    db.commit()
    return {"request": request_dict(r)}


@router.post("/cases/{case_id}/actions")
def take_action(case_id: str, req: ActionRequest, inv: T.Investigator = Depends(current_investigator),
                db: Session = Depends(get_db)):
    c = _my_case(db, case_id, inv)
    if c.status == "CLOSED" and req.action != "ADD_NOTE":
        raise HTTPException(409, "This case is closed. You can add notes, or request a reopen from an administrator.")
    try:
        decision = DecisionRequest(action=req.action, user_id=inv.name, notes=req.notes,
                                   closure_outcome=req.closure_outcome)
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(str(e["msg"]).removeprefix("Value error, ") for e in exc.errors()))
    # Delegates to the shared decision logic (status changes, LOW-evidence escalation guardrail, audit trail)
    return routes.decision(case_id, decision, db)


@router.put("/cases/{case_id}/evidence/{evidence_id}/review")
def review_evidence(case_id: str, evidence_id: str, req: ReviewRequest,
                    inv: T.Investigator = Depends(current_investigator), db: Session = Depends(get_db)):
    _not_closed(_my_case(db, case_id, inv))
    e = db.get(T.Evidence, evidence_id)
    if e is None or e.case_id != case_id:
        raise HTTPException(404, "Evidence item not found in this case")
    for old in db.scalars(select(T.EvidenceReview).where(T.EvidenceReview.case_id == case_id,
                                                         T.EvidenceReview.evidence_id == evidence_id)):
        db.delete(old)
    row = None
    if req.verdict:
        row = T.EvidenceReview(case_id=case_id, evidence_id=evidence_id, verdict=req.verdict,
                               note=(req.note or "").strip() or None, reviewed_by=inv.name,
                               reviewed_at=datetime.utcnow())
        db.add(row)
    routes._audit(db, case_id, inv.name, "EVIDENCE_REVIEWED", req.note, evidence_id=evidence_id,
                  verdict=req.verdict or "CLEARED", title=e.title)
    db.commit()
    return {"review": _review_dict(row) if row else None}


@router.post("/cases/{case_id}/findings")
def add_finding(case_id: str, req: FindingRequest, inv: T.Investigator = Depends(current_investigator),
                db: Session = Depends(get_db)):
    _not_closed(_my_case(db, case_id, inv))
    if req.category not in FINDING_CATEGORIES:
        raise HTTPException(422, f"category must be one of {FINDING_CATEGORIES}")
    valid = set(db.scalars(select(T.Evidence.evidence_id).where(T.Evidence.case_id == case_id)))
    f = T.CaseFinding(case_id=case_id, category=req.category, summary=req.summary.strip(),
                      evidence_ids=[e for e in req.evidence_ids if e in valid], claim_ids=req.claim_ids,
                      created_by=inv.name, created_at=datetime.utcnow())
    db.add(f)
    db.flush()
    routes._audit(db, case_id, inv.name, "FINDING_ADDED", req.summary.strip()[:500], category=req.category,
                  finding_id=f.finding_id, evidence_ids=f.evidence_ids)
    db.commit()
    return {"finding": _finding_dict(f)}
