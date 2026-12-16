"""ML Anomaly Risk: Isolation Forest over peer-relative provider features.

An anomaly score says "this provider's overall billing profile is unusual
compared with peers". It is NOT evidence of wrongdoing on its own - busy,
specialised, or newly opened practices are also unusual. That is why it is one
of four components and why evidence strength requires agreement across methods.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from ml.features.provider_features import ML_FEATURES, peer_relative

FEATURE_LABELS = {
    "claim_count": "claim volume", "average_claim_amount": "average claim amount",
    "total_claim_amount": "total billed", "unique_members": "distinct members",
    "unique_procedures": "distinct procedures", "high_cost_procedure_ratio": "high-cost procedure share",
    "duplicate_claim_ratio": "duplicate claim share", "referral_count": "referrals made",
    "referral_concentration": "referral concentration", "facility_count": "facilities billed from",
    "location_count": "service locations", "billing_growth_30d": "30-day billing growth",
    "billing_growth_60d": "60-day billing growth", "billing_growth_90d": "90-day billing growth",
    "previous_investigation": "prior investigation", "network_degree": "network degree",
    "network_risk": "network risk",
}


@dataclass
class AnomalyResults:
    ml_risk: pd.Series              # 0-100
    raw_score: pd.Series            # higher = more anomalous
    explanations: dict[str, list]   # provider -> top contributing deviations
    model: IsolationForest
    feature_matrix: pd.DataFrame


def run_isolation_forest(features: pd.DataFrame, seed: int = 42, n_estimators: int = 300) -> AnomalyResults:
    x = peer_relative(features)
    # Robust standardisation (median / IQR) so heavy-tailed features do not dominate
    med = x.median()
    iqr = (x.quantile(0.75) - x.quantile(0.25)).replace(0, np.nan)
    scale = iqr.fillna(x.std().replace(0, 1)).fillna(1)
    z = ((x - med) / scale).clip(-25, 25)
    model = IsolationForest(n_estimators=n_estimators, contamination="auto", random_state=seed)
    model.fit(z.values)
    raw = pd.Series(-model.score_samples(z.values), index=z.index)
    # Map to 0-100: the median provider -> 0, the 99th percentile -> 100. Most normal providers
    # land in 0-30; only genuinely unusual profiles approach 100.
    p50, p99 = raw.quantile(0.5), raw.quantile(0.99)
    ml_risk = (100 * ((raw - p50) / max(p99 - p50, 1e-9)).clip(0, 1)).round(1)
    # Explanation: the features with the largest robust deviations from specialty peers
    expl = {}
    for pid, row in z.iterrows():
        top = row.abs().sort_values(ascending=False).head(4)
        expl[pid] = [{"feature": k, "label": FEATURE_LABELS.get(k, k), "deviation": round(float(row[k]), 2),
                      "value": round(float(features.loc[pid, k]), 4),
                      "direction": "above" if row[k] > 0 else "below"} for k in top.index if abs(row[k]) >= 1.5]
    return AnomalyResults(ml_risk=ml_risk, raw_score=raw.round(4), explanations=expl, model=model,
                          feature_matrix=z)


__all__ = ["run_isolation_forest", "AnomalyResults", "ML_FEATURES", "FEATURE_LABELS"]
