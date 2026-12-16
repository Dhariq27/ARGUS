"""Deterministic, explainable rule engine.

Each rule examines the whole dataset and returns, per provider, a `RuleHit`:
triggered flag, a 0-1 score, plain-language explanation, metrics, and the IDs
of the source records that support it. Rules also emit claim-level flags with a
dollar "amount at risk" used for potential-exposure estimates.

Wording is deliberately non-accusatory ("insufficient supporting evidence",
"pattern consistent with ...") - a rule hit is a reason to look, not a finding.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ml.catalog import BUNDLES, EM_LEVELS, HIGH_EM_LEVELS, PROCEDURES
from ml.features.context import AnalysisContext

ORDERED_SERVICE_SPECIALTIES = {"Laboratory", "Radiology", "Physical Therapy", "DME Supplier", "Home Health"}


@dataclass
class RuleConfig:
    """Rule weights (points per fully-triggered rule) and thresholds. All configurable."""
    weights: dict[str, float] = field(default_factory=lambda: {
        "duplicate_billing": 25, "excessive_utilization": 20, "upcoding": 20, "unbundling": 20,
        "phantom_services": 30, "impossible_timing": 30, "referral_concentration": 15,
        "shared_ownership": 20, "previous_investigation": 25,
    })
    # Weighted points are mapped to 0-100 with a saturating curve:
    #   rule_risk = 100 * (1 - exp(-points / saturation))
    # With saturation=45: one fully-triggered 25-pt rule -> 43, two -> 67, three -> 81.
    # Diminishing returns stop a single rule from dominating, while several independent
    # rules push risk high.
    saturation: float = 45.0
    duplicate_amount_tolerance: float = 0.02
    utilization_ratio_trigger: float = 2.5
    upcoding_min_em_claims: int = 15
    upcoding_share_gap: float = 0.22
    upcoding_min_z: float = 3.0
    unbundling_min_events: int = 3
    phantom_lookback_days: int = 180
    phantom_min_claims: int = 3
    phantom_min_share: float = 0.08
    max_daily_minutes: int = 600            # > 10 billed provider-hours in one day
    max_same_day_km: float = 250.0          # in-person services this far apart on one day
    referral_min_count: int = 20
    referral_share_trigger: float = 0.60
    ownership_min_referrals: int = 10
    ownership_min_share: float = 0.40
    # Rule 9 (previous investigation) feeds the HISTORICAL risk component rather than the
    # rule component, so the same history is not counted twice in the final score.
    history_in_rule_score: bool = False
    # Admin-defined rules (see CustomRule). They add to the same weighted points as the built-in rules.
    custom_rules: list[CustomRule] = field(default_factory=list)


@dataclass
class CustomRule:
    """An admin-defined, claim-level rule.

    A claim matches when it satisfies every condition. A provider triggers the rule when at least `min_claims` of its
    claims match and they are at least `min_share` of its claims. Matching claims of triggering providers are flagged
    (full claim amount at risk). The hit adds `weight * score` points, exactly like a built-in rule.
    """
    key: str
    name: str
    description: str
    conditions: list[dict]            # [{"field": ..., "op": ..., "value": ...}], combined with AND
    weight: float
    min_claims: int = 3
    min_share: float = 0.0


# Claim fields a custom rule can test (all present on AnalysisContext.active_claims) and the operators per type.
CUSTOM_RULE_FIELDS = {
    "claim_amount": {"label": "Claim amount ($)", "type": "number"},
    "quantity": {"label": "Units billed", "type": "number"},
    "procedure_code": {"label": "Procedure code", "type": "text"},
    "diagnosis_code": {"label": "Diagnosis code", "type": "text"},
    "place_of_service": {"label": "Place of service", "type": "text"},
    "specialty": {"label": "Provider specialty", "type": "text"},
    "facility_id": {"label": "Facility ID", "type": "text"},
}
CUSTOM_RULE_OPS = {"number": [">", ">=", "<", "<=", "=", "!="], "text": ["=", "!=", "in", "starts_with"]}


def validate_custom_conditions(conditions: list[dict]) -> list[str]:
    """Problems with a custom rule's conditions (empty list = valid)."""
    errors = []
    if not conditions:
        return ["Add at least one condition."]
    if len(conditions) > 5:
        errors.append("Use at most 5 conditions.")
    for i, c in enumerate(conditions, 1):
        spec = CUSTOM_RULE_FIELDS.get(c.get("field"))
        if spec is None:
            errors.append(f"Condition {i}: unknown field '{c.get('field')}'.")
            continue
        if c.get("op") not in CUSTOM_RULE_OPS[spec["type"]]:
            errors.append(f"Condition {i}: operator '{c.get('op')}' is not valid for {spec['label'].lower()}.")
            continue
        value = str(c.get("value", "")).strip()
        if not value:
            errors.append(f"Condition {i}: enter a value.")
        elif spec["type"] == "number":
            try:
                float(value)
            except ValueError:
                errors.append(f"Condition {i}: '{value}' is not a number.")
    return errors


def describe_conditions(conditions: list[dict]) -> str:
    parts = []
    for c in conditions:
        label = CUSTOM_RULE_FIELDS.get(c["field"], {}).get("label", c["field"]).lower()
        op = {"in": "is one of", "starts_with": "starts with"}.get(c["op"], c["op"])
        parts.append(f"{label} {op} {c['value']}")
    return " and ".join(parts)


def custom_rule_mask(claims: pd.DataFrame, conditions: list[dict]) -> pd.Series:
    """Boolean mask of claims matching all conditions."""
    mask = pd.Series(True, index=claims.index)
    for c in conditions:
        col, op, raw = claims[c["field"]], c["op"], str(c["value"]).strip()
        if CUSTOM_RULE_FIELDS[c["field"]]["type"] == "number":
            x, v = pd.to_numeric(col, errors="coerce"), float(raw)
            m = {">": x > v, ">=": x >= v, "<": x < v, "<=": x <= v, "=": x == v, "!=": x != v}[op]
        else:
            x = col.fillna("").astype(str).str.strip().str.upper()
            v = raw.upper()
            if op == "in":
                m = x.isin([p.strip() for p in v.split(",") if p.strip()])
            elif op == "starts_with":
                m = x.str.startswith(v)
            else:
                m = (x == v) if op == "=" else (x != v)
        mask &= m.fillna(False).astype(bool)
    return mask


@dataclass
class RuleHit:
    rule: str
    provider_id: str
    triggered: bool
    score: float                      # 0-1 strength of the signal
    explanation: str
    metrics: dict = field(default_factory=dict)
    source_table: str = "claims"
    source_ids: list[str] = field(default_factory=list)
    source_fields: list[str] = field(default_factory=list)
    first_date: pd.Timestamp | None = None


@dataclass
class RuleResults:
    hits: list[RuleHit]
    claim_flags: pd.DataFrame          # claim_id, provider_id, rule, detail, amount_at_risk, service_date
    rule_risk: pd.Series               # provider_id -> 0-100
    historical_risk: pd.Series         # provider_id -> 0-100
    config: RuleConfig

    def hits_for(self, pid: str) -> list[RuleHit]:
        return [h for h in self.hits if h.provider_id == pid]


def _ids(s: pd.Series, cap: int = 200) -> list[str]:
    return [str(x) for x in list(s.dropna().unique())[:cap]]


def _peer_median(series: pd.Series, specialty: pd.Series) -> pd.Series:
    return series.groupby(specialty).transform("median")


# ------------------------------------------------------------------- rules
def rule_duplicate_billing(ctx: AnalysisContext, cfg: RuleConfig):
    c = ctx.active_claims
    key = ["member_id", "provider_id", "procedure_code", "service_date"]
    grp = c.sort_values("submission_date").groupby(key, sort=False)
    c = c.assign(_rank=grp.cumcount(), _first_amt=grp.claim_amount.transform("first"))
    c = c[c._rank > 0]
    dups = c[(c.claim_amount - c._first_amt).abs() <= cfg.duplicate_amount_tolerance * c._first_amt.abs() + 0.01]
    flags = pd.DataFrame({"claim_id": dups.claim_id, "provider_id": dups.provider_id, "rule": "duplicate_billing",
                          "detail": "Same member, provider, procedure and service date as an earlier paid claim "
                                    "(amount within 2%)",
                          "amount_at_risk": dups.claim_amount, "service_date": dups.service_date})
    totals = ctx.active_claims.groupby("provider_id").size()
    hits = []
    for pid, d in dups.groupby("provider_id"):
        n = len(d)
        ratio = n / max(int(totals.get(pid, 1)), 1)
        triggered = n >= 3 or (n >= 2 and ratio >= 0.03)
        score = float(min(1.0, 0.35 + ratio / 0.12)) if triggered else float(min(0.3, ratio * 5))
        hits.append(RuleHit("duplicate_billing", pid, triggered, round(score, 3),
                            f"{n} potential duplicate claim(s) ({ratio:.1%} of the provider's claims) totalling "
                            f"${d.claim_amount.sum():,.0f}.",
                            {"duplicate_claims": n, "duplicate_ratio": round(ratio, 4),
                             "duplicate_amount": round(float(d.claim_amount.sum()), 2)},
                            "claims", _ids(d.claim_id),
                            ["member_id", "provider_id", "procedure_code", "service_date", "claim_amount"],
                            d.submission_date.min()))
    return hits, flags


def rule_excessive_utilization(ctx: AnalysisContext, cfg: RuleConfig):
    c = ctx.active_claims
    p = c.groupby("provider_id").agg(claims=("claim_id", "size"), members=("member_id", "nunique"),
                                     units=("quantity", "sum"), billed=("claim_amount", "sum"),
                                     specialty=("specialty", "first"))
    p["peer_claims"] = _peer_median(p.claims, p.specialty)
    p["peer_units_pm"] = _peer_median(p.units / p.members, p.specialty)
    p["ratio"] = p.claims / p.peer_claims.clip(lower=1)
    p["units_pm_ratio"] = (p.units / p.members) / p.peer_units_pm.clip(lower=0.1)
    hits, flag_rows = [], []
    for pid, r in p.iterrows():
        ratio = float(max(r.ratio, r.units_pm_ratio))
        if ratio < 1.5:
            continue
        triggered = ratio >= cfg.utilization_ratio_trigger
        score = float(np.clip((ratio - 1.5) / (cfg.utilization_ratio_trigger * 2 - 1.5), 0, 1))
        hits.append(RuleHit("excessive_utilization", pid, triggered, round(score, 3),
                            f"Billed {int(r.claims)} claims vs a specialty peer median of {r.peer_claims:.0f} "
                            f"({r.ratio:.1f}x); {r.units / r.members:.1f} units per member vs peer "
                            f"{r.peer_units_pm:.1f} ({r.units_pm_ratio:.1f}x).",
                            {"claim_volume": int(r.claims), "peer_median_volume": float(r.peer_claims),
                             "volume_ratio": round(float(r.ratio), 2), "units_per_member_ratio":
                             round(float(r.units_pm_ratio), 2), "specialty": r.specialty},
                            "claims", [], ["provider_id", "specialty", "claim_id", "quantity", "member_id"]))
        if triggered:
            # Exposure: the share of billing above the specialty norm
            excess_frac = max(0.0, 1 - 1 / ratio)
            pc = c[c.provider_id == pid]
            hits[-1].source_ids = _ids(pc.sort_values("claim_amount", ascending=False).claim_id, 50)
            hits[-1].first_date = pc.service_date.min()
            flag_rows.append(pd.DataFrame({"claim_id": pc.claim_id, "provider_id": pid,
                                           "rule": "excessive_utilization",
                                           "detail": f"Provider volume {ratio:.1f}x specialty peers",
                                           "amount_at_risk": pc.claim_amount * excess_frac,
                                           "service_date": pc.service_date}))
    flags = pd.concat(flag_rows) if flag_rows else pd.DataFrame()
    return hits, flags


def rule_upcoding(ctx: AnalysisContext, cfg: RuleConfig):
    c = ctx.active_claims
    em = c[c.procedure_code.isin(EM_LEVELS)]
    if em.empty:
        return [], pd.DataFrame()
    p = em.groupby("provider_id").agg(n=("claim_id", "size"), specialty=("specialty", "first"),
                                      high=("procedure_code", lambda s: s.isin(HIGH_EM_LEVELS).sum()))
    p = p[p.n >= 5]
    p["share"] = p.high / p.n
    # Peer share is pooled over the specialty (robust to the outliers being tested)
    peer = p.groupby("specialty").apply(lambda g: g.high.sum() / g.n.sum()).rename("peer_share")
    med = p.groupby("specialty").share.median().rename("peer_median")
    p = p.join(peer, on="specialty").join(med, on="specialty")
    base = p[["peer_share", "peer_median"]].min(axis=1)
    p["z"] = (p.share - base) / np.sqrt(base * (1 - base) / p.n)
    hits, flags = [], []
    level_cost = {c_: PROCEDURES[c_].base_cost for c_ in EM_LEVELS}
    for pid, r in p.iterrows():
        gap = r.share - r.peer_median
        if gap < 0.08:
            continue
        triggered = r.n >= cfg.upcoding_min_em_claims and gap >= cfg.upcoding_share_gap and r.z >= cfg.upcoding_min_z
        score = float(np.clip((gap - 0.08) / 0.45, 0, 1)) * (1.0 if r.n >= cfg.upcoding_min_em_claims else 0.5)
        pc = em[(em.provider_id == pid) & em.procedure_code.isin(HIGH_EM_LEVELS)]
        hits.append(RuleHit("upcoding", pid, bool(triggered), round(score, 3),
                            f"{r.share:.0%} of office visits billed at level 4-5 vs {r.peer_median:.0%} for "
                            f"{r.specialty} peers ({int(r.n)} visits, z={r.z:.1f}).",
                            {"high_level_share": round(float(r.share), 3), "peer_share": round(float(r.peer_median), 3),
                             "em_claims": int(r.n), "z_score": round(float(r.z), 2)},
                            "claims", _ids(pc.claim_id), ["procedure_code", "provider_id", "specialty"],
                            pc.service_date.min()))
        if triggered:
            # Exposure: difference between billed high level and a level-3 equivalent, scaled by the
            # excess share (only the portion above the peer rate is plausibly inflated)
            excess = max(gap / max(r.share, 1e-6), 0)
            flags.append(pd.DataFrame({"claim_id": pc.claim_id, "provider_id": pid, "rule": "upcoding",
                                       "detail": f"High-complexity visit; provider level 4-5 share {r.share:.0%} "
                                                 f"vs peers {r.peer_median:.0%}",
                                       "amount_at_risk": (pc.claim_amount - level_cost["EM103"]).clip(lower=0) * excess,
                                       "service_date": pc.service_date}))
    return hits, (pd.concat(flags) if flags else pd.DataFrame())


def rule_unbundling(ctx: AnalysisContext, cfg: RuleConfig):
    c = ctx.active_claims
    comp_to_bundle = {comp: b for b, comps in BUNDLES.items() for comp in comps}
    cc = c[c.procedure_code.isin(comp_to_bundle) | c.procedure_code.isin(BUNDLES)].copy()
    if cc.empty:
        return [], pd.DataFrame()
    cc["bundle"] = cc.procedure_code.map(lambda x: comp_to_bundle.get(x, x))
    hits, flags = [], []
    rows = []
    for (pid, mid, d, b), g in cc.groupby(["provider_id", "member_id", "service_date", "bundle"]):
        comps = g[g.procedure_code != b]
        if comps.procedure_code.nunique() >= 2 and not (g.procedure_code == b).any():
            excess = comps.claim_amount.sum() - PROCEDURES[b].base_cost
            rows.append((pid, comps, excess, d, b))
    by_p: dict[str, list] = {}
    for r in rows:
        by_p.setdefault(r[0], []).append(r)
    for pid, events in by_p.items():
        n = len(events)
        ids = pd.concat([e[1].claim_id for e in events])
        triggered = n >= cfg.unbundling_min_events
        excess = sum(max(e[2], 0) for e in events)
        hits.append(RuleHit("unbundling", pid, triggered, round(float(min(1, 0.3 + n / 20)), 3),
                            f"{n} service date(s) where 2+ component tests of a panel were billed separately "
                            f"instead of the panel code; ${excess:,.0f} billed above panel rates.",
                            {"unbundled_events": n, "excess_amount": round(float(excess), 2),
                             "bundles": sorted({e[4] for e in events})},
                            "claims", _ids(ids), ["procedure_code", "member_id", "service_date"],
                            min(e[3] for e in events)))
        for e in events:
            share = max(e[2], 0) / max(e[1].claim_amount.sum(), 1)
            flags.append(pd.DataFrame({"claim_id": e[1].claim_id, "provider_id": pid, "rule": "unbundling",
                                       "detail": f"Component of {e[4]} billed separately",
                                       "amount_at_risk": e[1].claim_amount * share, "service_date": e[3]}))
    return hits, (pd.concat(flags) if flags else pd.DataFrame())


def rule_phantom_services(ctx: AnalysisContext, cfg: RuleConfig):
    c = ctx.active_claims
    m_enroll = dict(zip(ctx.members.member_id, ctx.members.enrollment_date))
    c = c.assign(_enroll=c.member_id.map(m_enroll))
    pre_enroll = c._enroll.notna() & (c.service_date < c._enroll)
    ordered = c[c.specialty.isin(ORDERED_SERVICE_SPECIALTIES)]
    ref = ctx.referrals
    unsupported = pd.Series(False, index=c.index)
    if len(ordered):
        # A supporting order = referral for this member to this provider, dated on/before service
        # and within the lookback window.
        m = ordered[["claim_id", "member_id", "provider_id", "service_date"]].reset_index().merge(
            ref[["member_id", "receiving_provider_id", "referral_date"]],
            left_on=["member_id", "provider_id"], right_on=["member_id", "receiving_provider_id"], how="left")
        ok = (m.referral_date <= m.service_date) & (
            (m.service_date - m.referral_date).dt.days <= cfg.phantom_lookback_days)
        supported = m.assign(ok=ok).groupby("index").ok.any()
        unsupported.loc[supported.index] = ~supported
    reason = np.where(pre_enroll, "Service date precedes member enrollment",
                      "No supporting order/referral found for billed service")
    bad = c[pre_enroll | unsupported].assign(reason=reason[(pre_enroll | unsupported).values])
    flags = pd.DataFrame({"claim_id": bad.claim_id, "provider_id": bad.provider_id, "rule": "phantom_services",
                          "detail": "Insufficient supporting evidence for billed service: " + bad.reason,
                          "amount_at_risk": bad.claim_amount, "service_date": bad.service_date})
    totals = c.groupby("provider_id").size()
    hits = []
    for pid, d in bad.groupby("provider_id"):
        n, share = len(d), len(d) / max(int(totals.get(pid, 1)), 1)
        n_pre = int((d.reason == "Service date precedes member enrollment").sum())
        triggered = n >= cfg.phantom_min_claims and (share >= cfg.phantom_min_share or n_pre >= 2)
        hits.append(RuleHit("phantom_services", pid, bool(triggered),
                            round(float(min(1, 0.3 + share * 2 + n_pre * 0.05)), 3),
                            f"Insufficient supporting evidence for {n} billed service(s) ({share:.0%} of claims): "
                            f"{n - n_pre} without a matching order/referral, {n_pre} dated before the member's "
                            f"enrollment. Records review needed to confirm services were rendered.",
                            {"unsupported_claims": n, "unsupported_share": round(share, 3),
                             "pre_enrollment_claims": n_pre, "amount": round(float(d.claim_amount.sum()), 2)},
                            "claims", _ids(d.claim_id),
                            ["referral_provider_id", "service_date", "members.enrollment_date",
                             "referrals.referral_date"], d.service_date.min()))
    return hits, flags


def rule_impossible_timing(ctx: AnalysisContext, cfg: RuleConfig):
    c = ctx.active_claims
    hits, flags = [], []
    # (a) More billed provider-time in a day than is plausible
    day = c[c.minutes > 0].groupby(["provider_id", "service_date"]).agg(minutes=("minutes", "sum"),
                                                                         ids=("claim_id", list))
    over = day[day.minutes > cfg.max_daily_minutes].reset_index()
    # (b) Same member, in-person services far apart on the same day
    ip = c[c.in_person & c.x_km.notna()]
    far_rows = []
    for (mid, d), g in ip.groupby(["member_id", "service_date"]):
        if len(g) < 2 or g.service_location.nunique() < 2:
            continue
        pts = g[["x_km", "y_km"]].to_numpy()
        dist = np.sqrt(((pts[:, None, :] - pts[None, :, :]) ** 2).sum(-1))
        if dist.max() > cfg.max_same_day_km:
            i, j = np.unravel_index(dist.argmax(), dist.shape)
            far_rows.append({"member_id": mid, "service_date": d, "km": float(dist.max()),
                             "claims": g.iloc[[i, j]]})
    pids = set(over.provider_id) | {pid for r in far_rows for pid in r["claims"].provider_id}
    for pid in pids:
        o = over[over.provider_id == pid]
        fr = [r for r in far_rows if pid in set(r["claims"].provider_id)]
        ids = [i for l in o.ids for i in l] + [i for r in fr for i in r["claims"].claim_id]
        parts = []
        if len(o):
            parts.append(f"{len(o)} day(s) with more than {cfg.max_daily_minutes // 60} hours of billed provider "
                         f"time (max {o.minutes.max() / 60:.1f} h)")
        if fr:
            parts.append(f"{len(fr)} member-day(s) with in-person services more than {cfg.max_same_day_km:.0f} km "
                         f"apart (max {max(r['km'] for r in fr):.0f} km)")
        n_events = len(o) + len(fr)
        triggered = len(o) >= 2 or len(fr) >= 2 or (len(o) >= 1 and o.minutes.max() > 1.5 * cfg.max_daily_minutes)
        first = min([d for d in o.service_date] + [r["service_date"] for r in fr])
        hits.append(RuleHit("impossible_timing", pid, bool(triggered),
                            round(float(min(1, 0.35 + n_events / 12)), 3),
                            "; ".join(parts) + ".",
                            {"overbooked_days": int(len(o)), "max_daily_hours": round(float(o.minutes.max() / 60), 1)
                             if len(o) else 0, "far_apart_member_days": len(fr)},
                            "claims", [str(i) for i in ids[:200]],
                            ["service_date", "procedure_code", "quantity", "facility_id", "locations.x_km/y_km"],
                            first))
        # Exposure: time beyond the daily cap on overbooked days, and the second claim of far pairs
        for r in o.itertuples():
            day_claims = c[c.claim_id.isin(r.ids)]
            frac = max(0.0, 1 - cfg.max_daily_minutes / r.minutes)
            flags.append(pd.DataFrame({"claim_id": day_claims.claim_id, "provider_id": pid, "rule": "impossible_timing",
                                       "detail": f"{r.minutes / 60:.1f} billed provider-hours on one day",
                                       "amount_at_risk": day_claims.claim_amount * frac,
                                       "service_date": r.service_date}))
        for r in fr:
            cl = r["claims"][r["claims"].provider_id == pid]
            flags.append(pd.DataFrame({"claim_id": cl.claim_id, "provider_id": pid, "rule": "impossible_timing",
                                       "detail": f"Same member billed {r['km']:.0f} km apart on the same day",
                                       "amount_at_risk": cl.claim_amount * 0.5, "service_date": r["service_date"]}))
    return hits, (pd.concat(flags) if flags else pd.DataFrame())


def rule_referral_concentration(ctx: AnalysisContext, cfg: RuleConfig):
    r = ctx.referrals
    if r.empty:
        return [], pd.DataFrame()
    pair = r.groupby(["referring_provider_id", "receiving_provider_id"]).referral_id.agg(["size", list])
    hits = []
    out_tot = r.groupby("referring_provider_id").size()
    for src, g in pair.groupby(level=0):
        tot = int(out_tot[src])
        top = g["size"].idxmax()[1]
        k = int(g["size"].max())
        share = k / tot
        if tot < cfg.referral_min_count or share < 0.45:
            continue
        triggered = share >= cfg.referral_share_trigger
        hits.append(RuleHit("referral_concentration", src, bool(triggered),
                            round(float(np.clip((share - 0.45) / 0.45, 0, 1)), 3),
                            f"{share:.0%} of {tot} outbound referrals went to a single provider ({top}).",
                            {"direction": "outbound", "total_referrals": tot, "top_receiver": top,
                             "top_share": round(share, 3)}, "referrals",
                            [str(x) for x in g.loc[(src, top), "list"][:200]],
                            ["referring_provider_id", "receiving_provider_id", "referral_date"],
                            r[(r.referring_provider_id == src) & (r.receiving_provider_id == top)].referral_date.min()))
    # Inbound dependence: a receiver whose referrals come overwhelmingly from one source
    in_tot = r.groupby("receiving_provider_id").size()
    for dst, g in pair.groupby(level=1):
        tot = int(in_tot[dst])
        k = int(g["size"].max())
        src = g["size"].idxmax()[0]
        share = k / tot
        if tot < cfg.referral_min_count or share < 0.7:
            continue
        hits.append(RuleHit("referral_concentration", dst, True, round(float(np.clip((share - 0.6) / 0.4, 0, 1)) * 0.8, 3),
                            f"{share:.0%} of {tot} inbound referrals came from a single referrer ({src}).",
                            {"direction": "inbound", "total_referrals": tot, "top_referrer": src,
                             "top_share": round(share, 3)}, "referrals",
                            [str(x) for x in g.loc[(src, dst), "list"][:200]],
                            ["referring_provider_id", "receiving_provider_id"],
                            r[(r.referring_provider_id == src) & (r.receiving_provider_id == dst)].referral_date.min()))
    return hits, pd.DataFrame()


def rule_shared_ownership(ctx: AnalysisContext, cfg: RuleConfig):
    """Referral flows between commonly-owned entities: the referrer owns the facility where the
    receiver works, or both share a (non-independent) ownership group, AND the flow is material."""
    r, rel, prov = ctx.referrals, ctx.relationships, ctx.providers
    if r.empty or prov.empty:
        return [], pd.DataFrame()
    owns = rel[(rel.relationship_type == "OWNS") & (rel.source_type == "PROVIDER")]
    owned_by = owns.groupby("source_id").target_id.apply(set).to_dict()
    p_fac = dict(zip(prov.provider_id, prov.facility_id))
    p_grp = dict(zip(prov.provider_id, prov.ownership_group))
    fac_grp = dict(zip(ctx.facilities.facility_id, ctx.facilities.ownership_group))
    out_tot = r.groupby("referring_provider_id").size()
    pair = r.groupby(["referring_provider_id", "receiving_provider_id"]).referral_id.agg(["size", list])
    hits: dict[str, RuleHit] = {}
    for (src, dst), row in pair.iterrows():
        k = int(row["size"])
        share = k / int(out_tot[src])
        if k < cfg.ownership_min_referrals or share < cfg.ownership_min_share:
            continue
        links = []
        if p_fac.get(dst) in owned_by.get(src, set()):
            links.append(f"{src} owns facility {p_fac[dst]} where {dst} practices")
        g_src, g_dst = p_grp.get(src), p_grp.get(dst)
        if g_src and g_src == g_dst and not str(g_src).startswith("IND-"):
            links.append(f"both affiliated with ownership group {g_src}")
        elif fac_grp.get(p_fac.get(dst)) and fac_grp.get(p_fac.get(dst)) == g_src and not str(g_src).startswith("IND-"):
            links.append(f"{dst}'s facility belongs to {src}'s ownership group {g_src}")
        if not links:
            continue
        expl = (f"{k} referrals ({share:.0%} of {src}'s referrals) flow from {src} to {dst}, and "
                + "; ".join(links) + ".")
        for pid, role in [(src, "referrer"), (dst, "receiver")]:
            score = float(np.clip(0.5 + share * 0.5, 0, 1))
            if pid not in hits or hits[pid].score < score:
                hits[pid] = RuleHit("shared_ownership", pid, True, round(score, 3), expl,
                                    {"role": role, "counterparty": dst if role == "referrer" else src,
                                     "referrals": k, "share": round(share, 3), "links": links},
                                    "relationships", [str(x) for x in row["list"][:100]],
                                    ["relationships.OWNS", "providers.ownership_group", "referrals"],
                                    r[(r.referring_provider_id == src) & (r.receiving_provider_id == dst)
                                      ].referral_date.min())
    return list(hits.values()), pd.DataFrame()


OUTCOME_WEIGHT = {"substantiated": 1.0, "potential fwa": 0.85, "referred for further investigation": 0.7,
                  "education letter issued": 0.5, "insufficient evidence": 0.3, "no issue identified": 0.05,
                  "unsubstantiated": 0.05}


def rule_previous_investigation(ctx: AnalysisContext, cfg: RuleConfig):
    inv = ctx.investigations
    hits = []
    for pid, g in inv.dropna(subset=["provider_id"]).groupby("provider_id"):
        w = [OUTCOME_WEIGHT.get(str(o).strip().lower(), 0.4) for o in g.outcome]
        best = max(w)
        # recency decay: half weight after ~2 years
        age_days = (ctx.as_of - g.opened_date.max()).days if g.opened_date.notna().any() else 730
        score = best * float(0.5 ** (max(age_days, 0) / 730))
        triggered = best >= 0.3
        hits.append(RuleHit("previous_investigation", pid, bool(triggered), round(score, 3),
                            f"{len(g)} prior investigation(s); most significant outcome: "
                            f"{g.outcome.iloc[int(np.argmax(w))]} (opened {g.opened_date.max():%Y-%m-%d}). "
                            "Prior outcomes are context only and may reflect historical bias.",
                            {"investigations": len(g), "outcomes": [str(x) for x in g.outcome],
                             "max_outcome_weight": best}, "investigations",
                            _ids(g.investigation_id), ["investigations.outcome", "investigations.opened_date"],
                            g.opened_date.min()))
    return hits, pd.DataFrame()


RULES = [rule_duplicate_billing, rule_excessive_utilization, rule_upcoding, rule_unbundling,
         rule_phantom_services, rule_impossible_timing, rule_referral_concentration, rule_shared_ownership,
         rule_previous_investigation]

RULE_LABELS = {
    "duplicate_billing": "Duplicate billing", "excessive_utilization": "Excessive utilization",
    "upcoding": "Upcoding", "unbundling": "Unbundling", "phantom_services": "Unsupported (phantom) services",
    "impossible_timing": "Impossible timing", "referral_concentration": "Referral concentration",
    "shared_ownership": "Shared ownership", "previous_investigation": "Previous investigation",
}
BUILT_IN_RULES = frozenset(RULE_LABELS)   # keys custom rules may never reuse


def rule_custom(ctx: AnalysisContext, rule: CustomRule):
    """Evaluate one admin-defined rule. Only providers meeting the trigger threshold produce a hit and flags."""
    c = ctx.active_claims
    matched = c[custom_rule_mask(c, rule.conditions)]
    totals = c.groupby("provider_id").size()
    cond = describe_conditions(rule.conditions)
    hits, flagged = [], []
    for pid, d in matched.groupby("provider_id"):
        n = len(d)
        share = n / max(int(totals.get(pid, 1)), 1)
        if n < rule.min_claims or share < rule.min_share:
            continue
        # 0.5 at the threshold, rising to 1.0 at three times the minimum number of matching claims
        score = float(max(0.5, min(1.0, n / (3 * max(rule.min_claims, 1)))))
        hits.append(RuleHit(rule.key, pid, True, round(score, 3),
                            f"{n} claim(s) ({share:.1%} of the provider's claims) match custom rule "
                            f"“{rule.name}” ({cond}), totalling ${d.claim_amount.sum():,.0f}.",
                            {"matching_claims": n, "matching_share": round(share, 4),
                             "matching_amount": round(float(d.claim_amount.sum()), 2),
                             "threshold_claims": rule.min_claims, "threshold_share": rule.min_share,
                             "custom_rule": True},
                            "claims", _ids(d.claim_id),
                            sorted({x["field"] for x in rule.conditions} | {"claim_amount"}),
                            d.service_date.min()))
        flagged.append(d)
    if not flagged:
        return hits, pd.DataFrame()
    d = pd.concat(flagged)
    flags = pd.DataFrame({"claim_id": d.claim_id, "provider_id": d.provider_id, "rule": rule.key,
                          "detail": f"Matches custom rule “{rule.name}”: {cond}",
                          "amount_at_risk": d.claim_amount, "service_date": d.service_date})
    return hits, flags


def run_rules(ctx: AnalysisContext, cfg: RuleConfig | None = None) -> RuleResults:
    cfg = cfg or RuleConfig()
    hits: list[RuleHit] = []
    flags = []
    for rule in RULES:
        h, f = rule(ctx, cfg)
        hits += h
        if f is not None and len(f):
            flags.append(f)
    weights = dict(cfg.weights)
    for cr in cfg.custom_rules:
        if cr.key in BUILT_IN_RULES or cr.key in cfg.weights:
            continue   # never let a custom rule shadow a built-in rule
        RULE_LABELS[cr.key] = cr.name   # display label for evidence, timelines and category charts
        weights[cr.key] = cr.weight
        h, f = rule_custom(ctx, cr)
        hits += h
        if f is not None and len(f):
            flags.append(f)
    flag_df = pd.concat(flags, ignore_index=True) if flags else pd.DataFrame(
        columns=["claim_id", "provider_id", "rule", "detail", "amount_at_risk", "service_date"])
    flag_df["amount_at_risk"] = flag_df["amount_at_risk"].astype(float).round(2)

    pids = ctx.providers.provider_id.tolist()
    points = pd.Series(0.0, index=pids)
    hist = pd.Series(0.0, index=pids)
    for h in hits:
        if h.provider_id not in points.index:
            continue
        if h.rule == "previous_investigation":
            hist[h.provider_id] = max(hist[h.provider_id], 100 * h.score)
            if not cfg.history_in_rule_score:
                continue
        # Untriggered (sub-threshold) signals contribute at a quarter weight
        mult = 1.0 if h.triggered else 0.25
        points[h.provider_id] += weights.get(h.rule, 0) * h.score * mult
    rule_risk = (100 * (1 - np.exp(-points / cfg.saturation))).round(1)
    return RuleResults(hits=hits, claim_flags=flag_df, rule_risk=rule_risk, historical_risk=hist.round(1), config=cfg)
