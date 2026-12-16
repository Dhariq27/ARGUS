"""Rule engine tests on small hand-built datasets (each rule fires on the pattern it targets)."""
import pandas as pd

from ml.features.context import build_context
from ml.rules.engine import RuleConfig, run_rules


def _base():
    providers = pd.DataFrame([
        {"provider_id": "A", "name": "A", "specialty": "Laboratory", "location": "L1", "facility_id": "F1",
         "ownership_group": "IND-A", "years_experience": 5},
        {"provider_id": "B", "name": "B", "specialty": "Family Practice", "location": "L1", "facility_id": "F1",
         "ownership_group": "OG1", "years_experience": 5},
        {"provider_id": "C", "name": "C", "specialty": "Physical Therapy", "location": "L2", "facility_id": "F2",
         "ownership_group": "OG1", "years_experience": 5},
    ])
    members = pd.DataFrame([{"member_id": f"M{i}", "age": 40, "gender": "F", "location": "L1",
                             "enrollment_date": "2020-01-01"} for i in range(30)])
    facilities = pd.DataFrame([{"facility_id": "F1", "name": "F1", "facility_type": "Clinic", "location": "L1",
                                "ownership_group": "OG1"},
                               {"facility_id": "F2", "name": "F2", "facility_type": "Clinic", "location": "L2",
                                "ownership_group": "OG1"}])
    locations = pd.DataFrame([{"location_id": "L1", "name": "One", "x_km": 0, "y_km": 0},
                              {"location_id": "L2", "name": "Two", "x_km": 500, "y_km": 0}])
    return providers, members, facilities, locations


def _claim(i, m, p, d, code, amt, f="F1", ref=None, qty=1, status="PAID"):
    return {"claim_id": f"C{i}", "member_id": m, "provider_id": p, "facility_id": f, "service_date": d,
            "submission_date": d, "procedure_code": code, "diagnosis_code": "I10", "claim_amount": amt,
            "quantity": qty, "place_of_service": "Office", "referral_provider_id": ref, "status": status}


def _ctx(claims, referrals=None, relationships=None, investigations=None):
    p, m, f, loc = _base()
    return build_context({"claims": pd.DataFrame(claims), "providers": p, "members": m, "facilities": f,
                          "locations": loc, "referrals": referrals, "relationships": relationships,
                          "investigations": investigations})


def _hit(res, rule, pid):
    return next((h for h in res.hits if h.rule == rule and h.provider_id == pid), None)


def test_duplicate_billing_detected_and_denied_ignored():
    claims = []
    for i in range(4):
        claims.append(_claim(f"{i}a", f"M{i}", "B", "2026-01-05", "EM103", 120.0))
        claims.append(_claim(f"{i}b", f"M{i}", "B", "2026-01-05", "EM103", 120.5))
    claims.append(_claim("x1", "M9", "B", "2026-01-06", "EM103", 120.0, status="DENIED"))
    claims.append(_claim("x2", "M9", "B", "2026-01-06", "EM103", 120.0))
    res = run_rules(_ctx(claims))
    h = _hit(res, "duplicate_billing", "B")
    assert h and h.triggered and h.metrics["duplicate_claims"] == 4
    assert "Cx2" not in set(res.claim_flags.claim_id)   # denied original is not a paid duplicate


def test_unbundling_detected():
    claims = []
    for i in range(4):
        for j, code in enumerate(["LB201", "LB202", "LB203"]):
            claims.append(_claim(f"{i}{j}", f"M{i}", "A", f"2026-02-0{i + 1}", code, 25.0))
    res = run_rules(_ctx(claims))
    h = _hit(res, "unbundling", "A")
    assert h and h.triggered and h.metrics["unbundled_events"] == 4


def test_phantom_services_without_referral_or_before_enrollment():
    claims = [_claim(i, f"M{i}", "A", "2026-03-01", "LB200", 60.0) for i in range(6)]
    res = run_rules(_ctx(claims, referrals=pd.DataFrame(columns=[
        "referral_id", "member_id", "referring_provider_id", "receiving_provider_id", "referral_date"])))
    h = _hit(res, "phantom_services", "A")
    assert h and h.triggered
    assert "Insufficient supporting evidence" in h.explanation   # non-accusatory wording


def test_supported_lab_claims_are_not_phantom():
    claims = [_claim(i, f"M{i}", "A", "2026-03-05", "LB200", 60.0, ref="B") for i in range(6)]
    refs = pd.DataFrame([{"referral_id": f"R{i}", "member_id": f"M{i}", "referring_provider_id": "B",
                          "receiving_provider_id": "A", "referral_date": "2026-03-01"} for i in range(6)])
    res = run_rules(_ctx(claims, referrals=refs))
    assert _hit(res, "phantom_services", "A") is None


def test_impossible_timing_daily_hours_and_distance():
    claims = [_claim(f"t{i}", f"M{i}", "C", "2026-04-01", "TH401", 160.0, f="F2", qty=4) for i in range(14)]
    claims += [_claim(f"u{i}", f"M{i}", "C", "2026-04-02", "TH401", 160.0, f="F2", qty=4) for i in range(14)]
    res = run_rules(_ctx(claims))
    h = _hit(res, "impossible_timing", "C")
    assert h and h.triggered and h.metrics["overbooked_days"] == 2


def test_referral_concentration_and_shared_ownership():
    refs = pd.DataFrame([{"referral_id": f"R{i}", "member_id": f"M{i % 30}", "referring_provider_id": "B",
                          "receiving_provider_id": "C" if i < 22 else "A", "referral_date": "2026-01-10"}
                         for i in range(25)])
    claims = [_claim(i, f"M{i}", "B", "2026-01-10", "EM103", 120.0) for i in range(5)]
    res = run_rules(_ctx(claims, referrals=refs))
    rc = _hit(res, "referral_concentration", "B")
    assert rc and rc.triggered and rc.metrics["top_receiver"] == "C"
    so = _hit(res, "shared_ownership", "B")    # B and C share ownership group OG1
    assert so and so.triggered


def test_rule_score_is_bounded_and_weights_configurable(demo_tables):
    ctx = build_context({k: demo_tables[k] for k in ["claims", "providers", "members", "facilities", "referrals",
                                                     "relationships", "investigations", "locations"]})
    res = run_rules(ctx)
    assert res.rule_risk.between(0, 100).all()
    cfg = RuleConfig()
    cfg.weights = {k: 0 for k in cfg.weights}
    assert run_rules(ctx, cfg).rule_risk.max() == 0
