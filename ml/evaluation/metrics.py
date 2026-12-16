"""Evaluation against synthetic ground truth.

Only meaningful for the synthetic benchmark (uploaded real-world-style data has
no labels). Every number here is computed from the run; nothing is hard-coded.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support, roc_auc_score

ACTIONABLE = {"HIGH", "MEDIUM"}


def _prf(y_true, y_pred) -> dict:
    p, r, f, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {"precision": round(float(p), 4), "recall": round(float(r), 4), "f1": round(float(f), 4),
            "confusion_matrix": {"tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn)}}


def _auc(y, s) -> float | None:
    y = np.asarray(y)
    if len(np.unique(y)) < 2:
        return None
    return round(float(roc_auc_score(y, s)), 4)


def evaluate(provider_scores: pd.DataFrame, cases: list[dict], claim_flags: pd.DataFrame,
             gt_providers: pd.DataFrame, gt_claims: pd.DataFrame, n_claims: int, funnel: dict) -> dict:
    if gt_providers is None or gt_providers.empty:
        return {"available": False, "reason": "No ground-truth labels loaded (uploaded data is unlabelled)."}
    gt = gt_providers.set_index("provider_id")
    ps = provider_scores.join(gt[["suspicious_label", "borderline"]], how="inner")
    y = ps.suspicious_label.astype(int).values

    prov_cases = {c["entity_id"]: c for c in cases if c["entity_type"] == "PROVIDER"}
    # Providers covered by a network case also count as surfaced
    in_net_case = {p for c in cases if c["entity_type"] == "NETWORK" for p in c["provider_ids"]}
    surfaced = np.array([(p in prov_cases) or (p in in_net_case) for p in ps.index]).astype(int)
    actionable = np.array([
        (p in prov_cases and prov_cases[p]["evidence_strength"] in ACTIONABLE)
        or any(p in c["provider_ids"] and c["evidence_strength"] in ACTIONABLE for c in cases
               if c["entity_type"] == "NETWORK") for p in ps.index]).astype(int)
    risk70 = (ps.final_risk >= 70).astype(int).values

    out: dict = {"available": True, "label": "Evaluation on synthetic benchmark data",
                 "n_providers": int(len(ps)), "n_suspicious": int(y.sum()),
                 "n_borderline": int(ps.borderline.astype(bool).sum())}
    out["provider_level"] = {
        "case_generated": _prf(y, surfaced),
        "actionable_case (evidence MEDIUM/HIGH)": _prf(y, actionable),
        "final_risk >= 70": _prf(y, risk70),
    }
    out["roc_auc"] = {"final_risk": _auc(y, ps.final_risk), "rules_only": _auc(y, ps.rule_risk),
                      "ml_anomaly_only": _auc(y, ps.ml_risk), "graph_only": _auc(y, ps.graph_risk),
                      "historical_only": _auc(y, ps.historical_risk)}
    # Ablation: drop one component at a time (re-normalised weights) - "detection method contribution"
    comps = {"rule_risk": 0.40, "ml_risk": 0.25, "graph_risk": 0.20, "historical_risk": 0.15}
    ablation = {}
    for drop in comps:
        w = {k: v for k, v in comps.items() if k != drop}
        tot = sum(w.values())
        s = sum(ps[k] * v / tot for k, v in w.items())
        ablation[f"without_{drop.replace('_risk', '')}"] = _auc(y, s)
    out["ablation_auc"] = ablation

    # Borderline (label 0, single mild deviation) - should NOT be escalated
    bl = ps[ps.borderline.astype(bool)]
    out["borderline_handling"] = {
        "count": int(len(bl)),
        "with_case": int(sum(p in prov_cases for p in bl.index)),
        "escalated (PRIORITIZE)": int(sum(prov_cases[p]["recommendation"].startswith("PRIORITIZE")
                                          for p in bl.index if p in prov_cases)),
        "mean_final_risk": round(float(bl.final_risk.mean()), 1) if len(bl) else None,
    }
    # Claim level: injected suspicious claims vs claim-level rule flags
    if gt_claims is not None and len(gt_claims):
        claim_level = claim_flags[claim_flags.rule != "excessive_utilization"]
        flagged = set(claim_level.claim_id)
        truth = set(gt_claims.claim_id)
        tp = len(flagged & truth)
        fp = len(flagged - truth)
        fn = len(truth - flagged)
        p = tp / max(tp + fp, 1)
        r = tp / max(tp + fn, 1)
        out["claim_level"] = {"precision": round(p, 4), "recall": round(r, 4),
                              "f1": round(2 * p * r / max(p + r, 1e-9), 4),
                              "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": n_claims - tp - fp - fn},
                              "note": "Injected claims include volume-padding claims that are individually "
                                      "normal; these are detectable only at provider level, which caps "
                                      "claim-level recall by design."}
    # Network detection
    true_nets = gt.dropna(subset=["network_id"]).groupby("network_id").apply(lambda g: set(g.index)).to_dict()
    net_cases = [set(c["provider_ids"]) for c in cases if c["entity_type"] == "NETWORK"]
    out["network_detection"] = {nid: {"providers": sorted(m), "recovered": any(m <= nc for nc in net_cases),
                                      "best_overlap": max([len(m & nc) / len(m | nc) for nc in net_cases] + [0])}
                                for nid, m in true_nets.items()}
    out["alert_reduction"] = {
        "raw_claims": funnel["raw_claims"], "initial_alerts": funnel["rule_alerts"],
        "suspicious_claims": funnel["suspicious_claims"], "cases": funnel["cases"],
        "high_risk_cases": funnel["high_risk_cases"], "top_siu_cases": funnel["recommended_this_week"],
        "reduction_alerts_to_cases": round(1 - funnel["cases"] / max(funnel["rule_alerts"], 1), 4),
        "reduction_alerts_to_top": round(1 - funnel["recommended_this_week"] / max(funnel["rule_alerts"], 1), 4),
        "top_siu_precision": round(float(np.mean([
            1 if (c["entity_type"] == "NETWORK" and any(gt.loc[p, "suspicious_label"] == 1 for p in c["provider_ids"]
                                                       if p in gt.index))
            or (c["entity_type"] == "PROVIDER" and c["entity_id"] in gt.index
                and gt.loc[c["entity_id"], "suspicious_label"] == 1) else 0
            for c in cases if c.get("recommended_this_week")] or [0])), 4),
    }
    return out
