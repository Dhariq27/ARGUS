"""REST API."""
from __future__ import annotations

import io
import shutil
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import db_healthy, get_db, get_engine
from app.models import tables as T
from app.schemas.api import CLOSURE_OUTCOMES, AnalyzeRequest, AuditViewRequest, BriefRequest, DecisionRequest
from app.services import brief as brief_svc
from app.services.analysis import AnalysisState, latest_run, run_analysis
from app.services.network_view import build_view
from app.services.validation import SCHEMAS, validate_all

router = APIRouter(prefix="/api")
STAGED_DIR = settings.upload_dir / "staged"


# ---------------------------------------------------------------- helpers
def case_dict(c: T.Case) -> dict:
    return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v)
            for k, v in ((col, getattr(c, col)) for col in T.Case.__table__.columns.keys())}


def _get_case(db: Session, case_id: str) -> T.Case:
    c = db.get(T.Case, case_id)
    if c is None:
        raise HTTPException(404, f"Case '{case_id}' not found. It may have been removed by a newer analysis run.")
    return c


def _audit(db: Session, case_id: str | None, user: str, action: str, notes: str | None = None, **details):
    db.add(T.AuditLog(case_id=case_id, user_id=user, action=action, notes=notes, details=details,
                      timestamp=datetime.utcnow()))


def _require_run(db: Session) -> T.AnalysisRun:
    run = latest_run(db)
    if run is None:
        raise HTTPException(409, "No analysis has been run yet. Load the demo dataset or upload data, then run "
                                 "analysis.")
    return run


# ------------------------------------------------------------------ health
@router.get("/health")
def health():
    from ml.prediction.future_risk import HAVE_XGB
    try:   # database type only (e.g. "postgresql"); the connection URL is never exposed
        backend = get_engine().dialect.name
    except Exception:
        backend = None
    ok = db_healthy()   # one connectivity check per request (each can take seconds when the database is unreachable)
    return {"status": "ok" if ok else "degraded", "database": ok, "database_backend": backend,
            "llm_configured": bool(settings.llm_api_key), "xgboost_available": HAVE_XGB,
            "analysis_running": AnalysisState.running, "last_error": AnalysisState.last_error,
            "data_notice": "Synthetic data only - no real PHI."}


# ---------------------------------------------------------------- data in
@router.post("/upload")
async def upload(files: list[UploadFile] = File(...)):
    """Stage CSV files for analysis. File names identify the table (e.g. claims.csv, providers.csv)."""
    raw: dict[str, pd.DataFrame] = {}
    unknown, parse_errors = [], {}
    for f in files:
        name = Path(f.filename or "").stem.lower().strip()
        if name not in SCHEMAS:
            unknown.append(f.filename)
            continue
        content = await f.read()
        if len(content) > 50 * 1024 * 1024:
            parse_errors[name] = "File exceeds 50 MB limit"
            continue
        try:
            raw[name] = pd.read_csv(io.BytesIO(content), dtype=str)
        except Exception as exc:
            parse_errors[name] = f"Invalid CSV: {exc}"
    if not raw and not parse_errors:
        raise HTTPException(400, "No recognised files. Name files after their table, e.g. claims.csv, "
                                 f"providers.csv. Recognised: {', '.join(SCHEMAS)}.")
    report, clean = validate_all(raw)
    for name, err in parse_errors.items():
        report["tables"][name]["errors"].append(err)
        report["tables"][name]["status"] = "ERROR"
    report["unrecognised_files"] = unknown
    # stage raw files (merged with previously staged ones, so tables can be uploaded in batches)
    STAGED_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in raw.items():
        df.to_csv(STAGED_DIR / f"{name}.csv", index=False)
    staged = {p.stem: int(len(pd.read_csv(p, dtype=str))) for p in STAGED_DIR.glob("*.csv")}
    full, _ = validate_all({k: pd.read_csv(STAGED_DIR / f"{k}.csv", dtype=str) for k in staged})
    return {"upload_report": report, "staged_tables": staged, "staged_can_analyze": full["can_analyze"],
            "staged_quality": full["data_quality_status"]}


@router.delete("/upload")
def clear_upload():
    shutil.rmtree(STAGED_DIR, ignore_errors=True)
    return {"cleared": True}


@router.get("/upload/status")
def upload_status():
    staged = {p.stem: int(len(pd.read_csv(p, dtype=str))) for p in STAGED_DIR.glob("*.csv")} \
        if STAGED_DIR.exists() else {}
    if not staged:
        return {"staged_tables": {}, "staged_can_analyze": False}
    full, _ = validate_all({k: pd.read_csv(STAGED_DIR / f"{k}.csv", dtype=str) for k in staged})
    return {"staged_tables": staged, "staged_can_analyze": full["can_analyze"], "report": full}


@router.post("/analyze")
def analyze(req: AnalyzeRequest):
    if AnalysisState.running:
        raise HTTPException(409, "An analysis is already running.")
    try:
        return run_analysis(req.source, STAGED_DIR if req.source == "uploaded" else None, req.user_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"Analysis failed: {str(exc).splitlines()[0][:300]}")


@router.get("/analysis/status")
def analysis_status(db: Session = Depends(get_db)):
    run = db.scalars(select(T.AnalysisRun).order_by(T.AnalysisRun.run_id.desc()).limit(1)).first()
    return {"running": AnalysisState.running, "latest": None if run is None else {
        "run_id": run.run_id, "status": run.status, "dataset": run.dataset, "error": run.error,
        "started_at": run.started_at.isoformat(), "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "as_of_date": str(run.as_of_date) if run.as_of_date else None}}


# --------------------------------------------------------------- dashboard
@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    run = latest_run(db)
    if run is None:
        return {"status": "empty", "message": "No analysis yet. Load the demo dataset to begin.",
                "running": AnalysisState.running}
    s = run.summary
    top_cases = db.scalars(select(T.Case).order_by(T.Case.priority_score.desc()).limit(8)).all()
    nets = db.scalars(select(T.Network).order_by(T.Network.risk_score.desc()).limit(5)).all()
    return {"status": "ready", "run": {"run_id": run.run_id, "dataset": run.dataset, "as_of_date": str(run.as_of_date),
                                       "finished_at": run.finished_at.isoformat() if run.finished_at else None},
            "kpis": {"claims_analyzed": s["counts"]["claims"], "suspicious_claims": s["funnel"]["suspicious_claims"],
                     "high_risk_cases": s["funnel"]["high_risk_cases"], "total_cases": s["funnel"]["cases"],
                     "potential_exposure": s["potential_exposure"], "total_billed": s["total_billed"],
                     "providers": s["counts"]["providers"], "suspicious_networks": s["suspicious_networks"]},
            "funnel": s["funnel"], "trend": s["trend"], "category_distribution": s["category_distribution"],
            "case_mean_future_risk": s["case_mean_future_risk"], "future_risk_distribution": s["future_risk_distribution"],
            "severity_counts": s["severity_counts"], "evidence_counts": s["evidence_counts"],
            "top_cases": [case_dict(c) for c in top_cases],
            "top_networks": [{"network_id": n.network_id, "risk_score": n.risk_score, "provider_ids": n.provider_ids,
                              "facility_ids": n.facility_ids, "member_count": n.member_count,
                              "total_billed": n.total_billed, "summary": n.summary} for n in nets],
            "data_completeness": s["data_completeness"]}


# ------------------------------------------------------------------- cases
SORTS = {"priority": T.Case.priority_score, "risk": T.Case.risk_score, "exposure": T.Case.potential_exposure,
         "future_risk": T.Case.future_risk_90, "member_impact": T.Case.member_impact}


@router.get("/cases")
def list_cases(db: Session = Depends(get_db), min_risk: float = Query(0, ge=0, le=100),
               max_risk: float = Query(100, ge=0, le=100), severity: str | None = None,
               provider: str | None = None, specialty: str | None = None, facility: str | None = None,
               location: str | None = None, status: str | None = None, evidence_strength: str | None = None,
               entity_type: str | None = None, date_from: date | None = None, date_to: date | None = None,
               recommended_only: bool = False, search: str | None = None,
               sort: str = Query("priority", pattern="^(priority|risk|exposure|future_risk|member_impact)$"),
               order: str = Query("desc", pattern="^(asc|desc)$"),
               limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
    q = select(T.Case).where(T.Case.risk_score >= min_risk, T.Case.risk_score <= max_risk)
    if severity:
        q = q.where(T.Case.severity.in_(severity.upper().split(",")))
    if status:
        q = q.where(T.Case.status.in_(status.upper().split(",")))
    if evidence_strength:
        q = q.where(T.Case.evidence_strength.in_(evidence_strength.upper().split(",")))
    if entity_type:
        q = q.where(T.Case.entity_type == entity_type.upper())
    if specialty:
        q = q.where(T.Case.specialty == specialty)
    if location:
        q = q.where(T.Case.location == location)
    if date_from:
        q = q.where(T.Case.first_signal_date >= date_from)
    if date_to:
        q = q.where(T.Case.first_signal_date <= date_to)
    if recommended_only:
        q = q.where(T.Case.recommended_this_week.is_(True))
    col = SORTS[sort]
    q = q.order_by(col.desc() if order == "desc" else col.asc())
    rows = db.scalars(q).all()
    # JSON-list filters are applied in Python for portability across Postgres/SQLite
    if provider:
        rows = [c for c in rows if provider.upper() in [p.upper() for p in c.provider_ids]]
    if facility:
        fac_providers = set(db.scalars(select(T.Provider.provider_id).where(T.Provider.facility_id == facility)))
        rows = [c for c in rows if c.facility_id == facility or fac_providers & set(c.provider_ids)]
    if search:
        s = search.lower()
        rows = [c for c in rows if s in c.case_id.lower() or s in (c.entity_name or "").lower()
                or any(s in p.lower() for p in c.provider_ids)]
    total = len(rows)
    return {"total": total, "items": [case_dict(c) for c in rows[offset:offset + limit]]}


@router.get("/cases/filters")
def case_filters(db: Session = Depends(get_db)):
    cases = db.scalars(select(T.Case)).all()
    provs = sorted({p for c in cases for p in c.provider_ids})
    facs = sorted(set(db.scalars(select(T.Provider.facility_id).where(T.Provider.provider_id.in_(provs)))) - {None})
    return {"specialties": sorted({c.specialty for c in cases if c.specialty}),
            "locations": sorted({c.location for c in cases if c.location}), "facilities": facs, "providers": provs,
            "statuses": sorted({c.status for c in cases}), "severities": ["CRITICAL", "HIGH", "MEDIUM", "LOW"],
            "evidence_strengths": ["HIGH", "MEDIUM", "LOW"], "closure_outcomes": CLOSURE_OUTCOMES}


@router.get("/cases/{case_id}")
def get_case(case_id: str, db: Session = Depends(get_db), log_view: bool = False,
             user_id: str = "investigator.demo"):
    c = _get_case(db, case_id)
    if log_view:
        _audit(db, case_id, user_id, "CASE_VIEWED")
        db.commit()
    scores = {s.provider_id: s for s in db.scalars(select(T.ProviderScore).where(
        T.ProviderScore.provider_id.in_(c.provider_ids)))}
    providers = {p.provider_id: p for p in db.scalars(select(T.Provider).where(
        T.Provider.provider_id.in_(c.provider_ids)))}
    members = []
    for pid in c.provider_ids:
        s, p = scores.get(pid), providers.get(pid)
        members.append({"provider_id": pid, "name": p.name if p else pid, "specialty": p.specialty if p else None,
                        "facility_id": p.facility_id if p else None, "location": p.location if p else None,
                        "final_risk": s.final_risk if s else None, "rule_risk": s.rule_risk if s else None,
                        "ml_risk": s.ml_risk if s else None, "graph_risk": s.graph_risk if s else None,
                        "historical_risk": s.historical_risk if s else None,
                        "evidence_strength": s.evidence_strength if s else None,
                        "triggered_rules": s.triggered_rules if s else [],
                        "ml_explanation": s.ml_explanation if s else [],
                        "exposure": s.exposure if s else 0})
    return {**case_dict(c), "providers": members, "risk_components": {
        "rules": {"score": c.rule_risk, "weight": 0.40, "explanation":
                  "Deterministic rules (duplicates, upcoding, unbundling, unsupported services, timing, utilisation, "
                  "referral and ownership patterns), combined with diminishing returns."},
        "ml": {"score": c.ml_risk, "weight": 0.25, "explanation":
               "Isolation Forest anomaly score of the provider's billing profile vs specialty peers (0 = typical)."},
        "graph": {"score": c.graph_risk, "weight": 0.20, "explanation":
                  "Network risk from material ties: concentrated referrals, ownership links carrying referrals, "
                  "shared member panels, and suspicious neighbours."},
        "historical": {"score": c.historical_risk, "weight": 0.15, "explanation":
                       "Prior investigation outcomes, weighted by outcome and decayed with age (2-year half-life)."},
        "final": {"score": c.risk_score, "explanation":
                  "Weighted blend 40/25/20/15, floored at 80% of the rule score so strong deterministic findings "
                  "are not diluted when no network or history exists. Not a probability of fraud."}}}


@router.get("/cases/{case_id}/evidence")
def case_evidence(case_id: str, db: Session = Depends(get_db), log_view: bool = False,
                  user_id: str = "investigator.demo"):
    _get_case(db, case_id)
    ev = db.scalars(select(T.Evidence).where(T.Evidence.case_id == case_id)
                    .order_by(T.Evidence.evidence_id)).all()
    if log_view:
        _audit(db, case_id, user_id, "EVIDENCE_VIEWED")
        db.commit()
    return {"items": [{c: getattr(e, c) for c in T.Evidence.__table__.columns.keys()} for e in ev]}


@router.get("/evidence/{evidence_id}/records")
def evidence_records(evidence_id: str, db: Session = Depends(get_db), limit: int = Query(25, ge=1, le=200)):
    """The source rows behind an evidence item - so investigators can check the data themselves."""
    e = db.get(T.Evidence, evidence_id)
    if e is None:
        raise HTTPException(404, "Evidence item not found")
    ids = (e.source_ids or [])[:limit]
    model = {"claims": T.Claim, "referrals": T.Referral, "investigations": T.Investigation,
             "relationships": T.RelationshipRecord}.get(e.source_table)
    if model is None or not ids:
        return {"source_table": e.source_table, "total_ids": len(e.source_ids or []), "rows": [],
                "note": "Derived evidence (computed features); see metrics."}
    pk = list(model.__table__.primary_key.columns)[0]
    rows = db.scalars(select(model).where(pk.in_(ids))).all()
    if not rows and e.source_table == "relationships":
        rows = db.scalars(select(T.Referral).where(T.Referral.referral_id.in_(ids))).all()
        model = T.Referral
    cols = list(model.__table__.columns.keys())
    flags = {}
    if model is T.Claim:
        for f in db.scalars(select(T.ClaimFlag).where(T.ClaimFlag.claim_id.in_(ids))):
            flags.setdefault(f.claim_id, []).append(f.rule)
    return {"source_table": model.__tablename__, "total_ids": len(e.source_ids or []), "columns": cols + (
        ["flags"] if flags else []), "rows": [{**{c: (str(getattr(r, c)) if isinstance(getattr(r, c), (date, datetime))
                                                    else getattr(r, c)) for c in cols},
                                               **({"flags": flags.get(getattr(r, cols[0]), [])} if flags else {})}
                                              for r in rows]}


@router.get("/cases/{case_id}/timeline")
def case_timeline(case_id: str, db: Session = Depends(get_db)):
    _get_case(db, case_id)
    tl = db.scalars(select(T.CaseTimeline).where(T.CaseTimeline.case_id == case_id)
                    .order_by(T.CaseTimeline.event_date, T.CaseTimeline.timeline_id)).all()
    return {"items": [{c: (str(getattr(t, c)) if c == "event_date" else getattr(t, c))
                       for c in T.CaseTimeline.__table__.columns.keys()} for t in tl]}


@router.get("/cases/{case_id}/network")
def case_network(case_id: str, db: Session = Depends(get_db)):
    c = _get_case(db, case_id)
    view = build_view(db, c.provider_ids, focus=c.entity_id)
    if c.network_id:
        n = db.get(T.Network, c.network_id)
        view["network"] = None if n is None else {"network_id": n.network_id, "risk_score": n.risk_score,
                                                  "summary": n.summary, "signals": n.signals}
    return view


@router.get("/cases/{case_id}/brief")
def get_brief(case_id: str, db: Session = Depends(get_db)):
    _get_case(db, case_id)
    b = db.scalars(select(T.InvestigationBrief).where(T.InvestigationBrief.case_id == case_id)
                   .order_by(T.InvestigationBrief.brief_id.desc()).limit(1)).first()
    if b is None:
        return {"brief": None}
    return {"brief": {**b.content, "created_at": b.created_at.isoformat(), "created_by": b.created_by,
                      "markdown": brief_svc.render_markdown(case_id, b.content)}}


@router.post("/cases/{case_id}/brief")
def create_brief(case_id: str, req: BriefRequest, db: Session = Depends(get_db)):
    c = _get_case(db, case_id)
    ev = db.scalars(select(T.Evidence).where(T.Evidence.case_id == case_id).order_by(T.Evidence.evidence_id)).all()
    tl = db.scalars(select(T.CaseTimeline).where(T.CaseTimeline.case_id == case_id)
                    .order_by(T.CaseTimeline.event_date)).all()
    net = db.get(T.Network, c.network_id) if c.network_id else None
    pkg = brief_svc.evidence_package(c, ev, tl, net)
    content = brief_svc.generate_brief(pkg)
    content["evidence_package_summary"] = {"evidence_items": len(ev), "timeline_events": len(tl),
                                           "network": c.network_id}
    row = T.InvestigationBrief(case_id=case_id, generator=content["generator"], content=content,
                               created_by=req.user_id)
    db.add(row)
    _audit(db, case_id, req.user_id, "BRIEF_GENERATED", None, generator=content["generator"])
    db.commit()
    return {"brief": {**content, "created_at": row.created_at.isoformat(), "created_by": req.user_id,
                      "markdown": brief_svc.render_markdown(case_id, content)}}


STATUS_FOR = {"MARK_UNDER_REVIEW": "UNDER_REVIEW", "ESCALATE": "ESCALATED", "MONITOR": "MONITORING", "CLOSE": "CLOSED"}
AUDIT_ACTION = {"ASSIGN": "CASE_ASSIGNED", "ADD_NOTE": "NOTE_ADDED", "MARK_UNDER_REVIEW": "STATUS_CHANGED",
                "ESCALATE": "CASE_ESCALATED", "MONITOR": "STATUS_CHANGED", "CLOSE": "CASE_CLOSED"}


@router.post("/cases/{case_id}/decision")
def decision(case_id: str, req: DecisionRequest, db: Session = Depends(get_db)):
    c = _get_case(db, case_id)
    # Closed cases are final: no (re)assignment or status change until an administrator approves a reopen
    # request (see app/api/reopen.py). Notes are still allowed.
    if c.status == "CLOSED" and req.action != "ADD_NOTE":
        raise HTTPException(409, "This case is closed. Reassignment is unavailable until a reopen request is approved."
                            if req.action == "ASSIGN" else
                            "This case is closed. It can only be reopened by approving an investigator's reopen request.")
    # Human-in-the-loop guardrail: escalating a weak-evidence case requires a written justification
    if req.action == "ESCALATE" and c.evidence_strength == "LOW" and not (req.notes and len(req.notes.strip()) >= 15):
        raise HTTPException(422, "This case has LOW evidence strength. Escalation requires a written justification "
                                 "(at least 15 characters) describing the additional evidence reviewed.")
    before = c.status
    if req.action == "ASSIGN":
        c.assigned_to = req.assignee
        if c.status == "NEW":
            c.status = "ASSIGNED"
    elif req.action in STATUS_FOR:
        c.status = STATUS_FOR[req.action]
        if req.action == "CLOSE":
            c.closure_outcome = req.closure_outcome
    c.updated_at = datetime.utcnow()
    details = {"from_status": before, "to_status": c.status}
    if req.assignee:
        details["assignee"] = req.assignee
        if before == "REOPENED":
            details["after_reopen"] = True
    if req.closure_outcome:
        details["closure_outcome"] = req.closure_outcome
    _audit(db, case_id, req.user_id, AUDIT_ACTION[req.action], req.notes, **details)
    if req.action in ("ESCALATE", "CLOSE", "MONITOR"):
        _audit(db, case_id, req.user_id, "INVESTIGATOR_DECISION",
               f"Decision: {req.action}" + (f" - {req.closure_outcome}" if req.closure_outcome else ""),
               system_recommendation=c.recommendation, risk_score=c.risk_score,
               evidence_strength=c.evidence_strength)
    db.commit()
    return {"case": case_dict(c), "audit": _audit_list(db, case_id)}


def _audit_list(db: Session, case_id: str) -> list[dict]:
    rows = db.scalars(select(T.AuditLog).where(T.AuditLog.case_id == case_id)
                      .order_by(T.AuditLog.timestamp.desc(), T.AuditLog.log_id.desc())).all()
    return [{"log_id": r.log_id, "case_id": r.case_id, "user_id": r.user_id, "action": r.action,
             "timestamp": r.timestamp.isoformat(), "notes": r.notes, "details": r.details} for r in rows]


@router.get("/cases/{case_id}/audit")
def case_audit(case_id: str, db: Session = Depends(get_db)):
    _get_case(db, case_id)
    return {"items": _audit_list(db, case_id)}


@router.post("/cases/{case_id}/audit")
def record_view(case_id: str, req: AuditViewRequest, db: Session = Depends(get_db)):
    _get_case(db, case_id)
    _audit(db, case_id, req.user_id, req.action)
    db.commit()
    return {"ok": True}


# --------------------------------------------------------------- providers
@router.get("/providers/{provider_id}")
def provider(provider_id: str, db: Session = Depends(get_db)):
    p = db.get(T.Provider, provider_id)
    if p is None:
        raise HTTPException(404, f"Provider '{provider_id}' not found")
    s = db.get(T.ProviderScore, provider_id)
    claims = db.scalars(select(T.Claim).where(T.Claim.provider_id == provider_id)).all()
    df = pd.DataFrame([{"service_date": c.service_date, "claim_amount": c.claim_amount, "procedure_code":
                        c.procedure_code} for c in claims])
    monthly = []
    if len(df):
        df["month"] = pd.to_datetime(df.service_date).dt.to_period("M").astype(str)
        monthly = df.groupby("month").agg(claims=("claim_amount", "size"), billed=("claim_amount", "sum")) \
            .round(2).reset_index().to_dict("records")
    flags = db.execute(select(T.ClaimFlag.rule, func.count(T.ClaimFlag.flag_id), func.sum(T.ClaimFlag.amount_at_risk))
                       .where(T.ClaimFlag.provider_id == provider_id).group_by(T.ClaimFlag.rule)).all()
    cases = db.scalars(select(T.Case)).all()
    fac = db.get(T.Facility, p.facility_id) if p.facility_id else None
    inv = db.scalars(select(T.Investigation).where(T.Investigation.provider_id == provider_id)).all()
    return {"provider": {c: getattr(p, c) for c in T.Provider.__table__.columns.keys()},
            "facility": None if fac is None else {c: getattr(fac, c) for c in T.Facility.__table__.columns.keys()},
            "scores": None if s is None else {c: getattr(s, c) for c in T.ProviderScore.__table__.columns.keys()},
            "claims": {"count": len(claims), "billed": round(float(df.claim_amount.sum()), 2) if len(df) else 0,
                       "top_procedures": df.procedure_code.value_counts().head(8).to_dict() if len(df) else {},
                       "monthly": monthly},
            "flags": [{"rule": r, "claims": int(n), "amount_at_risk": round(float(a or 0), 2)} for r, n, a in flags],
            "investigations": [{c: (str(getattr(i, c)) if c == "opened_date" else getattr(i, c))
                                for c in T.Investigation.__table__.columns.keys()} for i in inv],
            "cases": [c.case_id for c in cases if provider_id in c.provider_ids]}


# ---------------------------------------------------------------- networks
@router.get("/networks")
def networks(db: Session = Depends(get_db), min_risk: float = 0):
    rows = db.scalars(select(T.Network).where(T.Network.risk_score >= min_risk)
                      .order_by(T.Network.risk_score.desc())).all()
    case_ids = {c.network_id: c.case_id for c in db.scalars(select(T.Case).where(T.Case.entity_type == "NETWORK"))}
    return {"items": [{c: getattr(n, c) for c in T.Network.__table__.columns.keys()} | {
        "case_id": case_ids.get(n.network_id)} for n in rows]}


@router.get("/networks/{network_id}")
def network(network_id: str, db: Session = Depends(get_db)):
    n = db.get(T.Network, network_id)
    if n is None:
        raise HTTPException(404, f"Network '{network_id}' not found")
    view = build_view(db, n.provider_ids, focus=network_id)
    return {"network": {c: getattr(n, c) for c in T.Network.__table__.columns.keys()}, **view}


@router.get("/graph/provider/{provider_id}")
def provider_graph(provider_id: str, db: Session = Depends(get_db)):
    if db.get(T.Provider, provider_id) is None:
        raise HTTPException(404, f"Provider '{provider_id}' not found")
    return build_view(db, [provider_id], focus=provider_id)


# --------------------------------------------------------------- analytics
@router.get("/analytics")
def analytics(db: Session = Depends(get_db)):
    run = _require_run(db)
    s = run.summary
    ps = pd.DataFrame([{"provider_id": x.provider_id, "specialty": x.specialty, "final_risk": x.final_risk,
                        "rule_risk": x.rule_risk, "ml_risk": x.ml_risk, "graph_risk": x.graph_risk,
                        "historical_risk": x.historical_risk, "exposure": x.exposure,
                        "future_risk_30": x.future_risk_30, "future_risk_60": x.future_risk_60,
                        "future_risk_90": x.future_risk_90, "evidence_strength": x.evidence_strength,
                        "network_id": x.network_id} for x in db.scalars(select(T.ProviderScore))])
    names = {p.provider_id: p.name for p in db.scalars(select(T.Provider))}
    by_spec = ps.groupby("specialty").agg(providers=("provider_id", "size"), mean_risk=("final_risk", "mean"),
                                          high_risk=("final_risk", lambda x: int((x >= 70).sum())),
                                          exposure=("exposure", "sum")).round(1).reset_index()
    top = ps.sort_values("final_risk", ascending=False).head(15)
    nets = db.scalars(select(T.Network).order_by(T.Network.risk_score.desc()).limit(15)).all()
    scatter = ps[["provider_id", "rule_risk", "ml_risk", "final_risk"]].round(1).to_dict("records")
    return {"as_of_date": str(run.as_of_date), "funnel": s["funnel"],
            "category_distribution": s["category_distribution"], "risk_distribution": s["risk_distribution"],
            "provider_risk_by_specialty": by_spec.to_dict("records"),
            "future_risk_distribution": s["future_risk_distribution"],
            "case_mean_future_risk": s["case_mean_future_risk"],
            "top_providers": [{**r, "name": names.get(r["provider_id"])} for r in top.round(1).to_dict("records")],
            "top_facilities": s["top_facilities"],
            "networks": [{"network_id": n.network_id, "risk_score": n.risk_score, "providers": len(n.provider_ids),
                          "members": n.member_count, "billed": n.total_billed, "density": n.density} for n in nets],
            "method_contribution": s["method_contribution"], "potential_exposure": s["potential_exposure"],
            "trend": s["trend"], "rule_vs_ml": scatter,
            "exposure_by_category": sorted(s["category_distribution"], key=lambda x: -x["amount"])}


@router.get("/model-performance")
def model_performance(db: Session = Depends(get_db)):
    run = _require_run(db)
    s = run.summary
    return {"evaluation": s.get("evaluation"), "future_model": s.get("future_model"),
            "future_feature_importance": s.get("future_feature_importance"), "timings_s": s.get("timings_s"),
            "label": "Evaluation on synthetic benchmark data"}


@router.get("/audit")
def recent_audit(db: Session = Depends(get_db), limit: int = Query(50, ge=1, le=500)):
    rows = db.scalars(select(T.AuditLog).order_by(T.AuditLog.timestamp.desc(), T.AuditLog.log_id.desc())
                      .limit(limit)).all()
    return {"items": [{"log_id": r.log_id, "case_id": r.case_id, "user_id": r.user_id, "action": r.action,
                       "timestamp": r.timestamp.isoformat(), "notes": r.notes, "details": r.details} for r in rows]}
