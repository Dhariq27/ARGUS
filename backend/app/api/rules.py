"""Detection rules: read-only catalogue of the built-in rules and CRUD for admin-defined custom rules.

Custom rules are stored in `custom_rules` and passed to the rule engine on every analysis run
(app.services.analysis.load_custom_rules -> RuleConfig.custom_rules). They add weighted points to the same
rule-risk curve as the built-in rules. Built-in rules are never modified here.
"""
from __future__ import annotations

import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes import _audit
from app.database.session import get_db, get_engine
from app.models import tables as T
from app.services.analysis import AnalysisState, latest_run
from app.services.data_loader import read_tables
from ml.features.context import build_context
from ml.rules.engine import (BUILT_IN_RULES, CUSTOM_RULE_FIELDS, CUSTOM_RULE_OPS, RULE_LABELS, RuleConfig,
                             custom_rule_mask, describe_conditions, validate_custom_conditions)

router = APIRouter(prefix="/api/rules")

BUILT_IN_DESCRIPTIONS = {
    "duplicate_billing": "Same member, provider, procedure and date, amount within 2%; denied originals ignored.",
    "excessive_utilization": "Claim volume or units per member at least 2.5x the specialty median.",
    "upcoding": "Share of level 4-5 office visits well above specialty peers (gap of 22+ points, z of 3+).",
    "unbundling": "Two or more components of a panel billed without the panel code, same member and date.",
    "phantom_services": "Ordered services with no matching referral or order, or dated before member enrollment.",
    "impossible_timing": "More than 10 billed provider-hours per day, or the same member seen in person 250+ km apart.",
    "referral_concentration": "60%+ of 20 or more outbound referrals go to one provider (and inbound dependence).",
    "shared_ownership": "Material referral flow between entities linked by common ownership.",
    "previous_investigation": "Prior investigation outcomes, weighted by outcome with a 2-year half-life.",
}
USER = "investigator.demo"   # the admin app's acting user (no admin authentication in this prototype)


class Condition(BaseModel):
    field: str
    op: str
    value: str = Field(max_length=200)


class CustomRuleRequest(BaseModel):
    name: str = Field(min_length=3, max_length=60)
    description: str = Field(min_length=5, max_length=500)
    conditions: list[Condition] = Field(min_length=1, max_length=5)
    min_claims: int = Field(default=3, ge=1, le=10000)
    min_share: float = Field(default=0.0, ge=0.0, le=1.0)
    weight: float = Field(ge=1, le=50)
    active: bool = True


class PreviewRequest(BaseModel):
    conditions: list[Condition] = Field(min_length=1, max_length=5)
    min_claims: int = Field(default=3, ge=1, le=10000)
    min_share: float = Field(default=0.0, ge=0.0, le=1.0)


class ActiveRequest(BaseModel):
    active: bool


def _conditions(cs: list[Condition]) -> list[dict]:
    out = [{"field": c.field, "op": c.op, "value": c.value.strip()} for c in cs]
    errors = validate_custom_conditions(out)
    if errors:
        raise HTTPException(422, " ".join(errors))
    return out


def _signature(conditions: list[dict], min_claims: int, min_share: float) -> tuple:
    return (tuple(sorted((c["field"], c["op"], c["value"].upper()) for c in conditions)), min_claims, round(min_share, 4))


def _rule_dict(r: T.CustomRuleRecord) -> dict:
    return {"rule_id": r.rule_id, "rule_key": r.rule_key, "name": r.name, "description": r.description,
            "conditions": r.conditions, "condition_text": describe_conditions(r.conditions),
            "min_claims": r.min_claims, "min_share": r.min_share, "weight": r.weight, "active": r.active,
            "created_by": r.created_by, "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat()}


def _validate(db: Session, req: CustomRuleRequest, exclude_id: int | None = None) -> list[dict]:
    name = " ".join(req.name.split())
    conditions = _conditions(req.conditions)
    if name.lower() in {RULE_LABELS[k].lower() for k in BUILT_IN_RULES}:
        raise HTTPException(409, f"“{name}” is a built-in rule name. Choose a different name.")
    others = [r for r in db.scalars(select(T.CustomRuleRecord)) if r.rule_id != exclude_id]
    if any(r.name.lower() == name.lower() for r in others):
        raise HTTPException(409, f"A custom rule named “{name}” already exists.")
    sig = _signature(conditions, req.min_claims, req.min_share)
    dup = next((r for r in others if _signature(r.conditions, r.min_claims, r.min_share) == sig), None)
    if dup:
        raise HTTPException(409, f"Custom rule “{dup.name}” already has exactly these conditions and thresholds.")
    return conditions


def _rule_key(db: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "custom_rule"
    if base in BUILT_IN_RULES:
        base = f"custom_{base}"
    key, n = base, 1
    taken = set(db.scalars(select(T.CustomRuleRecord.rule_key)))
    while key in taken or key in BUILT_IN_RULES:
        n += 1
        key = f"{base}_{n}"
    return key


def _usage(db: Session) -> tuple[dict[str, int], dict[str, int]]:
    """Providers triggering and claims flagged per rule in the latest analysis."""
    providers: dict[str, int] = {}
    for rules in db.scalars(select(T.ProviderScore.triggered_rules)):
        for r in rules or []:
            providers[r] = providers.get(r, 0) + 1
    claims = dict(db.execute(select(T.ClaimFlag.rule, func.count(func.distinct(T.ClaimFlag.claim_id)))
                             .group_by(T.ClaimFlag.rule)).all())
    return providers, claims


@router.get("")
def list_rules(db: Session = Depends(get_db)):
    run = latest_run(db)
    providers, claims = _usage(db)
    weights = RuleConfig().weights
    built_in = [{"rule_key": k, "name": RULE_LABELS[k], "description": BUILT_IN_DESCRIPTIONS.get(k, ""),
                 "weight": weights.get(k), "component": "Historical" if k == "previous_investigation" else "Rules",
                 "providers_triggered": providers.get(k, 0), "claims_flagged": claims.get(k, 0)}
                for k in RULE_LABELS if k in BUILT_IN_RULES]
    finished = run.finished_at if run else None
    records = db.scalars(select(T.CustomRuleRecord).order_by(T.CustomRuleRecord.created_at)).all()
    custom = [{**_rule_dict(r), "providers_triggered": providers.get(r.rule_key, 0),
               "claims_flagged": claims.get(r.rule_key, 0),
               "pending": finished is None or r.updated_at > finished}   # changed since the last analysis run
              for r in records]
    # Results from a since-deleted custom rule are still in the latest analysis until it is re-run
    live = {r.rule_key for r in records}
    stale = any(k not in BUILT_IN_RULES and k not in live for k in claims)
    return {"built_in": built_in, "custom": custom, "stale_results": stale,
            "last_run": None if run is None else {"run_id": run.run_id, "dataset": run.dataset,
                                                  "finished_at": finished.isoformat() if finished else None},
            "fields": [{"field": k, **v} for k, v in CUSTOM_RULE_FIELDS.items()], "operators": CUSTOM_RULE_OPS}


@router.post("/custom")
def create_rule(req: CustomRuleRequest, db: Session = Depends(get_db)):
    conditions = _validate(db, req)
    name = " ".join(req.name.split())
    now = datetime.utcnow()
    r = T.CustomRuleRecord(rule_key=_rule_key(db, name), name=name, description=req.description.strip(),
                           conditions=conditions, min_claims=req.min_claims, min_share=req.min_share,
                           weight=req.weight, active=req.active, created_by=USER, created_at=now, updated_at=now)
    db.add(r)
    db.flush()
    _audit(db, None, USER, "CUSTOM_RULE_CREATED", name, rule_id=r.rule_id, rule_key=r.rule_key)
    db.commit()
    return {"rule": _rule_dict(r)}


@router.put("/custom/{rule_id}")
def update_rule(rule_id: int, req: CustomRuleRequest, db: Session = Depends(get_db)):
    r = db.get(T.CustomRuleRecord, rule_id)
    if r is None:
        raise HTTPException(404, "Custom rule not found")
    conditions = _validate(db, req, exclude_id=rule_id)
    r.name, r.description, r.conditions = " ".join(req.name.split()), req.description.strip(), conditions
    r.min_claims, r.min_share, r.weight, r.active = req.min_claims, req.min_share, req.weight, req.active
    r.updated_at = datetime.utcnow()
    _audit(db, None, USER, "CUSTOM_RULE_UPDATED", r.name, rule_id=r.rule_id, rule_key=r.rule_key)
    db.commit()
    return {"rule": _rule_dict(r)}


@router.patch("/custom/{rule_id}")
def set_active(rule_id: int, req: ActiveRequest, db: Session = Depends(get_db)):
    r = db.get(T.CustomRuleRecord, rule_id)
    if r is None:
        raise HTTPException(404, "Custom rule not found")
    r.active, r.updated_at = req.active, datetime.utcnow()
    _audit(db, None, USER, "CUSTOM_RULE_ENABLED" if req.active else "CUSTOM_RULE_DISABLED", r.name, rule_id=r.rule_id)
    db.commit()
    return {"rule": _rule_dict(r)}


@router.delete("/custom/{rule_id}")
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    r = db.get(T.CustomRuleRecord, rule_id)
    if r is None:
        raise HTTPException(404, "Custom rule not found")
    _audit(db, None, USER, "CUSTOM_RULE_DELETED", r.name, rule_id=r.rule_id, rule_key=r.rule_key)
    db.delete(r)
    db.commit()
    return {"deleted": True}


@router.post("/custom/preview")
def preview(req: PreviewRequest):
    """How many claims and providers the conditions would match on the currently loaded data (nothing is saved)."""
    conditions = _conditions(req.conditions)
    ctx = AnalysisState.context
    if ctx is None:   # e.g. after a restart: build the claim context from the database (no graph needed)
        tables = read_tables(get_engine())
        if tables["claims"].empty:
            raise HTTPException(409, "No data loaded yet. Load the demo dataset or upload data first.")
        ctx = AnalysisState.context = build_context(tables)
    c = ctx.active_claims
    matched = c[custom_rule_mask(c, conditions)]
    totals = c.groupby("provider_id").size()
    per = matched.groupby("provider_id").agg(n=("claim_id", "size"), amount=("claim_amount", "sum"))
    per["share"] = per.n / totals.reindex(per.index).clip(lower=1)
    trig = per[(per.n >= req.min_claims) & (per.share >= req.min_share)].sort_values("n", ascending=False)
    return {"condition_text": describe_conditions(conditions), "matching_claims": int(len(matched)),
            "matching_providers": int(len(per)), "triggered_providers": int(len(trig)),
            "flagged_claims": int(trig.n.sum()), "flagged_amount": round(float(trig.amount.sum()), 2),
            "total_claims": int(len(c)),
            "top": [{"provider_id": pid, "claims": int(r.n), "share": round(float(r.share), 4),
                     "amount": round(float(r.amount), 2)} for pid, r in trig.head(8).iterrows()]}
