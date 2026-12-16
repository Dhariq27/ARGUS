from ml.scoring.risk import REC_MONITOR, REC_PRIORITIZE, RiskConfig, evidence_strength, fuse, recommend


def test_fusion_matches_spec_example():
    # spec: rules 88, ml 92, graph 96, historical 75 -> ~89
    assert abs(fuse(88, 92, 96, 75, RiskConfig()) - 88.7) < 0.1


def test_rule_floor_prevents_dilution():
    assert fuse(90, 0, 0, 0, RiskConfig()) == 72.0


def test_weak_evidence_is_never_escalated():
    for risk in (40, 75, 99):
        rec, _ = recommend(risk, "LOW")
        assert rec == REC_MONITOR
    assert recommend(90, "HIGH")[0] == REC_PRIORITIZE


def test_evidence_strength_levels_and_data_downgrade():
    strong = [("duplicate_billing", 0.9), ("upcoding", 0.8), ("phantom_services", 0.7)]
    assert evidence_strength(strong, 80, 70, 0, 1.0, 200)[0] == "HIGH"
    assert evidence_strength([("upcoding", 0.3)], 10, 0, 0, 1.0, 200)[0] == "LOW"
    assert evidence_strength(strong, 80, 70, 0, 0.5, 200)[0] == "MEDIUM"   # incomplete data downgrades


def test_pipeline_finds_demo_network_as_top_case(pipeline_result):
    top = pipeline_result.cases[0]
    assert top["entity_type"] == "NETWORK"
    assert set(top["provider_ids"]) == {"P0101", "P0102", "P0103"}
    assert top["risk_score"] >= 90 and top["evidence_strength"] == "HIGH"
    assert top["recommendation"] == REC_PRIORITIZE


def test_pipeline_outputs_are_bounded_and_evidence_backed(pipeline_result):
    ps = pipeline_result.provider_scores
    for col in ["rule_risk", "ml_risk", "graph_risk", "historical_risk", "final_risk",
                "future_risk_30", "future_risk_60", "future_risk_90"]:
        assert ps[col].between(0, 100).all(), col
    assert (ps.future_risk_90 >= ps.future_risk_30).all()
    ev_cases = {e["case_id"] for e in pipeline_result.evidence}
    tl_cases = {e["case_id"] for e in pipeline_result.timeline}
    for c in pipeline_result.cases:
        assert c["case_id"] in ev_cases and c["case_id"] in tl_cases


def test_alert_reduction_and_borderline_handling(pipeline_result, demo_tables):
    f = pipeline_result.summary["funnel"]
    assert f["rule_alerts"] > 1000 and f["cases"] < 100 and f["recommended_this_week"] <= 15
    gt = demo_tables["ground_truth_providers"]
    borderline = set(gt[gt.borderline].provider_id)
    escalated = {c["entity_id"] for c in pipeline_result.cases if c["recommendation"] == REC_PRIORITIZE}
    assert not (borderline & escalated)


def test_evaluation_metrics_computed(pipeline_result, demo_tables):
    from ml.evaluation.metrics import evaluate
    r = pipeline_result
    ev = evaluate(r.provider_scores, r.cases, r.claim_flags, demo_tables["ground_truth_providers"],
                  demo_tables["ground_truth_claims"], len(r.context.claims), r.summary["funnel"])
    assert ev["roc_auc"]["final_risk"] > 0.9
    assert ev["network_detection"]["NET-DEMO-01"]["recovered"]
    assert ev["provider_level"]["case_generated"]["recall"] > 0.8
