"""End-to-end analysis pipeline.

    source tables
      -> context (typed, enriched)          ml.features.context
      -> rule engine (9 rules)              ml.rules.engine
      -> graph analytics (NetworkX)         ml.graph.network
      -> provider features + Isolation Forest   ml.features / ml.anomaly
      -> risk fusion + evidence strength    ml.scoring.risk
      -> 30/60/90 future risk (LSTM+XGB)    ml.prediction.future_risk
      -> cases, evidence, timelines, SIU priority

The pipeline is pure (DataFrames in, plain Python structures out) so it can be
tested without a database. The backend persists the result.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ml.anomaly.isolation import FEATURE_LABELS, run_isolation_forest
from ml.features.context import AnalysisContext, build_context
from ml.features.provider_features import build_provider_features
from ml.graph.network import GraphConfig, analyze_graph
from ml.prediction.future_risk import FutureRiskResults, train_and_predict
from ml.rules.engine import RULE_LABELS, RuleConfig, RuleHit, run_rules
from ml.scoring.risk import (REC_MONITOR, REC_PRIORITIZE, REC_RECORDS, RiskConfig, evidence_strength, fuse,
                             priority_scores, recommend, severity_for)

PATTERN_LEVEL_RULES = {"excessive_utilization"}   # flag every claim of a provider; not "suspicious claims"
RULE_SEVERITY = {"phantom_services": "HIGH", "impossible_timing": "HIGH", "duplicate_billing": "HIGH",
                 "upcoding": "MEDIUM", "unbundling": "MEDIUM", "excessive_utilization": "MEDIUM",
                 "referral_concentration": "MEDIUM", "shared_ownership": "MEDIUM",
                 "previous_investigation": "LOW"}


@dataclass
class PipelineConfig:
    rules: RuleConfig = field(default_factory=RuleConfig)
    graph: GraphConfig = field(default_factory=GraphConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    seed: int = 42
    lstm_epochs: int = 30
    as_of: str | None = None


@dataclass
class AnalysisResult:
    provider_scores: pd.DataFrame
    claim_flags: pd.DataFrame
    networks: list[dict]
    cases: list[dict]
    evidence: list[dict]
    timeline: list[dict]
    summary: dict
    future: FutureRiskResults
    context: AnalysisContext


# ------------------------------------------------------------------ helpers
def _fmt_date(d) -> str | None:
    return None if d is None or pd.isna(d) else str(pd.Timestamp(d).date())


def _noisy_or(scores) -> float:
    p = 1.0
    for s in scores:
        p *= 1 - min(max(float(s), 0.0), 100.0) / 100
    return round(100 * (1 - p), 1)


def _exposure_by_provider(flags: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Exposure counts each claim once (the largest amount at risk across rules)."""
    if flags.empty:
        e = pd.Series(dtype=float)
        return e, e, flags
    per_claim = flags.sort_values("amount_at_risk", ascending=False).drop_duplicates("claim_id")
    exposure = per_claim.groupby("provider_id").amount_at_risk.sum()
    return exposure, per_claim.groupby("provider_id").claim_id.size(), per_claim


def _evidence_from_hit(h: RuleHit) -> dict:
    return {"evidence_type": h.rule, "method": "HISTORY" if h.rule == "previous_investigation" else "RULE",
            "title": RULE_LABELS.get(h.rule, h.rule) + ("" if h.triggered else " (weak signal)"),
            "description": h.explanation, "source_table": h.source_table, "source_ids": h.source_ids,
            "source_fields": h.source_fields, "metrics": _jsonable(h.metrics),
            "severity": RULE_SEVERITY.get(h.rule, "MEDIUM") if h.triggered else "LOW",
            "strength": float(h.score if h.triggered else h.score * 0.5), "provider_id": h.provider_id}


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return None if np.isnan(o) or np.isinf(o) else float(o)
    if isinstance(o, (pd.Timestamp,)):
        return str(o.date())
    return o


# --------------------------------------------------------------- timelines
def build_timeline(ctx: AnalysisContext, pids: list[str], hits: list[RuleHit], flags: pd.DataFrame,
                   monthly_ratio: pd.DataFrame) -> list[dict]:
    ev: list[dict] = []
    inv = ctx.investigations[ctx.investigations.provider_id.isin(pids)]
    for r in inv.itertuples():
        if pd.notna(r.opened_date):
            ev.append({"event_date": r.opened_date, "event_type": "PRIOR_INVESTIGATION",
                       "description": f"Prior investigation {r.investigation_id} opened on {r.provider_id} "
                                      f"(outcome: {r.outcome})", "source_id": r.investigation_id,
                       "source_table": "investigations"})
    owns = ctx.relationships[(ctx.relationships.relationship_type == "OWNS") & ctx.relationships.source_id.isin(pids)]
    for r in owns.itertuples():
        if pd.notna(r.start_date):
            ev.append({"event_date": r.start_date, "event_type": "OWNERSHIP",
                       "description": f"{r.source_id} ownership of facility {r.target_id} begins",
                       "source_id": r.relationship_id, "source_table": "relationships"})
    for h in hits:
        if not h.triggered or h.first_date is None or pd.isna(h.first_date) or h.rule == "previous_investigation":
            continue
        if h.rule == "referral_concentration" and h.metrics.get("direction") == "outbound":
            desc = f"Referral flow {h.provider_id} → {h.metrics.get('top_receiver')} begins (later {h.metrics.get('top_share', 0):.0%} of referrals)"
            etype = "REFERRAL"
        elif h.rule == "referral_concentration":
            continue
        elif h.rule == "shared_ownership":
            if h.metrics.get("role") != "referrer":
                continue
            desc = f"Referrals between commonly-owned entities start ({h.provider_id} → {h.metrics.get('counterparty')})"
            etype = "REFERRAL"
        elif h.rule == "excessive_utilization":
            continue   # represented by the monthly-volume event below
        else:
            first_claim = flags[(flags.provider_id == h.provider_id) & (flags.rule == h.rule)].sort_values(
                "service_date").head(1)
            src = first_claim.claim_id.iloc[0] if len(first_claim) else (h.source_ids[0] if h.source_ids else None)
            desc = f"First {RULE_LABELS[h.rule].lower()} signal for {h.provider_id}" + (f" (claim {src})" if src else "")
            ev.append({"event_date": h.first_date, "event_type": "SIGNAL", "description": desc,
                       "source_id": src, "source_table": "claims"})
            continue
        ev.append({"event_date": h.first_date, "event_type": etype, "description": desc,
                   "source_id": h.source_ids[0] if h.source_ids else None, "source_table": h.source_table})
    # High-value procedures (top billed claims) - concrete anchors from the data
    c = ctx.active_claims[ctx.active_claims.provider_id.isin(pids)]
    for r in c.nlargest(2, "claim_amount").itertuples():
        ev.append({"event_date": r.service_date, "event_type": "CLAIM",
                   "description": f"High-value procedure {r.procedure_code} billed by {r.provider_id} "
                                  f"(${r.claim_amount:,.0f}, member {r.member_id})",
                   "source_id": r.claim_id, "source_table": "claims"})
    # Monthly volume crossing 2x specialty peers, and peak month
    mr = monthly_ratio[monthly_ratio.provider_id.isin(pids)]
    for pid, g in mr.groupby("provider_id"):
        cross = g[(g.ratio >= 2) & (g.claims >= 10)].sort_values("month").head(1)
        for r in cross.itertuples():
            ev.append({"event_date": r.month, "event_type": "VOLUME",
                       "description": f"{pid} monthly claim volume exceeds 2x specialty peer median "
                                      f"({int(r.claims)} claims, {r.ratio:.1f}x)", "source_id": pid,
                       "source_table": "claims"})
        peak = g.sort_values("claims").tail(1)
        for r in peak.itertuples():
            if r.ratio >= 2:
                ev.append({"event_date": r.month + pd.offsets.MonthEnd(0), "event_type": "VOLUME",
                           "description": f"{pid} billing peaks: {int(r.claims)} claims in {r.month:%b %Y} "
                                         f"({r.ratio:.1f}x peers)", "source_id": pid, "source_table": "claims"})
    # Risk threshold crossing: cumulative suspicious (claim-level) flags reach 10
    f = flags[flags.provider_id.isin(pids) & ~flags.rule.isin(PATTERN_LEVEL_RULES)].drop_duplicates("claim_id")
    f = f.sort_values("service_date")
    if len(f) >= 10:
        r = f.iloc[9]
        ev.append({"event_date": r.service_date, "event_type": "THRESHOLD",
                   "description": "Cumulative suspicious claims reach 10 - risk threshold crossed",
                   "source_id": r.claim_id, "source_table": "claim_flags"})
    if len(f):
        r = f.iloc[-1]
        ev.append({"event_date": r.service_date, "event_type": "SIGNAL",
                   "description": f"Most recent flagged claim ({RULE_LABELS.get(r.rule, r.rule).lower()})",
                   "source_id": r.claim_id, "source_table": "claim_flags"})
    ev.append({"event_date": ctx.as_of, "event_type": "CASE", "description": "SIU case generated by ClaimShield "
               "Nexus analysis (pending human review)", "source_id": None, "source_table": None})
    ev = [e for e in ev if e["event_date"] is not None and not pd.isna(e["event_date"])]
    ev.sort(key=lambda e: pd.Timestamp(e["event_date"]))
    # keep the story readable: drop exact duplicates, cap length while always keeping the case event
    seen, out = set(), []
    for e in ev:
        k = (str(pd.Timestamp(e["event_date"]).date()), e["description"])
        if k not in seen:
            seen.add(k)
            out.append(e)
    if len(out) > 16:
        out = out[:15] + out[-1:]
    for e in out:
        e["event_date"] = pd.Timestamp(e["event_date"]).date()
    return out


def _monthly_ratio(ctx: AnalysisContext) -> pd.DataFrame:
    c = ctx.active_claims.assign(month=ctx.active_claims.service_date.dt.to_period("M").dt.to_timestamp())
    m = c.groupby(["provider_id", "month", "specialty"]).size().rename("claims").reset_index()
    peer = m.groupby(["specialty", "month"]).claims.median().rename("peer").reset_index()
    m = m.merge(peer, on=["specialty", "month"])
    m["ratio"] = m.claims / m.peer.clip(lower=1)
    return m


# ------------------------------------------------------------------- run
def run_pipeline(tables: dict[str, pd.DataFrame], cfg: PipelineConfig | None = None) -> AnalysisResult:
    cfg = cfg or PipelineConfig()
    timings = {}
    t0 = time.time()
    ctx = build_context(tables, cfg.as_of)
    timings["context"] = time.time() - t0

    t = time.time()
    rules = run_rules(ctx, cfg.rules)
    timings["rules"] = time.time() - t

    t = time.time()
    graph = analyze_graph(ctx, rules, cfg.graph)
    timings["graph"] = time.time() - t

    t = time.time()
    feats = build_provider_features(ctx, rules.claim_flags, graph.provider_features)
    anomaly = run_isolation_forest(feats, seed=cfg.seed)
    timings["ml_anomaly"] = time.time() - t

    t = time.time()
    try:
        # The forecast target is recurrence of *claim-level* suspicious activity. Pattern-level flags
        # (excessive utilisation marks every claim of a provider) would make the label trivially true.
        claim_level_flags = rules.claim_flags[~rules.claim_flags.rule.isin(PATTERN_LEVEL_RULES)]
        future = train_and_predict(ctx, claim_level_flags, graph.provider_features, seed=0,
                                   lstm_epochs=cfg.lstm_epochs)
    except Exception as exc:  # prediction failure must not break the rest of the analysis
        from ml.prediction.future_risk import HORIZONS
        future = FutureRiskResults(
            predictions=pd.DataFrame({f"future_risk_{h}": 0.0 for h in HORIZONS},
                                     index=pd.Index(ctx.providers.provider_id, name="provider_id")),
            metrics={"fallback": True, "reason": f"prediction failed: {exc}"}, learner="unavailable",
            error=str(exc))
    timings["prediction"] = time.time() - t

    t = time.time()
    exposure, flagged_counts, per_claim = _exposure_by_provider(rules.claim_flags)
    impact = rules.claim_flags.drop_duplicates("claim_id").merge(
        ctx.claims[["claim_id", "member_id"]], on="claim_id").groupby("provider_id").member_id.nunique() \
        if len(rules.claim_flags) else pd.Series(dtype=int)
    hits_by_p: dict[str, list[RuleHit]] = {}
    for h in rules.hits:
        hits_by_p.setdefault(h.provider_id, []).append(h)
    completeness = ctx.data_completeness["overall"]

    rows = []
    for pid in ctx.providers.provider_id:
        hp = hits_by_p.get(pid, [])
        trig = [(h.rule, h.score) for h in hp if h.triggered]
        rr, ml = float(rules.rule_risk.get(pid, 0)), float(anomaly.ml_risk.get(pid, 0))
        gr, hi = float(graph.graph_risk.get(pid, 0)), float(rules.historical_risk.get(pid, 0))
        final = fuse(rr, ml, gr, hi, cfg.risk)
        strength, reason, sdet = evidence_strength(trig, ml, gr, hi, completeness, int(feats.loc[pid, "claim_count"]))
        fut = future.predictions.loc[pid] if pid in future.predictions.index else None
        rows.append({
            "provider_id": pid, "specialty": feats.loc[pid, "specialty"], "rule_risk": rr, "ml_risk": ml,
            "graph_risk": gr, "historical_risk": hi, "final_risk": final,
            "future_risk_30": float(fut["future_risk_30"]) if fut is not None else 0.0,
            "future_risk_60": float(fut["future_risk_60"]) if fut is not None else 0.0,
            "future_risk_90": float(fut["future_risk_90"]) if fut is not None else 0.0,
            "evidence_strength": strength, "evidence_reason": reason, "evidence_detail": sdet,
            "triggered_rules": [r for r, _ in trig],
            "features": _jsonable({k: (round(float(v), 4) if isinstance(v, (int, float, np.floating, np.integer))
                                       else v) for k, v in feats.loc[pid].items()}),
            "ml_explanation": anomaly.explanations.get(pid, []),
            "network_id": graph.provider_network.get(pid) or None,
            "exposure": round(float(exposure.get(pid, 0.0)), 2),
            "member_impact": int(impact.get(pid, 0)),
            "flagged_claims": int(flagged_counts.get(pid, 0)),
            "graph_features": _jsonable(graph.provider_features.loc[pid].to_dict()),
        })
    ps = pd.DataFrame(rows).set_index("provider_id")
    timings["scoring"] = time.time() - t

    t = time.time()
    monthly = _monthly_ratio(ctx)
    cases, evidence, timeline = _build_cases(ctx, ps, rules, hits_by_p, graph, monthly, cfg)
    timings["cases"] = time.time() - t
    summary = _summary(ctx, ps, rules, graph, cases, future, timings, per_claim)
    return AnalysisResult(provider_scores=ps, claim_flags=rules.claim_flags, networks=graph.networks, cases=cases,
                          evidence=evidence, timeline=timeline, summary=summary, future=future, context=ctx)


def _provider_case_evidence(pid: str, row: pd.Series, hits: list[RuleHit]) -> list[dict]:
    ev = [_evidence_from_hit(h) for h in hits if h.triggered or h.score >= 0.3]
    if row.ml_risk >= 40 and row.ml_explanation:
        drivers = ", ".join(f"{d['label']} {d['direction']} peers" for d in row.ml_explanation[:3])
        ev.append({"evidence_type": "ml_anomaly", "method": "ML", "title": "Unusual billing profile (ML anomaly)",
                   "description": f"Isolation Forest anomaly risk {row.ml_risk:.0f}/100 relative to "
                                  f"{row.specialty} peers. Main drivers: {drivers}. An unusual profile is a reason "
                                  "to look, not evidence of wrongdoing.",
                   "source_table": "provider_features", "source_ids": [pid],
                   "source_fields": [d["feature"] for d in row.ml_explanation],
                   "metrics": {"ml_risk": row.ml_risk, "drivers": row.ml_explanation},
                   "severity": "MEDIUM" if row.ml_risk >= 60 else "LOW",
                   "strength": round(min(1.0, row.ml_risk / 100), 3), "provider_id": pid})
    gf = row.graph_features
    if row.graph_risk >= 30 or gf.get("suspicious_neighbors", 0):
        ev.append({"evidence_type": "network", "method": "GRAPH", "title": "Network context",
                   "description": f"Graph risk {row.graph_risk:.0f}/100. "
                                  f"{int(gf.get('suspicious_neighbors', 0))} strongly-tied provider(s) with elevated "
                                  f"rule risk; {int(gf.get('tie_degree', 0))} material tie(s)"
                                  + (f"; member of candidate network {row.network_id}" if row.network_id else "")
                                  + ("; ownership tie carrying referrals" if gf.get("ownership_tie") else "") + ".",
                   "source_table": "relationships", "source_ids": [pid] + ([row.network_id] if row.network_id else []),
                   "source_fields": ["referrals", "relationships.OWNS", "claims.member_id"],
                   "metrics": gf, "severity": "MEDIUM" if row.graph_risk >= 50 else "LOW",
                   "strength": round(min(1.0, row.graph_risk / 100), 3), "provider_id": pid})
    f = row.features or {}
    g90, g60, g30 = (float(f.get(k) or 0) for k in ("billing_growth_90d", "billing_growth_60d", "billing_growth_30d"))
    if g90 >= 0.75 and float(f.get("total_claim_amount") or 0) >= 5000:
        ev.append({"evidence_type": "billing_growth", "method": "TREND", "title": "Rapid billing growth",
                   "description": f"Billed dollars in the last 90 days are {1 + g90:.1f}x the prior 90 days "
                                  f"(60-day window {1 + g60:.1f}x, 30-day window {1 + g30:.1f}x). Growth alone can "
                                  "be legitimate (new practice, new service line).",
                   "source_table": "claims", "source_ids": [], "source_fields": ["service_date", "claim_amount"],
                   "metrics": {"growth_30d": round(g30, 3), "growth_60d": round(g60, 3), "growth_90d": round(g90, 3)},
                   "severity": "MEDIUM" if g90 >= 1.5 else "LOW", "strength": round(min(1.0, g90 / 3), 3),
                   "provider_id": pid})
    if row.future_risk_90 >= 50:
        ev.append({"evidence_type": "future_risk", "method": "PREDICTION",
                   "title": "Predicted repeat/escalation risk",
                   "description": f"Predicted repeat/escalation risk: 30-day {row.future_risk_30:.0f}, 60-day "
                                  f"{row.future_risk_60:.0f}, 90-day {row.future_risk_90:.0f}. This is a forecast of "
                                  "continued flagged activity, not a finding.",
                   "source_table": "claims", "source_ids": [pid],
                   "source_fields": ["weekly claims", "weekly billed $", "weekly flagged claims"],
                   "metrics": {"30": row.future_risk_30, "60": row.future_risk_60, "90": row.future_risk_90},
                   "severity": "MEDIUM", "strength": round(row.future_risk_90 / 100, 3), "provider_id": pid})
    return ev


def _build_cases(ctx, ps: pd.DataFrame, rules, hits_by_p, graph, monthly, cfg: PipelineConfig):
    rc = cfg.risk
    pinfo = ctx.providers.set_index("provider_id")
    cases, evidence, timeline = [], [], []
    as_of = ctx.as_of.date()

    def add_case(case: dict, ev: list[dict], tl: list[dict]):
        cid = case["case_id"]
        # entity-level evidence (e.g. the network finding) first, then strongest signals first
        for i, e in enumerate(sorted(ev, key=lambda e: (e["provider_id"] is not None and case["entity_type"] == "NETWORK",
                                                        -e["strength"], e["title"])), 1):
            evidence.append({**e, "evidence_id": f"{cid}-E{i:02d}", "case_id": cid})
        for i, e in enumerate(tl, 1):
            timeline.append({**e, "timeline_id": f"{cid}-T{i:02d}", "case_id": cid})
        cases.append(case)

    # ---- provider cases
    for pid, row in ps.iterrows():
        strong_rule = any(h.triggered and h.score >= 0.5 and h.rule != "previous_investigation"
                          for h in hits_by_p.get(pid, []))
        if row.final_risk < rc.provider_case_min_risk and not (strong_rule and row.final_risk >= 25):
            continue
        hits = hits_by_p.get(pid, [])
        sev = severity_for(row.final_risk, row.triggered_rules)
        rec, why = recommend(row.final_risk, row.evidence_strength)
        p = pinfo.loc[pid] if pid in pinfo.index else None
        cid = f"CASE-{pid}"
        flagged = rules.claim_flags[rules.claim_flags.provider_id == pid]
        case = {"case_id": cid, "entity_type": "PROVIDER", "entity_id": pid,
                "entity_name": f"{p['name']} ({p['specialty']})" if p is not None else pid,
                "risk_score": row.final_risk, "potential_exposure": row.exposure, "member_impact": row.member_impact,
                "severity": sev, "evidence_strength": row.evidence_strength, "confidence": row.evidence_strength,
                "status": "NEW", "recommendation": rec, "recommendation_reason": f"{why} ({row.evidence_reason})",
                "future_risk_30": row.future_risk_30, "future_risk_60": row.future_risk_60,
                "future_risk_90": row.future_risk_90, "rule_risk": row.rule_risk, "ml_risk": row.ml_risk,
                "graph_risk": row.graph_risk, "historical_risk": row.historical_risk,
                "categories": [r for r in row.triggered_rules if r != "previous_investigation"],
                "provider_ids": [pid], "network_id": row.network_id,
                "specialty": p["specialty"] if p is not None else None,
                "location": p["location"] if p is not None else None,
                "facility_id": p["facility_id"] if p is not None else None,
                "first_signal_date": flagged.service_date.min().date() if len(flagged) else None}
        add_case(case, _provider_case_evidence(pid, row, hits),
                 build_timeline(ctx, [pid], hits, rules.claim_flags, monthly))

    # ---- network cases
    for n in graph.networks:
        provs = n["provider_ids"]
        sub = ps.loc[[p for p in provs if p in ps.index]]
        if n["risk_score"] < rc.network_case_min_risk or (sub.final_risk >= 50).sum() < 2:
            continue
        # Network components: independent member signals combine (noisy-OR over the top 3 members):
        # three providers each showing rule risk is stronger evidence than any one of them alone.
        top_rule = _noisy_or(sorted(sub.rule_risk, reverse=True)[:3])
        hist = _noisy_or(sorted(sub.historical_risk, reverse=True)[:3])
        ml = float(sub.ml_risk.max())
        final = fuse(top_rule, ml, n["risk_score"], hist, rc)
        all_hits = [h for p in provs for h in hits_by_p.get(p, [])]
        trig = [(h.rule, h.score) for h in all_hits if h.triggered]
        n_claims = int(sub.features.map(lambda f: f.get("claim_count", 0)).sum())
        strength, reason, _ = evidence_strength(trig, ml, n["risk_score"], hist,
                                                ctx.data_completeness["overall"], n_claims)
        cats = sorted({h.rule for h in all_hits if h.triggered and h.rule != "previous_investigation"})
        sev = severity_for(final, cats)
        rec, why = recommend(final, strength)
        exposure = float(sub.exposure.sum())
        fl = rules.claim_flags[rules.claim_flags.provider_id.isin(provs)].drop_duplicates("claim_id")
        members = ctx.claims[ctx.claims.claim_id.isin(fl.claim_id)].member_id.nunique()
        cid = f"CASE-{n['network_id']}"
        name = "Network: " + ", ".join(provs[:4]) + (", …" if len(provs) > 4 else "")
        case = {"case_id": cid, "entity_type": "NETWORK", "entity_id": n["network_id"], "entity_name": name,
                "risk_score": final, "potential_exposure": round(exposure, 2), "member_impact": int(members),
                "severity": sev, "evidence_strength": strength, "confidence": strength, "status": "NEW",
                "recommendation": rec, "recommendation_reason": f"{why} ({reason})",
                "future_risk_30": float(sub.future_risk_30.max()), "future_risk_60": float(sub.future_risk_60.max()),
                "future_risk_90": float(sub.future_risk_90.max()), "rule_risk": round(top_rule, 1), "ml_risk": ml,
                "graph_risk": n["risk_score"], "historical_risk": hist, "categories": cats, "provider_ids": provs,
                "network_id": n["network_id"], "specialty": "Multiple", "location": None,
                "facility_id": n["facility_ids"][0] if n["facility_ids"] else None,
                "first_signal_date": fl.service_date.min().date() if len(fl) else None}
        ev = []
        ev.append({"evidence_type": "network", "method": "GRAPH", "title": "Coordinated network detected",
                   "description": f"Graph analytics linked {len(provs)} providers through material ties "
                                  f"(density {n['density']:.2f}). " + "; ".join(n["signals"]) + ".",
                   "source_table": "providers", "source_ids": provs + n["facility_ids"],
                   "source_fields": ["referrals", "relationships.OWNS", "providers.ownership_group",
                                     "claims.member_id"],
                   "metrics": _jsonable({k: n[k] for k in ["density", "member_count", "claim_count", "total_billed",
                                                           "max_referral_share", "max_jaccard", "risk_score"]}),
                   "severity": "HIGH" if n["risk_score"] >= 70 else "MEDIUM",
                   "strength": round(n["risk_score"] / 100, 3), "provider_id": None})
        for p in provs:
            if p in ps.index:
                for e in _provider_case_evidence(p, ps.loc[p], hits_by_p.get(p, [])):
                    if e["method"] == "GRAPH":
                        continue
                    e = dict(e)
                    e["title"] = f"{p}: {e['title']}"
                    ev.append(e)
        add_case(case, ev, build_timeline(ctx, provs, all_hits, rules.claim_flags, monthly))

    # ---- priority + capacity-aware weekly recommendation
    if cases:
        df = pd.DataFrame(cases)
        df["priority_score"] = priority_scores(df, rc)
        for c, p in zip(cases, df.priority_score):
            c["priority_score"] = float(p)
        cases.sort(key=lambda c: -c["priority_score"])
        slots = rc.weekly_capacity
        for c in cases:
            c["recommended_this_week"] = False
            if slots and c["evidence_strength"] in ("HIGH", "MEDIUM") and c["recommendation"] in (
                    REC_PRIORITIZE, REC_RECORDS):
                c["recommended_this_week"] = True
                slots -= 1
    return cases, evidence, timeline


def _summary(ctx, ps, rules, graph, cases, future, timings, per_claim) -> dict:
    flags = rules.claim_flags
    claim_level = flags[~flags.rule.isin(PATTERN_LEVEL_RULES)]
    suspicious_claims = int(claim_level.claim_id.nunique())
    alerts = int(len(flags))  # every individual rule firing on a claim
    high = [c for c in cases if c["risk_score"] >= 70]
    exposure = float(per_claim.amount_at_risk.sum()) if len(per_claim) else 0.0
    # case-level exposure without double counting network + member provider cases
    prov_cases = [c for c in cases if c["entity_type"] == "PROVIDER"]
    case_exposure = float(sum(c["potential_exposure"] for c in prov_cases))
    by_rule = flags.groupby("rule").agg(claims=("claim_id", "nunique"), amount=("amount_at_risk", "sum"))
    providers_alerted = int(flags.provider_id.nunique())
    month = flags.assign(m=pd.to_datetime(flags.service_date).dt.to_period("M").astype(str))
    trend = month[~month.rule.isin(PATTERN_LEVEL_RULES)].groupby("m").agg(
        suspicious_claims=("claim_id", "nunique"), exposure=("amount_at_risk", "sum")).reset_index()
    allc = ctx.active_claims.assign(m=ctx.active_claims.service_date.dt.to_period("M").astype(str))
    vol = allc.groupby("m").agg(claims=("claim_id", "size"), billed=("claim_amount", "sum")).reset_index()
    trend = vol.merge(trend, on="m", how="left").fillna(0)
    bands = [0, 25, 50, 70, 85, 101]
    labels = ["0-25", "25-50", "50-70", "70-85", "85-100"]
    risk_dist = pd.cut(ps.final_risk, bands, right=False, labels=labels).value_counts().reindex(labels).fillna(0)
    fut_dist = {str(h): pd.cut(ps[f"future_risk_{h}"], bands, right=False, labels=labels).value_counts()
                .reindex(labels).fillna(0).astype(int).to_dict() for h in (30, 60, 90)}
    case_future = {str(h): round(float(np.mean([c[f"future_risk_{h}"] for c in cases])) if cases else 0, 1)
                   for h in (30, 60, 90)}
    top_fac = []
    if len(per_claim):
        fc = per_claim.merge(ctx.claims[["claim_id", "facility_id"]], on="claim_id")
        fg = fc.groupby("facility_id").agg(flagged_claims=("claim_id", "size"), exposure=("amount_at_risk", "sum"),
                                           providers=("provider_id", "nunique")).sort_values("exposure",
                                                                                          ascending=False).head(10)
        fac_name = dict(zip(ctx.facilities.facility_id, ctx.facilities.name))
        top_fac = [{"facility_id": f, "name": fac_name.get(f, f), "flagged_claims": int(r.flagged_claims),
                    "exposure": round(float(r.exposure), 2), "providers": int(r.providers)} for f, r in fg.iterrows()]
    method_contrib = {"rules": round(float((ps.rule_risk * 0.40).sum()), 1),
                      "ml_anomaly": round(float((ps.ml_risk * 0.25).sum()), 1),
                      "graph": round(float((ps.graph_risk * 0.20).sum()), 1),
                      "historical": round(float((ps.historical_risk * 0.15).sum()), 1)}
    return _jsonable({
        "as_of_date": str(ctx.as_of.date()),
        "window": [str(ctx.claims.service_date.min().date()), str(ctx.claims.service_date.max().date())],
        "data_completeness": ctx.data_completeness,
        "counts": {"claims": int(len(ctx.claims)), "providers": int(len(ctx.providers)),
                   "members": int(len(ctx.members)), "facilities": int(len(ctx.facilities)),
                   "referrals": int(len(ctx.referrals))},
        "total_billed": round(float(ctx.claims.claim_amount.sum()), 2),
        "funnel": {"raw_claims": int(len(ctx.claims)), "rule_alerts": alerts,
                   "suspicious_claims": suspicious_claims, "providers_with_alerts": providers_alerted,
                   "cases": len(cases), "high_risk_cases": len(high),
                   "recommended_this_week": sum(c.get("recommended_this_week", False) for c in cases)},
        "potential_exposure": round(exposure, 2),
        "case_exposure": round(case_exposure, 2),
        "category_distribution": [{"category": r, "label": RULE_LABELS.get(r, r), "claims": int(v.claims),
                                   "amount": round(float(v.amount), 2)} for r, v in by_rule.iterrows()],
        "case_category_counts": pd.Series([c_ for c in cases for c_ in c["categories"]]).value_counts().to_dict()
        if cases else {},
        "trend": trend.rename(columns={"m": "month"}).round(2).to_dict("records"),
        "risk_distribution": {k: int(v) for k, v in risk_dist.items()},
        "future_risk_distribution": fut_dist,
        "case_mean_future_risk": case_future,
        "severity_counts": pd.Series([c["severity"] for c in cases]).value_counts().to_dict() if cases else {},
        "evidence_counts": pd.Series([c["evidence_strength"] for c in cases]).value_counts().to_dict() if cases else {},
        "top_facilities": top_fac,
        "method_contribution": method_contrib,
        "networks_detected": len(graph.networks),
        "suspicious_networks": sum(1 for n in graph.networks if n["risk_score"] >= 55),
        "future_model": future.metrics,
        "future_feature_importance": future.feature_importance,
        "timings_s": {k: round(v, 2) for k, v in timings.items()},
    })
