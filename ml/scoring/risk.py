"""Risk fusion, evidence strength, recommendations and SIU prioritisation.

Everything here is deterministic. The LLM never touches these numbers.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HARM_RULES = {"phantom_services", "impossible_timing"}
SEVERITY_SCORE = {"CRITICAL": 100, "HIGH": 75, "MEDIUM": 45, "LOW": 20}
EVIDENCE_SCORE = {"HIGH": 100, "MEDIUM": 60, "LOW": 25}

REC_PRIORITIZE = "PRIORITIZE FOR SIU REVIEW"
REC_RECORDS = "REQUEST RECORDS / TARGETED REVIEW"
REC_MONITOR = "MONITOR / REQUEST ADDITIONAL EVIDENCE"
REC_NONE = "NO ACTION - CONTINUE ROUTINE MONITORING"


@dataclass
class RiskConfig:
    # Final risk = weighted blend of the four components (spec default 40/25/20/15)
    weights: dict[str, float] = field(default_factory=lambda: {"rule": 0.40, "ml": 0.25, "graph": 0.20,
                                                               "historical": 0.15})
    # A strong deterministic finding should not be diluted just because the provider has no network
    # or investigation history. The blend is floored at this fraction of the rule score.
    rule_floor: float = 0.80
    # SIU priority weights (sum to 1)
    priority_weights: dict[str, float] = field(default_factory=lambda: {
        "risk": 0.30, "exposure": 0.20, "member_impact": 0.10, "severity": 0.10, "evidence": 0.15,
        "future_risk": 0.15})
    provider_case_min_risk: float = 40.0
    network_case_min_risk: float = 55.0
    weekly_capacity: int = 15


def fuse(rule: float, ml: float, graph: float, hist: float, cfg: RiskConfig) -> float:
    w = cfg.weights
    blend = w["rule"] * rule + w["ml"] * ml + w["graph"] * graph + w["historical"] * hist
    return round(float(min(100.0, max(blend, cfg.rule_floor * rule))), 1)


def evidence_strength(triggered: list[tuple[str, float]], ml: float, graph: float, hist: float,
                      completeness: float, claim_count: int) -> tuple[str, str, dict]:
    """HIGH / MEDIUM / LOW based on independent signals, cross-method agreement, history,
    graph evidence and data completeness. Returns (strength, reason, details)."""
    behavioural = [(r, s) for r, s in triggered if r != "previous_investigation"]
    strong = [r for r, s in behavioural if s >= 0.5]
    methods = set()
    if behavioural:
        methods.add("rules")
    if ml >= 60:
        methods.add("ML anomaly")
    if graph >= 50:
        methods.add("graph")
    points = len(strong) + 0.5 * (len(behavioural) - len(strong)) + 0.75 * ("ML anomaly" in methods) \
        + 0.75 * ("graph" in methods) + 0.5 * (hist >= 40)
    if points >= 3 and len(methods) >= 2:
        level = "HIGH"
    elif points >= 1.75:
        level = "MEDIUM"
    else:
        level = "LOW"
    reasons = [f"{len(behavioural)} rule signal(s) ({len(strong)} strong)",
               f"methods in agreement: {', '.join(sorted(methods)) or 'none'}"]
    downgraded = False
    if completeness < 0.75 or claim_count < 15:
        downgraded = True
        level = {"HIGH": "MEDIUM", "MEDIUM": "LOW", "LOW": "LOW"}[level]
        reasons.append("downgraded: incomplete data or low claim volume")
    return level, "; ".join(reasons), {"points": round(points, 2), "strong_rules": strong,
                                       "methods": sorted(methods), "downgraded_for_data": downgraded}


def severity_for(risk: float, rules: list[str]) -> str:
    sev = "CRITICAL" if risk >= 85 else "HIGH" if risk >= 70 else "MEDIUM" if risk >= 50 else "LOW"
    if HARM_RULES & set(rules) and risk >= 60 and sev in ("MEDIUM", "LOW"):
        sev = "HIGH"   # potential member-harm patterns are escalated in severity (not in recommendation)
    return sev


def recommend(risk: float, strength: str) -> tuple[str, str]:
    """Uncertainty-aware recommendation. Weak evidence is never escalated, whatever the score."""
    if strength == "LOW":
        return REC_MONITOR, ("Evidence strength is LOW (a single or weak signal, or limited data). "
                             "Do not escalate; monitor and request additional evidence.")
    if strength == "MEDIUM":
        if risk >= 70:
            return REC_RECORDS, ("Elevated risk with moderate evidence. Request medical/delivery records "
                                 "or apply targeted pre-payment review before any SIU escalation.")
        return REC_MONITOR, "Moderate evidence at moderate risk. Monitor; gather additional evidence."
    if risk >= 70:
        return REC_PRIORITIZE, ("Multiple independent, strong signals agree across detection methods. "
                                "Prioritise for human SIU review.")
    return REC_RECORDS, "Strong evidence but moderate risk. Request records / targeted review."


def priority_scores(cases: pd.DataFrame, cfg: RiskConfig) -> pd.Series:
    """0-100 priority. Exposure and member impact are log-scaled against the largest case so a
    single very large case does not flatten everything else."""
    w = cfg.priority_weights
    exp_s = 100 * np.log1p(cases.potential_exposure) / max(np.log1p(cases.potential_exposure.max()), 1e-9)
    mem_s = 100 * np.log1p(cases.member_impact) / max(np.log1p(cases.member_impact.max()), 1e-9)
    p = (w["risk"] * cases.risk_score + w["exposure"] * exp_s + w["member_impact"] * mem_s
         + w["severity"] * cases.severity.map(SEVERITY_SCORE)
         + w["evidence"] * cases.evidence_strength.map(EVIDENCE_SCORE)
         + w["future_risk"] * cases.future_risk_90)
    return p.round(1)
