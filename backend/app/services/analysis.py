"""Runs the ML pipeline against the database and persists the results."""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import select

from app.core.config import settings
from app.database.session import get_engine, session_scope
from app.models import tables as T
from app.services.data_loader import clear_analysis, load_into_db, read_csv_dir, read_ground_truth, read_tables
from ml.evaluation.metrics import evaluate
from ml.features.context import build_context
from ml.graph.network import build_entity_graph
from ml.pipeline import AnalysisResult, PipelineConfig, _jsonable, run_pipeline
from ml.rules.engine import CustomRule, RuleConfig
from ml.scoring.risk import RiskConfig

log = logging.getLogger("claimshield.analysis")
_lock = threading.Lock()


class AnalysisState:
    """Process-local cache of the latest context / entity graph, used for network views.
    Rebuilt lazily from the database after a restart."""
    result: AnalysisResult | None = None
    context = None
    graph = None
    running: bool = False
    last_error: str | None = None

    @classmethod
    def ensure_graph(cls):
        if cls.graph is None:
            tables = read_tables(get_engine())
            if tables["claims"].empty:
                return None, None
            cls.context = build_context(tables)
            cls.graph = build_entity_graph(cls.context)
        return cls.context, cls.graph


def ensure_demo_dataset() -> Path:
    d = settings.demo_data_dir
    if not (d / "claims.csv").exists():
        from ml.generation.generator import GeneratorConfig, generate, write_dataset
        log.info("Demo dataset missing - generating synthetic data into %s", d)
        cfg = GeneratorConfig(n_normal_referrals=7500)
        write_dataset(generate(cfg), d, cfg)
    return d


def _persist(result: AnalysisResult, prev_state: dict[str, dict]) -> None:
    eng = get_engine()
    clear_analysis(eng)
    ps = result.provider_scores.reset_index()
    ps["network_id"] = ps["network_id"].astype(object).where(ps["network_id"].notna(), None)
    with session_scope() as db:
        db.bulk_insert_mappings(T.ProviderScore, [_jsonable({
            "provider_id": r.provider_id, "specialty": r.specialty, "rule_risk": r.rule_risk, "ml_risk": r.ml_risk,
            "graph_risk": r.graph_risk, "historical_risk": r.historical_risk, "final_risk": r.final_risk,
            "future_risk_30": r.future_risk_30, "future_risk_60": r.future_risk_60, "future_risk_90": r.future_risk_90,
            "evidence_strength": r.evidence_strength, "triggered_rules": r.triggered_rules,
            "features": {**r.features, "graph": r.graph_features, "evidence_reason": r.evidence_reason},
            "ml_explanation": r.ml_explanation, "network_id": r.network_id, "exposure": r.exposure,
            "member_impact": r.member_impact}) for r in ps.itertuples()])
        f = result.claim_flags
        db.bulk_insert_mappings(T.ClaimFlag, [{
            "claim_id": r.claim_id, "provider_id": r.provider_id, "rule": r.rule, "detail": r.detail,
            "amount_at_risk": float(r.amount_at_risk),
            "service_date": pd.Timestamp(r.service_date).date() if pd.notna(r.service_date) else None}
            for r in f.itertuples()])
        db.bulk_insert_mappings(T.Network, [_jsonable({k: n[k] for k in [
            "network_id", "risk_score", "provider_ids", "facility_ids", "ownership_groups", "member_count",
            "claim_count", "total_billed", "density", "signals", "summary"]}) for n in result.networks])
        now = datetime.utcnow()
        for c in result.cases:
            prev = prev_state.get(c["case_id"], {})
            c = {**c, "network_id": c.get("network_id") or None,
                 "categories": _jsonable(c["categories"]), "provider_ids": _jsonable(c["provider_ids"])}
            row = T.Case(**{k: v for k, v in c.items() if k in T.Case.__table__.columns.keys()},
                         created_at=prev.get("created_at", now), updated_at=now)
            # Investigator decisions survive re-analysis (human decisions are never overwritten by the model)
            for k in ("status", "assigned_to", "closure_outcome"):
                if prev.get(k):
                    setattr(row, k, prev[k])
            db.add(row)
        db.flush()
        db.bulk_insert_mappings(T.Evidence, [_jsonable({k: e[k] for k in [
            "evidence_id", "case_id", "evidence_type", "method", "title", "description", "source_table",
            "source_ids", "source_fields", "metrics", "severity", "strength", "provider_id"]})
            for e in result.evidence])
        db.bulk_insert_mappings(T.CaseTimeline, [{k: e[k] for k in [
            "timeline_id", "case_id", "event_date", "event_type", "description", "source_id", "source_table"]}
            for e in result.timeline])
        new_ids = [c["case_id"] for c in result.cases if c["case_id"] not in prev_state]
        db.bulk_insert_mappings(T.AuditLog, [{
            "case_id": cid, "user_id": "system", "action": "CASE_OPENED", "timestamp": now,
            "notes": "Case generated by automated analysis; awaiting human review.", "details": {}}
            for cid in new_ids])


DECISION_ACTIONS = ("CASE_ASSIGNED", "STATUS_CHANGED", "CASE_ESCALATED", "CASE_CLOSED", "CASE_REOPENED")


def decisions_from_audit(db) -> dict[str, dict]:
    """Latest human decision per case (assignee, status, closure outcome), replayed from the audit log."""
    out: dict[str, dict] = {}
    rows = db.scalars(select(T.AuditLog).where(T.AuditLog.action.in_(DECISION_ACTIONS))
                      .order_by(T.AuditLog.timestamp, T.AuditLog.log_id))
    for r in rows:
        d, cur = r.details or {}, out.setdefault(r.case_id, {})
        if r.action == "CASE_ASSIGNED" and d.get("assignee"):
            cur["assigned_to"] = d["assignee"]
        if d.get("to_status"):
            cur["status"] = d["to_status"] if d["to_status"] != "NEW" else None
            if r.action == "CASE_CLOSED":
                cur["closure_outcome"] = d.get("closure_outcome")
            elif d["to_status"] != "CLOSED":
                cur["closure_outcome"] = None   # reopened / moved on from a closed state
    return {k: {f: v for f, v in d.items() if v} for k, d in out.items() if k}


def load_custom_rules(db) -> list[CustomRule]:
    """Active admin-defined rules for the rule engine."""
    return [CustomRule(key=r.rule_key, name=r.name, description=r.description, conditions=r.conditions,
                       weight=r.weight, min_claims=r.min_claims, min_share=r.min_share)
            for r in db.scalars(select(T.CustomRuleRecord).where(T.CustomRuleRecord.active.is_(True)))]


def run_analysis(source: str = "demo", staged_dir: Path | None = None, user_id: str = "system") -> dict:
    """Load a dataset (demo or staged upload) into the DB and run the full pipeline."""
    if not _lock.acquire(blocking=False):
        raise RuntimeError("An analysis is already running. Please wait for it to finish.")
    AnalysisState.running = True
    eng = get_engine()
    with session_scope() as db:
        run = T.AnalysisRun(dataset=source, status="RUNNING")
        db.add(run)
        db.flush()
        run_id = run.run_id
    try:
        if source == "demo":
            raw = read_csv_dir(ensure_demo_dataset())
        elif source == "uploaded":
            if staged_dir is None or not any(staged_dir.glob("*.csv")):
                raise ValueError("No uploaded files are staged. Upload CSV files first, or load the demo dataset.")
            raw = read_csv_dir(staged_dir)
        else:
            raise ValueError(f"Unknown data source '{source}'")
        # Capture investigator decisions before the reload clears the previous analysis. The audit log is the
        # durable record: it fills in decisions missing from the cases table (e.g. after a run that failed
        # part-way, once the previous cases had already been cleared).
        with session_scope() as db:
            prev = decisions_from_audit(db)
            for c in db.scalars(select(T.Case)):
                row = {"status": c.status if c.status != "NEW" else None, "assigned_to": c.assigned_to,
                       "closure_outcome": c.closure_outcome, "created_at": c.created_at}
                prev[c.case_id] = {**prev.get(c.case_id, {}), **{k: v for k, v in row.items() if v}}
            custom_rules = load_custom_rules(db)
        report = load_into_db(eng, raw)
        if not report.get("can_analyze"):
            raise ValueError("Data validation failed: " + "; ".join(report.get("errors", [])))
        tables = read_tables(eng)
        result = run_pipeline(tables, PipelineConfig(
            rules=RuleConfig(custom_rules=custom_rules),
            risk=RiskConfig(weekly_capacity=settings.siu_weekly_case_capacity)))
        gtp, gtc = read_ground_truth(eng)
        evaluation = evaluate(result.provider_scores, result.cases, result.claim_flags, gtp, gtc,
                              len(result.context.claims), result.summary["funnel"])
        _persist(result, prev)
        AnalysisState.result = result
        AnalysisState.context = result.context
        AnalysisState.graph = build_entity_graph(result.context)
        AnalysisState.last_error = None
        summary = {**result.summary, "evaluation": evaluation, "validation": {
            "data_quality_status": report["data_quality_status"],
            "cross_table_warnings": report["cross_table_warnings"]}}
        with session_scope() as db:
            run = db.get(T.AnalysisRun, run_id)
            run.status, run.finished_at = "COMPLETED", datetime.utcnow()
            run.as_of_date = result.context.as_of.date()
            run.summary = summary
            db.add(T.AuditLog(case_id=None, user_id=user_id, action="ANALYSIS_RUN",
                              notes=f"Analysis completed on {source} dataset: {len(result.cases)} cases",
                              details={"run_id": run_id, "funnel": result.summary["funnel"]}))
        return {"run_id": run_id, "status": "COMPLETED", "funnel": result.summary["funnel"],
                "cases": len(result.cases), "data_quality_status": report["data_quality_status"],
                "timings_s": result.summary["timings_s"]}
    except Exception as exc:
        log.exception("analysis failed")
        AnalysisState.last_error = str(exc)
        with session_scope() as db:
            run = db.get(T.AnalysisRun, run_id)
            run.status, run.error, run.finished_at = "FAILED", str(exc), datetime.utcnow()
        raise
    finally:
        AnalysisState.running = False
        _lock.release()


def latest_run(db) -> T.AnalysisRun | None:
    return db.scalars(select(T.AnalysisRun).where(T.AnalysisRun.status == "COMPLETED")
                      .order_by(T.AnalysisRun.run_id.desc()).limit(1)).first()
