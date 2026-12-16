import pandas as pd

from app.services.validation import validate_all, validate_table


def test_missing_required_columns_is_an_error():
    rep, df = validate_table(pd.DataFrame({"claim_id": ["C1"]}), "claims")
    assert rep.status == "ERROR" and df is None


def test_type_errors_missing_values_and_duplicates_reported():
    raw = pd.DataFrame({
        "claim_id": ["C1", "C1", "C2", "C3"], "member_id": ["M1", "M1", "M2", None],
        "provider_id": ["P1"] * 4, "service_date": ["2026-01-01", "2026-01-01", "not a date", "2026-01-02"],
        "procedure_code": ["EM103"] * 4, "claim_amount": ["100", "100", "abc", "50"],
    })
    rep, df = validate_table(raw, "claims")
    assert rep.status == "WARNING"
    assert rep.duplicate_rows == 1 and rep.type_errors["claim_amount"] == 1
    assert len(df) == 1   # duplicate key, unparseable required values and missing member dropped


def test_can_analyze_requires_claims_and_providers():
    summary, _ = validate_all({"members": pd.DataFrame({"member_id": ["M1"]})})
    assert summary["can_analyze"] is False and summary["data_quality_status"] == "ERROR"
