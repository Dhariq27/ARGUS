"""Descriptive statistics for a generated (or uploaded) dataset."""
from __future__ import annotations

import pandas as pd


def dataset_stats(t: dict[str, pd.DataFrame]) -> dict:
    claims = t["claims"]
    gt = t.get("ground_truth_providers")
    gtc = t.get("ground_truth_claims")
    s: dict = {"row_counts": {k: int(len(v)) for k, v in t.items()}}
    s["claims_window"] = [str(pd.to_datetime(claims.service_date).min().date()),
                          str(pd.to_datetime(claims.service_date).max().date())]
    s["total_billed"] = round(float(claims.claim_amount.sum()), 2)
    s["status_mix"] = claims.status.value_counts().to_dict()
    prov = t["providers"]
    vol = claims.groupby("provider_id").size()
    s["claims_per_provider"] = {"median": float(vol.median()), "p90": float(vol.quantile(0.9)), "max": int(vol.max())}
    s["specialty_counts"] = prov.specialty.value_counts().to_dict()
    if gt is not None:
        s["suspicious_providers"] = int(gt.suspicious_label.sum())
        s["borderline_providers"] = int(gt.borderline.sum())
        scen = gt[gt.scenarios.astype(str) != ""].scenarios.astype(str).str.split(";").explode().value_counts()
        s["scenario_counts"] = scen.to_dict()
        s["networks"] = gt.dropna(subset=["network_id"]).groupby("network_id").provider_id.apply(list).to_dict()
    if gtc is not None and len(gtc):
        s["injected_claims"] = int(len(gtc))
        s["injected_claim_share"] = round(len(gtc) / len(claims), 4)
        s["injected_claim_scenarios"] = gtc.injected_scenario.value_counts().to_dict()
    ring = claims[claims.provider_id.isin(["P0101", "P0102", "P0103"])]
    if len(ring):
        s["demo_ring"] = {"claims": int(len(ring)), "billed": round(float(ring.claim_amount.sum()), 2),
                          "claims_by_provider": ring.provider_id.value_counts().to_dict()}
    return s


def format_stats(s: dict) -> str:
    lines = ["=" * 60, "CLAIMSHIELD NEXUS — SYNTHETIC DATASET STATISTICS", "=" * 60]
    for k, v in s["row_counts"].items():
        lines.append(f"  {k:<24}{v:>10,}")
    lines.append(f"  claims window           {s['claims_window'][0]} → {s['claims_window'][1]}")
    lines.append(f"  total billed            ${s['total_billed']:,.0f}")
    lines.append(f"  status mix              {s['status_mix']}")
    lines.append(f"  claims/provider         {s['claims_per_provider']}")
    for k in ["suspicious_providers", "borderline_providers", "injected_claims", "injected_claim_share"]:
        if k in s:
            lines.append(f"  {k:<24}{s[k]}")
    if "scenario_counts" in s:
        lines.append("  provider scenarios:")
        for k, v in s["scenario_counts"].items():
            lines.append(f"     {k:<34}{v}")
    if "networks" in s:
        lines.append(f"  injected networks       {s['networks']}")
    if "demo_ring" in s:
        lines.append(f"  demo ring               {s['demo_ring']}")
    return "\n".join(lines)
