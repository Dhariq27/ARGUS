"""Provider-level feature table (the 17 features named in the spec plus specialty context)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ml.catalog import SPECIALTIES, high_cost_codes_for
from ml.features.context import AnalysisContext


def billing_growth(claims: pd.DataFrame, as_of: pd.Timestamp, days: int) -> pd.Series:
    """Growth of billed dollars in the last `days` vs the preceding `days` (ratio - 1), per provider.
    Smoothed with a small pseudo-count so new low-volume providers do not explode."""
    recent = claims[(claims.service_date > as_of - pd.Timedelta(days=days)) & (claims.service_date <= as_of)]
    prior = claims[(claims.service_date > as_of - pd.Timedelta(days=2 * days))
                   & (claims.service_date <= as_of - pd.Timedelta(days=days))]
    a = recent.groupby("provider_id").claim_amount.sum()
    b = prior.groupby("provider_id").claim_amount.sum()
    idx = a.index.union(b.index)
    a, b = a.reindex(idx, fill_value=0), b.reindex(idx, fill_value=0)
    pseudo = 500.0
    return ((a + pseudo) / (b + pseudo) - 1).clip(-1, 20)


def build_provider_features(ctx: AnalysisContext, rule_claim_flags: pd.DataFrame,
                            graph_feats: pd.DataFrame | None = None) -> pd.DataFrame:
    c = ctx.active_claims
    pids = ctx.providers.provider_id
    g = c.groupby("provider_id")
    f = pd.DataFrame(index=pd.Index(pids, name="provider_id"))
    f["specialty"] = ctx.providers.set_index("provider_id").specialty
    f["claim_count"] = g.size()
    f["average_claim_amount"] = g.claim_amount.mean()
    f["total_claim_amount"] = g.claim_amount.sum()
    f["unique_members"] = g.member_id.nunique()
    f["unique_procedures"] = g.procedure_code.nunique()
    hc = {s: high_cost_codes_for(s) for s in SPECIALTIES}
    c_hc = c.assign(_hc=[code in hc.get(s, set()) for code, s in zip(c.procedure_code, c.specialty)])
    f["high_cost_procedure_ratio"] = c_hc.groupby("provider_id")._hc.mean()
    dup = rule_claim_flags[rule_claim_flags.rule == "duplicate_billing"].groupby("provider_id").claim_id.nunique()
    f["duplicate_claim_ratio"] = (dup / f.claim_count).reindex(f.index)
    r = ctx.referrals
    if len(r):
        out = r.groupby("referring_provider_id")
        f["referral_count"] = out.size()
        top = r.groupby(["referring_provider_id", "receiving_provider_id"]).size().groupby(level=0).max()
        f["referral_concentration"] = (top / f.referral_count).where(f.referral_count >= 5)
        f["inbound_referrals"] = r.groupby("receiving_provider_id").size()
    else:
        f["referral_count"] = 0
        f["referral_concentration"] = 0
        f["inbound_referrals"] = 0
    f["facility_count"] = g.facility_id.nunique()
    f["location_count"] = g.service_location.nunique()
    for d in (30, 60, 90):
        f[f"billing_growth_{d}d"] = billing_growth(c, ctx.as_of, d)
    f["previous_investigation"] = f.index.isin(ctx.investigations.provider_id.dropna()).astype(int)
    if graph_feats is not None:
        f["network_degree"] = graph_feats.network_degree
        f["network_risk"] = graph_feats.graph_risk
    else:
        f["network_degree"] = 0
        f["network_risk"] = 0
    num = f.columns.drop("specialty")
    f[num] = f[num].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    return f


# Features fed to the Isolation Forest, and how each is made peer-relative.
#   "ratio": value / specialty median (log-scaled) - volume-like features differ by specialty
#   "diff":  value - specialty median
#   "raw":   used as-is
ML_FEATURES: dict[str, str] = {
    "claim_count": "ratio", "average_claim_amount": "ratio", "total_claim_amount": "ratio",
    "unique_members": "ratio", "unique_procedures": "diff", "high_cost_procedure_ratio": "diff",
    "duplicate_claim_ratio": "raw", "referral_count": "ratio", "referral_concentration": "raw",
    "facility_count": "diff", "location_count": "diff", "billing_growth_30d": "raw",
    "billing_growth_60d": "raw", "billing_growth_90d": "raw", "previous_investigation": "raw",
    "network_degree": "ratio", "network_risk": "raw",
}


def peer_relative(f: pd.DataFrame) -> pd.DataFrame:
    """Transform features so that 'normal for this specialty' maps near zero."""
    out = pd.DataFrame(index=f.index)
    med = f.groupby("specialty")[list(ML_FEATURES)].transform("median")
    for col, how in ML_FEATURES.items():
        if how == "ratio":
            out[col] = np.log((f[col] + 1) / (med[col] + 1))
        elif how == "diff":
            out[col] = f[col] - med[col]
        else:
            out[col] = f[col]
    return out.fillna(0.0)
