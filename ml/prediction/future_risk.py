"""Predicted repeat / escalation risk over 30, 60 and 90 days.

Target definition (what is being predicted)
-------------------------------------------
For a provider at cutoff date t and horizon h, the outcome is positive when the
provider's *rule-flagged* activity in (t, t+h] either
  - repeats:   at least k_h flagged claims (k = 3 / 4 / 5 for 30 / 60 / 90 days), or
  - escalates: flagged dollars rise to >= 1.5x the previous window of the same length
               (with at least 2 flagged claims).
This is "predicted repeat/escalation of flagged behaviour", NOT a probability of fraud.

Model (hybrid LSTM + gradient-boosted trees)
--------------------------------------------
1. A NumPy LSTM reads each provider's last 16 weeks of activity (claims, billed $,
   flagged claims, flagged $) and outputs one probability per horizon.
2. Gradient-boosted trees (XGBoost; scikit-learn HistGradientBoosting if XGBoost
   is not installed) combine tabular point-in-time features with the LSTM output.
   During training the LSTM feature is produced out-of-fold (by provider) so the
   trees never see an LSTM prediction made on its own training rows.

Training rows come from monthly cutoffs inside the data window; all features use
only data on or before the cutoff. Evaluation uses provider-grouped CV, so a
provider is never in both train and test.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

from ml.features.context import AnalysisContext
from ml.prediction.lstm import NumpyLSTM

try:  # XGBoost is the preferred learner; fall back gracefully if it is not installed
    from xgboost import XGBClassifier
    HAVE_XGB = True
except Exception:  # pragma: no cover - environment dependent
    HAVE_XGB = False
from sklearn.ensemble import HistGradientBoostingClassifier

HORIZONS = (30, 60, 90)
N_WEEKS = 16
REPEAT_K = {30: 3, 60: 4, 90: 5}
TAB_FEATURES = ["claims_30", "claims_90", "billed_30", "billed_90", "growth_30", "growth_90", "flagged_30",
                "flagged_90", "flagged_amt_90", "flagged_share_90", "members_90", "prior_investigation",
                "tie_degree", "ownership_tie"]


@dataclass
class FutureRiskResults:
    predictions: pd.DataFrame                      # provider_id -> future_risk_30/60/90 (0-100)
    metrics: dict = field(default_factory=dict)    # CV AUCs, base rates, ablation
    feature_importance: dict = field(default_factory=dict)
    learner: str = ""
    error: str | None = None


def _learner():
    if HAVE_XGB:
        return XGBClassifier(n_estimators=160, max_depth=3, learning_rate=0.06, subsample=0.9,
                             colsample_bytree=0.9, min_child_weight=2, reg_lambda=1.0, eval_metric="logloss",
                             random_state=0, n_jobs=2, verbosity=0)
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.06, max_iter=160, random_state=0)


class _Frames:
    """Pre-aggregated daily series so per-cutoff feature extraction is fast."""

    def __init__(self, ctx: AnalysisContext, flags: pd.DataFrame):
        c = ctx.active_claims[["claim_id", "provider_id", "member_id", "service_date", "claim_amount"]]
        fl = flags.drop_duplicates("claim_id")[["claim_id", "amount_at_risk"]]
        c = c.merge(fl, on="claim_id", how="left")
        c["flagged"] = c.amount_at_risk.notna().astype(int)
        c["flagged_amt"] = c.amount_at_risk.fillna(0.0)
        self.c = c
        self.pids = ctx.providers.provider_id.tolist()
        self.inv = ctx.investigations.dropna(subset=["provider_id"])

    def window(self, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        w = self.c[(self.c.service_date > start) & (self.c.service_date <= end)]
        g = w.groupby("provider_id")
        return pd.DataFrame({"claims": g.size(), "billed": g.claim_amount.sum(), "flagged": g.flagged.sum(),
                             "flagged_amt": g.flagged_amt.sum(), "members": g.member_id.nunique()}
                            ).reindex(self.pids).fillna(0.0)

    def tabular(self, t: pd.Timestamp, graph_feats: pd.DataFrame) -> pd.DataFrame:
        w30, w90 = self.window(t - pd.Timedelta(days=30), t), self.window(t - pd.Timedelta(days=90), t)
        p30 = self.window(t - pd.Timedelta(days=60), t - pd.Timedelta(days=30))
        p90 = self.window(t - pd.Timedelta(days=180), t - pd.Timedelta(days=90))
        f = pd.DataFrame(index=pd.Index(self.pids, name="provider_id"))
        f["claims_30"], f["claims_90"] = w30.claims, w90.claims
        f["billed_30"], f["billed_90"] = np.log1p(w30.billed), np.log1p(w90.billed)
        f["growth_30"] = np.log((w30.billed + 300) / (p30.billed + 300))
        f["growth_90"] = np.log((w90.billed + 300) / (p90.billed + 300))
        f["flagged_30"], f["flagged_90"] = w30.flagged, w90.flagged
        f["flagged_amt_90"] = np.log1p(w90.flagged_amt)
        f["flagged_share_90"] = (w90.flagged / w90.claims.replace(0, np.nan)).fillna(0)
        f["members_90"] = w90.members
        prior = self.inv[self.inv.opened_date <= t].provider_id.unique()
        f["prior_investigation"] = f.index.isin(prior).astype(int)
        f["tie_degree"] = graph_feats.tie_degree.reindex(f.index).fillna(0)
        f["ownership_tie"] = graph_feats.ownership_tie.reindex(f.index).fillna(False).astype(int)
        return f

    def sequences(self, t: pd.Timestamp) -> np.ndarray:
        """(providers, N_WEEKS, 4): log1p of weekly claims, billed, flagged claims, flagged $."""
        start = t - pd.Timedelta(weeks=N_WEEKS)
        w = self.c[(self.c.service_date > start) & (self.c.service_date <= t)]
        wk = ((w.service_date - start).dt.days.clip(lower=1) - 1) // 7
        wk = wk.clip(upper=N_WEEKS - 1)
        agg = w.assign(wk=wk).groupby(["provider_id", "wk"]).agg(
            n=("claim_id", "size"), b=("claim_amount", "sum"), f=("flagged", "sum"), fa=("flagged_amt", "sum"))
        arr = np.zeros((len(self.pids), N_WEEKS, 4))
        pos = {p: i for i, p in enumerate(self.pids)}
        for (p, k), r in agg.iterrows():
            if p in pos:
                arr[pos[p], int(k)] = [r.n, r.b, r.f, r.fa]
        return np.log1p(arr)

    def labels(self, t: pd.Timestamp, as_of: pd.Timestamp) -> np.ndarray:
        out = np.full((len(self.pids), len(HORIZONS)), np.nan)
        for j, h in enumerate(HORIZONS):
            if t + pd.Timedelta(days=h) > as_of:
                continue  # outcome not yet observable
            fut = self.window(t, t + pd.Timedelta(days=h))
            past = self.window(t - pd.Timedelta(days=h), t)
            repeat = fut.flagged >= REPEAT_K[h]
            escalate = (fut.flagged >= 2) & (fut.flagged_amt >= 1.5 * past.flagged_amt.clip(lower=1))
            out[:, j] = (repeat | escalate).astype(float).values
        return out


def _seq_scale(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    flat = x.reshape(-1, x.shape[-1])
    return flat.mean(0), flat.std(0) + 1e-6


def train_and_predict(ctx: AnalysisContext, flags: pd.DataFrame, graph_feats: pd.DataFrame,
                      seed: int = 0, lstm_epochs: int = 30) -> FutureRiskResults:
    fr = _Frames(ctx, flags)
    as_of = ctx.as_of
    start = fr.c.service_date.min()
    # Monthly cutoffs with at least N_WEEKS of history before them and a 30-day outcome after.
    first = (start + pd.Timedelta(weeks=N_WEEKS)).normalize()
    cutoffs = pd.date_range(first, as_of - pd.Timedelta(days=30), freq="MS")
    if len(cutoffs) < 2:
        cutoffs = pd.date_range(first, as_of - pd.Timedelta(days=30), freq="14D")
    if len(cutoffs) < 2:
        return _fallback(ctx, fr, graph_feats, "Not enough history for temporal training (need ~5 months).")

    X_tab, X_seq, Y, groups = [], [], [], []
    for t in cutoffs:
        X_tab.append(fr.tabular(t, graph_feats))
        X_seq.append(fr.sequences(t))
        Y.append(fr.labels(t, as_of))
        groups += fr.pids
    tab = pd.concat(X_tab, ignore_index=True)
    seq = np.concatenate(X_seq)
    y = np.concatenate(Y)
    groups = np.array(groups)
    mu, sd = _seq_scale(seq)
    seq_n = (seq - mu) / sd
    mask = (~np.isnan(y)).astype(float)
    y0 = np.nan_to_num(y)

    # ---- out-of-fold LSTM predictions (feature for the trees)
    gkf = GroupKFold(n_splits=3)
    oof = np.zeros_like(y0)
    for tr, te in gkf.split(seq_n, groups=groups):
        m = NumpyLSTM(seq_n.shape[-1], hidden=16, n_outputs=len(HORIZONS), seed=seed)
        m.fit(seq_n[tr], y0[tr], mask[tr], epochs=lstm_epochs, batch=256, lr=0.01, seed=seed)
        oof[te] = m.predict_proba(seq_n[te])
    lstm = NumpyLSTM(seq_n.shape[-1], hidden=16, n_outputs=len(HORIZONS), seed=seed)
    lstm.fit(seq_n, y0, mask, epochs=lstm_epochs, batch=256, lr=0.01, seed=seed)

    # ---- per-horizon trees, with CV evaluation + ablation (trees without the LSTM feature)
    metrics: dict = {"cutoffs": [str(c.date()) for c in cutoffs], "training_rows": int(len(tab)),
                     "learner": "xgboost" if HAVE_XGB else "sklearn-hist-gradient-boosting",
                     "sequence_model": f"NumPy LSTM (hidden=16, {N_WEEKS} weekly steps)", "horizons": {}}
    final_tab = fr.tabular(as_of, graph_feats)
    final_seq = (fr.sequences(as_of) - mu) / sd
    final_lstm = lstm.predict_proba(final_seq)
    preds = pd.DataFrame(index=pd.Index(fr.pids, name="provider_id"))
    importance = {}
    for j, h in enumerate(HORIZONS):
        rows = mask[:, j] == 1
        if rows.sum() < 50 or len(np.unique(y0[rows, j])) < 2:
            preds[f"future_risk_{h}"] = np.nan
            metrics["horizons"][str(h)] = {"status": "insufficient labelled outcomes"}
            continue
        Xh = tab[rows].assign(lstm_score=oof[rows, j])
        yh, gh = y0[rows, j], groups[rows]
        cv_h, cv_tab, cv_lstm = np.zeros(len(yh)), np.zeros(len(yh)), oof[rows, j]
        for tr, te in GroupKFold(n_splits=3).split(Xh, groups=gh):
            m1 = _learner().fit(Xh.iloc[tr], yh[tr])
            cv_h[te] = m1.predict_proba(Xh.iloc[te])[:, 1]
            m2 = _learner().fit(Xh.iloc[tr][TAB_FEATURES], yh[tr])
            cv_tab[te] = m2.predict_proba(Xh.iloc[te][TAB_FEATURES])[:, 1]
        model = _learner().fit(Xh, yh)
        p = model.predict_proba(final_tab.assign(lstm_score=final_lstm[:, j]))[:, 1]
        preds[f"future_risk_{h}"] = np.round(100 * p, 1)
        metrics["horizons"][str(h)] = {
            "rows": int(rows.sum()), "positive_rate": round(float(yh.mean()), 4),
            "auc_hybrid": round(float(roc_auc_score(yh, cv_h)), 4),
            "auc_trees_only": round(float(roc_auc_score(yh, cv_tab)), 4),
            "auc_lstm_only": round(float(roc_auc_score(yh, cv_lstm)), 4),
        }
        imp = getattr(model, "feature_importances_", None)
        if imp is not None:
            importance[str(h)] = dict(sorted(zip(Xh.columns, np.round(imp.astype(float), 4)),
                                             key=lambda kv: -kv[1])[:8])
    # Horizons are nested windows, so risk should not decrease with horizon.
    cols = [f"future_risk_{h}" for h in HORIZONS]
    preds[cols] = np.maximum.accumulate(preds[cols].fillna(0).values, axis=1)
    return FutureRiskResults(predictions=preds, metrics=metrics, feature_importance=importance,
                             learner=metrics["learner"])


def _fallback(ctx, fr: _Frames, graph_feats, reason: str) -> FutureRiskResults:
    """Fail-safe: a transparent heuristic when there is too little history to train."""
    t = fr.tabular(ctx.as_of, graph_feats)
    base = (t.flagged_share_90.clip(0, 1) * 60 + (t.growth_90.clip(0, 2) * 15)).clip(0, 95)
    preds = pd.DataFrame({f"future_risk_{h}": (base * (0.8 + 0.1 * i)).round(1)
                          for i, h in enumerate(HORIZONS)}, index=t.index)
    return FutureRiskResults(predictions=preds, metrics={"fallback": True, "reason": reason},
                             learner="heuristic-fallback", error=reason)
