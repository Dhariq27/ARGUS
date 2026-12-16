"""Custom (admin-defined) rules in the rule engine: additive to built-in rules, same weighting curve."""
import numpy as np

from ml.rules.engine import CustomRule, RuleConfig, run_rules, validate_custom_conditions
from tests.test_rules import _claim, _ctx

HIGH_VALUE = [{"field": "claim_amount", "op": ">", "value": "1000"}]


def _claims():
    # Provider A: 5 high-value lab claims out of 6; provider B: 1 high-value claim out of 3.
    claims = [_claim(f"a{i}", f"M{i}", "A", f"2026-02-0{i + 1}", "LB200", 1500.0) for i in range(5)]
    claims.append(_claim("a9", "M9", "A", "2026-02-09", "LB200", 40.0))
    claims += [_claim(f"b{i}", f"M1{i}", "B", f"2026-02-0{i + 1}", "IMG301", 2000.0 if i == 0 else 90.0) for i in range(3)]
    return claims


def test_no_custom_rules_leaves_results_unchanged():
    ctx = _ctx(_claims())
    base = run_rules(ctx)
    again = run_rules(ctx, RuleConfig(custom_rules=[]))
    assert base.rule_risk.equals(again.rule_risk) and len(base.hits) == len(again.hits)


def test_custom_rule_triggers_flags_and_adds_points():
    ctx = _ctx(_claims())
    base = run_rules(ctx)
    rule = CustomRule("high_value_claim", "High value claim", "Claims over $1,000", HIGH_VALUE, weight=20, min_claims=3)
    res = run_rules(ctx, RuleConfig(custom_rules=[rule]))
    hit = next(h for h in res.hits if h.rule == "high_value_claim")
    assert hit.provider_id == "A" and hit.triggered and hit.metrics["matching_claims"] == 5
    assert not any(h.rule == "high_value_claim" and h.provider_id == "B" for h in res.hits)   # below threshold
    flagged = res.claim_flags[res.claim_flags.rule == "high_value_claim"]
    assert set(flagged.claim_id) == {f"Ca{i}" for i in range(5)}
    # Same saturating curve as built-in rules: points = weight * score
    pts_before = -45 * np.log(1 - base.rule_risk["A"] / 100)
    pts_after = -45 * np.log(1 - res.rule_risk["A"] / 100)
    assert abs((pts_after - pts_before) - 20 * hit.score) < 0.5
    assert res.rule_risk["B"] == base.rule_risk["B"]


def test_share_threshold_and_text_operators():
    ctx = _ctx(_claims())
    lab = [{"field": "procedure_code", "op": "starts_with", "value": "lb"}]
    res = run_rules(ctx, RuleConfig(custom_rules=[CustomRule("lab_heavy", "Lab heavy", "x", lab, 10, 1, 0.9)]))
    assert next(h for h in res.hits if h.rule == "lab_heavy").provider_id == "A"   # 6/6 lab claims
    res = run_rules(ctx, RuleConfig(custom_rules=[CustomRule("lab_heavy", "Lab heavy", "x",
                                                             [{"field": "specialty", "op": "in", "value": "laboratory, radiology"}], 10, 1)]))
    assert {h.provider_id for h in res.hits if h.rule == "lab_heavy"} == {"A"}


def test_custom_rule_cannot_shadow_built_in():
    ctx = _ctx(_claims())
    res = run_rules(ctx, RuleConfig(custom_rules=[CustomRule("duplicate_billing", "Dup", "x", HIGH_VALUE, 50, 1)]))
    assert res.rule_risk.equals(run_rules(ctx).rule_risk)


def test_condition_validation():
    assert validate_custom_conditions(HIGH_VALUE) == []
    assert validate_custom_conditions([]) == ["Add at least one condition."]
    assert "not a number" in validate_custom_conditions([{"field": "claim_amount", "op": ">", "value": "abc"}])[0]
    assert "not valid" in validate_custom_conditions([{"field": "procedure_code", "op": ">", "value": "X"}])[0]
    assert "unknown field" in validate_custom_conditions([{"field": "ssn", "op": "=", "value": "1"}])[0]
