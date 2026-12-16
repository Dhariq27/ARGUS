"""Shared analysis context: typed, enriched copies of the source tables.

Everything downstream (rules, graph, ML, prediction) reads from one
`AnalysisContext` so they all see identical data.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ml.catalog import PROCEDURES

DATE_COLS = {
    "claims": ["service_date", "submission_date"],
    "members": ["enrollment_date"],
    "referrals": ["referral_date"],
    "relationships": ["start_date"],
    "investigations": ["opened_date"],
}
EMPTY_COLUMNS = {
    "claims": ["claim_id", "member_id", "provider_id", "facility_id", "service_date", "submission_date",
               "procedure_code", "diagnosis_code", "claim_amount", "quantity", "place_of_service",
               "referral_provider_id", "status"],
    "providers": ["provider_id", "name", "specialty", "location", "facility_id", "ownership_group",
                  "years_experience"],
    "members": ["member_id", "age", "gender", "location", "enrollment_date"],
    "facilities": ["facility_id", "name", "facility_type", "location", "ownership_group"],
    "referrals": ["referral_id", "member_id", "referring_provider_id", "receiving_provider_id", "referral_date"],
    "relationships": ["relationship_id", "source_id", "source_type", "target_id", "target_type",
                      "relationship_type", "start_date"],
    "investigations": ["investigation_id", "case_id", "provider_id", "claim_id", "opened_date", "status",
                       "outcome", "severity", "investigator_notes"],
    "locations": ["location_id", "name", "x_km", "y_km"],
}


@dataclass
class AnalysisContext:
    claims: pd.DataFrame
    providers: pd.DataFrame
    members: pd.DataFrame
    facilities: pd.DataFrame
    referrals: pd.DataFrame
    relationships: pd.DataFrame
    investigations: pd.DataFrame
    locations: pd.DataFrame
    as_of: pd.Timestamp
    data_completeness: dict[str, float] = field(default_factory=dict)

    @property
    def active_claims(self) -> pd.DataFrame:
        """Claims that represent billed services (denied claims are excluded from most rules)."""
        return self.claims[self.claims.status != "DENIED"]

    def provider_name(self, pid: str) -> str:
        row = self.providers_idx.get(pid)
        return row["name"] if row is not None else pid

    @property
    def providers_idx(self) -> dict:
        if not hasattr(self, "_pidx"):
            self._pidx = {r["provider_id"]: r for r in self.providers.to_dict("records")}
        return self._pidx


def build_context(tables: dict[str, pd.DataFrame], as_of: str | pd.Timestamp | None = None) -> AnalysisContext:
    t = {}
    for name, cols in EMPTY_COLUMNS.items():
        df = tables.get(name)
        df = pd.DataFrame(columns=cols) if df is None else df.copy()
        for c in cols:
            if c not in df.columns:
                df[c] = None
        for c in DATE_COLS.get(name, []):
            df[c] = pd.to_datetime(df[c], errors="coerce")
        t[name] = df

    claims = t["claims"]
    if claims.empty:
        raise ValueError("Dataset contains no claims; nothing to analyze.")
    claims["claim_amount"] = pd.to_numeric(claims["claim_amount"], errors="coerce").fillna(0.0)
    claims["quantity"] = pd.to_numeric(claims["quantity"], errors="coerce").fillna(1).astype(int)
    claims["status"] = claims["status"].fillna("PAID").astype(str).str.upper()
    for c in ["claim_id", "member_id", "provider_id", "facility_id", "procedure_code", "referral_provider_id"]:
        claims[c] = claims[c].astype("object").where(claims[c].notna(), None)

    prov = t["providers"]
    claims = claims.merge(prov[["provider_id", "specialty"]], on="provider_id", how="left")
    claims["specialty"] = claims["specialty"].fillna("Unknown")
    # Catalog enrichment (unknown codes get neutral defaults)
    claims["category"] = claims.procedure_code.map(lambda c: PROCEDURES[c].category if c in PROCEDURES else "other")
    claims["base_cost"] = claims.procedure_code.map(lambda c: PROCEDURES[c].base_cost if c in PROCEDURES else np.nan)
    claims["minutes"] = claims.procedure_code.map(lambda c: PROCEDURES[c].minutes if c in PROCEDURES else 0) \
        * claims["quantity"]
    claims["in_person"] = claims.procedure_code.map(lambda c: PROCEDURES[c].in_person if c in PROCEDURES else False)
    # Service location = facility location (fallback: provider location)
    fac_loc = dict(zip(t["facilities"].facility_id, t["facilities"].location))
    prov_loc = dict(zip(prov.provider_id, prov.location))
    claims["service_location"] = [fac_loc.get(f) or prov_loc.get(p) for f, p in zip(claims.facility_id,
                                                                                   claims.provider_id)]
    locs = t["locations"]
    if len(locs):
        xy = {r.location_id: (float(r.x_km), float(r.y_km)) for r in locs.itertuples()}
        claims["x_km"] = claims.service_location.map(lambda l: xy.get(l, (np.nan, np.nan))[0])
        claims["y_km"] = claims.service_location.map(lambda l: xy.get(l, (np.nan, np.nan))[1])
    else:
        claims["x_km"] = np.nan
        claims["y_km"] = np.nan

    as_of_ts = pd.Timestamp(as_of) if as_of is not None else claims.service_date.max()
    key = ["member_id", "provider_id", "service_date", "procedure_code", "claim_amount"]
    completeness = {
        "claims_key_fields": float(claims[key].notna().all(axis=1).mean()),
        "claims_known_provider": float(claims.provider_id.isin(prov.provider_id).mean()),
        "has_referrals": float(len(t["referrals"]) > 0),
        "has_relationships": float(len(t["relationships"]) > 0),
        "has_investigations": float(len(t["investigations"]) > 0),
        "has_locations": float(len(locs) > 0),
    }
    completeness["overall"] = float(np.mean(list(completeness.values())))
    return AnalysisContext(claims=claims.reset_index(drop=True), providers=prov, members=t["members"],
                           facilities=t["facilities"], referrals=t["referrals"],
                           relationships=t["relationships"], investigations=t["investigations"],
                           locations=locs, as_of=as_of_ts, data_completeness=completeness)
