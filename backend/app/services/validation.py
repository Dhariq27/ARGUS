"""CSV schema + data-quality validation.

Each uploaded table is checked for: required columns, parseable types, missing
values in required fields, duplicate primary keys / duplicate rows, and (across
tables) referential integrity. The result drives the Data Upload screen and
blocks analysis only for errors that would make results meaningless.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import pandas as pd

# table -> (primary key, {column: type}, required-non-null columns)
SCHEMAS: dict[str, dict] = {
    "claims": {
        "pk": "claim_id",
        "columns": {"claim_id": "str", "member_id": "str", "provider_id": "str", "facility_id": "str",
                    "service_date": "date", "submission_date": "date", "procedure_code": "str",
                    "diagnosis_code": "str", "claim_amount": "float", "quantity": "int",
                    "place_of_service": "str", "referral_provider_id": "str", "status": "str"},
        "required": ["claim_id", "member_id", "provider_id", "service_date", "procedure_code", "claim_amount"],
    },
    "providers": {
        "pk": "provider_id",
        "columns": {"provider_id": "str", "name": "str", "specialty": "str", "location": "str",
                    "facility_id": "str", "ownership_group": "str", "years_experience": "int"},
        "required": ["provider_id", "specialty"],
    },
    "members": {
        "pk": "member_id",
        "columns": {"member_id": "str", "age": "int", "gender": "str", "location": "str", "enrollment_date": "date"},
        "required": ["member_id"],
    },
    "facilities": {
        "pk": "facility_id",
        "columns": {"facility_id": "str", "name": "str", "facility_type": "str", "location": "str",
                    "ownership_group": "str"},
        "required": ["facility_id"],
    },
    "referrals": {
        "pk": "referral_id",
        "columns": {"referral_id": "str", "member_id": "str", "referring_provider_id": "str",
                    "receiving_provider_id": "str", "referral_date": "date"},
        "required": ["referral_id", "member_id", "referring_provider_id", "receiving_provider_id", "referral_date"],
    },
    "relationships": {
        "pk": "relationship_id",
        "columns": {"relationship_id": "str", "source_id": "str", "source_type": "str", "target_id": "str",
                    "target_type": "str", "relationship_type": "str", "start_date": "date"},
        "required": ["relationship_id", "source_id", "target_id", "relationship_type"],
    },
    "investigations": {
        "pk": "investigation_id",
        "columns": {"investigation_id": "str", "case_id": "str", "provider_id": "str", "claim_id": "str",
                    "opened_date": "date", "status": "str", "outcome": "str", "severity": "str",
                    "investigator_notes": "str"},
        "required": ["investigation_id"],
    },
    "locations": {
        "pk": "location_id",
        "columns": {"location_id": "str", "name": "str", "x_km": "float", "y_km": "float"},
        "required": ["location_id", "x_km", "y_km"],
        "optional_table": True,
    },
}
REQUIRED_TABLES = ["claims", "providers", "members", "facilities", "referrals", "relationships", "investigations"]


@dataclass
class TableReport:
    table: str
    row_count: int = 0
    columns_detected: list[str] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    extra_columns: list[str] = field(default_factory=list)
    missing_values: dict[str, int] = field(default_factory=dict)
    duplicate_rows: int = 0
    duplicate_keys: int = 0
    type_errors: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status: str = "OK"          # OK | WARNING | ERROR

    def finalize(self) -> TableReport:
        self.status = "ERROR" if self.errors else ("WARNING" if self.warnings else "OK")
        return self

    def to_dict(self) -> dict:
        return asdict(self)


def coerce(df: pd.DataFrame, table: str) -> tuple[pd.DataFrame, dict[str, int]]:
    """Coerce columns to schema types. Returns the coerced frame and per-column counts of
    non-empty values that failed to parse."""
    cols = SCHEMAS[table]["columns"]
    out = df.copy()
    errs: dict[str, int] = {}
    for c, t in cols.items():
        if c not in out.columns:
            continue
        before_null = out[c].isna() | (out[c].astype(str).str.strip() == "")
        if t == "date":
            out[c] = pd.to_datetime(out[c], errors="coerce").dt.date
        elif t == "float":
            out[c] = pd.to_numeric(out[c], errors="coerce")
        elif t == "int":
            out[c] = pd.to_numeric(out[c], errors="coerce").round().astype("Int64")
        else:
            out[c] = out[c].where(~before_null, None)
            out[c] = out[c].map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip())
        after_null = pd.Series(pd.isna(out[c]), index=out.index)
        bad = int((after_null & ~before_null).sum())
        if bad:
            errs[c] = bad
    return out, errs


def validate_table(df: pd.DataFrame | None, table: str) -> tuple[TableReport, pd.DataFrame | None]:
    rep = TableReport(table=table)
    schema = SCHEMAS[table]
    if df is None:
        if not schema.get("optional_table"):
            rep.errors.append("Table not provided")
        else:
            rep.warnings.append("Optional table not provided; travel-distance checks will be skipped")
        return rep.finalize(), None
    rep.row_count = int(len(df))
    rep.columns_detected = [str(c) for c in df.columns]
    rep.missing_columns = [c for c in schema["columns"] if c not in df.columns]
    rep.extra_columns = [c for c in df.columns if c not in schema["columns"]]
    missing_required = [c for c in schema["required"] if c in rep.missing_columns]
    if missing_required:
        rep.errors.append(f"Missing required columns: {', '.join(missing_required)}")
        return rep.finalize(), None
    if rep.missing_columns:
        rep.warnings.append(f"Optional columns missing (filled with nulls): {', '.join(rep.missing_columns)}")
    if rep.row_count == 0:
        rep.errors.append("Table is empty")
        return rep.finalize(), None
    for c in rep.missing_columns:
        df = df.assign(**{c: None})
    rep.duplicate_rows = int(df.duplicated().sum())
    df, type_errs = coerce(df[list(schema["columns"])], table)
    rep.type_errors = type_errs
    for c, n in type_errs.items():
        rep.warnings.append(f"{n} value(s) in '{c}' could not be parsed and were set to null")
    rep.missing_values = {c: int(df[c].isna().sum()) for c in df.columns if int(df[c].isna().sum())}
    req_missing = {c: n for c, n in rep.missing_values.items() if c in schema["required"]}
    if req_missing:
        rep.warnings.append(f"Rows with missing required values dropped: {req_missing}")
        df = df.dropna(subset=list(req_missing))
    pk = schema["pk"]
    rep.duplicate_keys = int(df[pk].duplicated().sum())
    if rep.duplicate_keys:
        rep.warnings.append(f"{rep.duplicate_keys} duplicate {pk} values; keeping first occurrence")
        df = df.drop_duplicates(subset=[pk], keep="first")
    if rep.duplicate_rows:
        rep.warnings.append(f"{rep.duplicate_rows} fully duplicated row(s) detected")
    if table == "claims" and (df["claim_amount"] < 0).any():
        n = int((df["claim_amount"] < 0).sum())
        rep.warnings.append(f"{n} claim(s) with negative amount")
    if len(df) == 0:
        rep.errors.append("No valid rows remain after cleaning")
    return rep.finalize(), df.reset_index(drop=True)


def cross_table_checks(tables: dict[str, pd.DataFrame]) -> list[str]:
    """Referential-integrity warnings. Incomplete relationships do not block analysis;
    they lower data completeness, which in turn lowers evidence strength."""
    warns = []
    c, p, m = tables.get("claims"), tables.get("providers"), tables.get("members")
    if c is not None and p is not None:
        n = int((~c.provider_id.isin(p.provider_id)).sum())
        if n:
            warns.append(f"{n} claim(s) reference unknown provider_id")
    if c is not None and m is not None:
        n = int((~c.member_id.isin(m.member_id)).sum())
        if n:
            warns.append(f"{n} claim(s) reference unknown member_id")
    f = tables.get("facilities")
    if c is not None and f is not None:
        n = int((c.facility_id.notna() & ~c.facility_id.isin(f.facility_id)).sum())
        if n:
            warns.append(f"{n} claim(s) reference unknown facility_id")
    r = tables.get("referrals")
    if r is not None and p is not None:
        n = int((~r.referring_provider_id.isin(p.provider_id) | ~r.receiving_provider_id.isin(p.provider_id)).sum())
        if n:
            warns.append(f"{n} referral(s) reference unknown providers")
    return warns


def validate_all(raw: dict[str, pd.DataFrame | None]) -> tuple[dict, dict[str, pd.DataFrame]]:
    reports, clean = {}, {}
    for t in SCHEMAS:
        rep, df = validate_table(raw.get(t), t)
        reports[t] = rep.to_dict()
        if df is not None:
            clean[t] = df
    cross = cross_table_checks(clean)
    errors = [f"{t}: {e}" for t, r in reports.items() for e in r["errors"]]
    can_analyze = all(t in clean for t in ["claims", "providers"]) and not any(
        reports[t]["status"] == "ERROR" for t in ["claims", "providers"])
    quality = "ERROR" if not can_analyze else ("WARNING" if errors or cross or any(
        r["status"] == "WARNING" for r in reports.values()) else "OK")
    summary = {"tables": reports, "cross_table_warnings": cross, "errors": errors,
               "data_quality_status": quality, "can_analyze": can_analyze}
    return summary, clean
