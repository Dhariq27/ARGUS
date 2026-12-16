"""Load validated tables into the database and read them back for analysis."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from sqlalchemy import delete
from sqlalchemy.engine import Engine

from app.models import tables as T
from app.services.validation import SCHEMAS, validate_all

SOURCE_MODELS = {
    "claims": T.Claim, "providers": T.Provider, "members": T.Member, "facilities": T.Facility,
    "referrals": T.Referral, "relationships": T.RelationshipRecord, "investigations": T.Investigation,
    "locations": T.Location,
}
GT_FILES = {"ground_truth_providers": T.GroundTruthProvider, "ground_truth_claims": T.GroundTruthClaim}
# Tables rebuilt by every analysis run
ANALYSIS_MODELS = [T.Evidence, T.CaseTimeline, T.InvestigationBrief, T.Case, T.ProviderScore, T.ClaimFlag,
                   T.Network]


def read_csv_dir(path: str | Path) -> dict[str, pd.DataFrame]:
    path = Path(path)
    out = {}
    for name in list(SCHEMAS) + list(GT_FILES):
        f = path / f"{name}.csv"
        if f.exists():
            out[name] = pd.read_csv(f, dtype=str, keep_default_na=True)
    return out


def _bulk_insert(engine: Engine, model, df: pd.DataFrame) -> None:
    if df is None or len(df) == 0:
        return
    cols = [c.name for c in model.__table__.columns]
    df = df[[c for c in df.columns if c in cols]]
    records = df.astype(object).where(pd.notna(df), None).to_dict("records")
    with engine.begin() as conn:
        for i in range(0, len(records), 2000):
            conn.execute(model.__table__.insert(), records[i:i + 2000])


def clear_analysis(engine: Engine) -> None:
    with engine.begin() as conn:
        for m in ANALYSIS_MODELS:
            conn.execute(delete(m))


def load_into_db(engine: Engine, raw: dict[str, pd.DataFrame]) -> dict:
    """Validate and (re)load source tables. Previous analysis output is cleared because it
    no longer corresponds to the data. Audit logs are preserved."""
    report, clean = validate_all({k: raw.get(k) for k in SCHEMAS})
    if not report["can_analyze"]:
        return report
    clear_analysis(engine)
    with engine.begin() as conn:
        for m in list(SOURCE_MODELS.values()) + list(GT_FILES.values()):
            conn.execute(delete(m))
    for name, model in SOURCE_MODELS.items():
        if name in clean:
            _bulk_insert(engine, model, clean[name])
    # Ground truth (synthetic benchmark only) - evaluation use only, never a detection input
    gtp = raw.get("ground_truth_providers")
    if gtp is not None:
        g = gtp.copy()
        g["suspicious_label"] = pd.to_numeric(g["suspicious_label"]).astype(int)
        g["borderline"] = g["borderline"].astype(str).str.lower().eq("true")
        _bulk_insert(engine, T.GroundTruthProvider, g)
    gtc = raw.get("ground_truth_claims")
    if gtc is not None:
        _bulk_insert(engine, T.GroundTruthClaim, gtc)
    report["loaded"] = {k: int(len(v)) for k, v in clean.items()}
    report["ground_truth_loaded"] = gtp is not None
    return report


def read_tables(engine: Engine) -> dict[str, pd.DataFrame]:
    """Read source tables from the DB into typed DataFrames for the pipeline."""
    out: dict[str, pd.DataFrame] = {}
    with engine.connect() as conn:
        for name, model in SOURCE_MODELS.items():
            df = pd.read_sql_table(model.__tablename__, conn)
            if df.empty:
                df = pd.DataFrame(columns=[c.name for c in model.__table__.columns])
            for c, t in SCHEMAS[name]["columns"].items():
                if c in df.columns and t == "date":
                    df[c] = pd.to_datetime(df[c], errors="coerce")
            out[name] = df
    return out


def read_ground_truth(engine: Engine) -> tuple[pd.DataFrame, pd.DataFrame]:
    with engine.connect() as conn:
        return (pd.read_sql_table("ground_truth_providers", conn),
                pd.read_sql_table("ground_truth_claims", conn))
