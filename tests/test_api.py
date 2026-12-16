"""API tests against an isolated SQLite database (see conftest.py)."""
import io

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.brief import PROHIBITED, SECTIONS, validate_llm_output


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        r = c.post("/api/analyze", json={"source": "demo"})
        assert r.status_code == 200, r.text
        yield c


def test_health(client):
    h = client.get("/api/health").json()
    assert h["database"] is True and h["llm_configured"] is False


def test_dashboard_values_come_from_analysis(client):
    d = client.get("/api/dashboard").json()
    assert d["status"] == "ready"
    assert d["kpis"]["claims_analyzed"] > 25000
    assert d["funnel"]["rule_alerts"] > d["funnel"]["cases"]


def test_case_queue_sorting_and_filters(client):
    items = client.get("/api/cases?sort=priority").json()["items"]
    prios = [c["priority_score"] for c in items]
    assert prios == sorted(prios, reverse=True)
    low = client.get("/api/cases?evidence_strength=LOW").json()["items"]
    assert all(c["evidence_strength"] == "LOW" for c in low)
    assert client.get("/api/cases?sort=bogus").status_code == 422


def test_case_detail_evidence_timeline_network_brief(client):
    cid = client.get("/api/cases?sort=priority&limit=1").json()["items"][0]["case_id"]
    c = client.get(f"/api/cases/{cid}?log_view=true").json()
    assert set(c["risk_components"]) == {"rules", "ml", "graph", "historical", "final"}
    ev = client.get(f"/api/cases/{cid}/evidence").json()["items"]
    assert ev and all(e["source_table"] for e in ev)
    claim_ev = next(e for e in ev if e["source_table"] == "claims" and e["source_ids"])
    recs = client.get(f"/api/evidence/{claim_ev['evidence_id']}/records").json()
    assert recs["rows"] and recs["source_table"] == "claims"
    assert client.get(f"/api/cases/{cid}/timeline").json()["items"]
    net = client.get(f"/api/cases/{cid}/network").json()
    assert {"Provider", "Member"} <= {n["type"] for n in net["nodes"]}
    b = client.post(f"/api/cases/{cid}/brief", json={}).json()["brief"]
    assert b["generator"] == "template" and set(b["sections"]) == set(SECTIONS)
    assert not PROHIBITED.search(" ".join(" ".join(v) for v in b["sections"].values()))


def test_decisions_create_audit_entries_and_guardrails(client):
    items = client.get("/api/cases").json()["items"]
    strong = next(c for c in items if c["evidence_strength"] == "HIGH")["case_id"]
    weak = next(c for c in items if c["evidence_strength"] == "LOW")["case_id"]
    r = client.post(f"/api/cases/{strong}/decision", json={"action": "ESCALATE", "notes": "Reviewed."})
    assert r.status_code == 200 and r.json()["case"]["status"] == "ESCALATED"
    actions = [a["action"] for a in r.json()["audit"]]
    assert "CASE_ESCALATED" in actions and "INVESTIGATOR_DECISION" in actions
    # Weak evidence cannot be escalated without a written justification
    assert client.post(f"/api/cases/{weak}/decision", json={"action": "ESCALATE"}).status_code == 422
    ok = client.post(f"/api/cases/{weak}/decision", json={
        "action": "ESCALATE", "notes": "Records review found unsupported deliveries."})
    assert ok.status_code == 200
    bad = client.post(f"/api/cases/{weak}/decision", json={"action": "CLOSE", "closure_outcome": "Guilty"})
    assert bad.status_code == 422
    closed = client.post(f"/api/cases/{weak}/decision", json={"action": "CLOSE", "closure_outcome": "Insufficient evidence"})
    assert closed.json()["case"]["status"] == "CLOSED"


def test_decisions_survive_reanalysis(client):
    items = client.get("/api/cases").json()["items"]
    cid = items[0]["case_id"]
    client.post(f"/api/cases/{cid}/decision", json={"action": "MARK_UNDER_REVIEW"})
    assert client.post("/api/analyze", json={"source": "demo"}).status_code == 200
    assert client.get(f"/api/cases/{cid}").json()["status"] == "UNDER_REVIEW"


def test_invalid_inputs_fail_safely(client):
    assert client.get("/api/cases/NOT-A-CASE").status_code == 404
    r = client.post("/api/upload", files={"files": ("claims.csv", io.BytesIO(b"foo,bar\n1,2\n"), "text/csv")})
    assert r.status_code == 200
    rep = r.json()["upload_report"]["tables"]["claims"]
    assert rep["status"] == "ERROR" and "Missing required columns" in rep["errors"][0]
    r = client.post("/api/upload", files={"files": ("notes.txt", io.BytesIO(b"x"), "text/plain")})
    assert r.status_code == 400
    client.delete("/api/upload")
    assert client.post("/api/analyze", json={"source": "uploaded"}).status_code == 422


def test_llm_output_validation_rejects_determinative_language():
    good = {s: ["Pattern consistent with elevated FWA risk [E01]."] for s in SECTIONS}
    import json
    assert validate_llm_output(json.dumps(good))
    bad = {**good, "investigation_summary": ["The provider committed fraud."]}
    with pytest.raises(ValueError):
        validate_llm_output(json.dumps(bad))
    with pytest.raises(ValueError):
        validate_llm_output("not json")
