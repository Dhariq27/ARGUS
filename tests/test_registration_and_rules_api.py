"""Investigator self-registration -> admin dropdown -> assignment -> PWA, and admin custom rules in analysis."""
import pytest
from fastapi.testclient import TestClient

from app.database.session import get_engine
from app.main import app
from app.models import tables as T
from sqlalchemy import delete


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        if c.get("/api/dashboard").json().get("status") != "ready":
            assert c.post("/api/analyze", json={"source": "demo"}).status_code == 200
        yield c


def _register(client, name, email, password="Secure-pass-1"):
    return client.post("/api/investigator/register", json={"name": name, "email": email, "password": password})


def test_registration_reaches_admin_dropdown_and_assignment(client):
    r = _register(client, "John  Doe", "John.Doe@Example.org")
    assert r.status_code == 200, r.text
    assert r.json()["investigator"]["name"] == "John Doe"

    names = [i["name"] for i in client.get("/api/investigators").json()["items"]]
    assert "John Doe" in names and "Marcus Brennan" in names           # registered + seeded roster

    case_id = client.get("/api/cases").json()["items"][7]["case_id"]
    assert client.post(f"/api/cases/{case_id}/decision", json={"action": "ASSIGN", "assignee": "John Doe"}).status_code == 200

    # Sign in with the email (case-insensitive) and see the case
    tok = client.post("/api/investigator/login", json={"username": "JOHN.DOE@example.org", "password": "Secure-pass-1"})
    assert tok.status_code == 200
    h = {"Authorization": f"Bearer {tok.json()['token']}"}
    assert case_id in [c["case_id"] for c in client.get("/api/investigator/cases", headers=h).json()["items"]]
    assert client.get(f"/api/investigator/cases/{case_id}", headers=h).status_code == 200


def test_registration_validation(client):
    assert _register(client, "Jane Roe", "jane@example.org", "short1").status_code == 422          # too short
    assert _register(client, "Jane Roe", "jane@example.org", "longpassword").status_code == 422    # no digit
    assert _register(client, "Jane Roe", "not-an-email", "Secure-pass-1").status_code == 422
    assert _register(client, "J4ne", "jane@example.org", "Secure-pass-1").status_code == 422
    assert _register(client, "Jane Roe", "jane@example.org").status_code == 200
    assert _register(client, "Jane Other", "JANE@example.org").status_code == 409                 # duplicate email
    assert _register(client, "jane roe", "jane2@example.org").status_code == 409                  # duplicate name
    assert _register(client, "Marcus Brennan", "mb@example.org").status_code == 409               # roster name


def test_cannot_register_into_someone_elses_assignments(client):
    case_id = client.get("/api/cases").json()["items"][8]["case_id"]
    client.post(f"/api/cases/{case_id}/decision", json={"action": "ASSIGN", "assignee": "Pat Nobody"})
    assert _register(client, "Pat Nobody", "pat@example.org").status_code == 409


def test_custom_rule_crud_validation(client):
    body = {"name": "High value claim", "description": "Single claims above $2,500",
            "conditions": [{"field": "claim_amount", "op": ">", "value": "2500"}], "min_claims": 5, "weight": 20}
    assert client.post("/api/rules/custom", json={**body, "weight": 0}).status_code == 422
    assert client.post("/api/rules/custom", json={**body, "conditions": []}).status_code == 422
    assert client.post("/api/rules/custom", json={**body, "conditions": [
        {"field": "claim_amount", "op": "starts_with", "value": "2"}]}).status_code == 422
    assert client.post("/api/rules/custom", json={**body, "name": "Upcoding"}).status_code == 409     # built-in name
    r = client.post("/api/rules/custom", json=body)
    assert r.status_code == 200, r.text
    rule = r.json()["rule"]
    assert rule["rule_key"] == "high_value_claim" and rule["active"] is True
    assert client.post("/api/rules/custom", json=body).status_code == 409                             # duplicate name
    assert client.post("/api/rules/custom", json={**body, "name": "Copy"}).status_code == 409         # same definition
    prev = client.post("/api/rules/custom/preview", json={"conditions": body["conditions"], "min_claims": 5}).json()
    assert prev["matching_claims"] > 0 and prev["triggered_providers"] >= 1
    listed = client.get("/api/rules").json()
    assert len(listed["built_in"]) == 9 and listed["custom"][0]["pending"] is True
    rid = rule["rule_id"]
    assert client.patch(f"/api/rules/custom/{rid}", json={"active": False}).json()["rule"]["active"] is False
    assert client.patch(f"/api/rules/custom/{rid}", json={"active": True}).status_code == 200
    upd = client.put(f"/api/rules/custom/{rid}", json={**body, "description": "Claims above $2,500 (edited)"})
    assert upd.status_code == 200 and upd.json()["rule"]["rule_key"] == "high_value_claim"


def test_active_custom_rule_participates_in_analysis(client):
    rules = client.get("/api/rules").json()["custom"]
    rule = next(r for r in rules if r["rule_key"] == "high_value_claim")
    before = {c["case_id"]: c["risk_score"] for c in client.get("/api/cases").json()["items"]}
    assert client.post("/api/analyze", json={"source": "demo"}).status_code == 200
    after_rules = client.get("/api/rules").json()["custom"]
    used = next(r for r in after_rules if r["rule_key"] == "high_value_claim")
    assert used["providers_triggered"] > 0 and used["claims_flagged"] > 0 and used["pending"] is False
    # Its evidence appears in cases, and it raised at least one case score
    cases = client.get("/api/cases").json()["items"]
    hit_cases = [c for c in cases if "high_value_claim" in c["categories"]]
    assert hit_cases
    ev = client.get(f"/api/cases/{hit_cases[0]['case_id']}/evidence").json()["items"]
    # (network cases prefix titles with the provider id, e.g. "P0102: High value claim")
    assert any(e["evidence_type"] == "high_value_claim" and e["title"].endswith(rule["name"]) for e in ev)
    assert any(c["risk_score"] > before.get(c["case_id"], 101) for c in cases)
    # Disabled rules stop contributing on the next run
    client.patch(f"/api/rules/custom/{rule['rule_id']}", json={"active": False})
    assert client.post("/api/analyze", json={"source": "demo"}).status_code == 200
    assert not any("high_value_claim" in c["categories"] for c in client.get("/api/cases").json()["items"])
    assert client.delete(f"/api/rules/custom/{rule['rule_id']}").json() == {"deleted": True}


def test_assignments_survive_a_run_that_lost_the_cases_table(client):
    case_id = client.get("/api/cases").json()["items"][2]["case_id"]
    client.post(f"/api/cases/{case_id}/decision", json={"action": "ASSIGN", "assignee": "Priya Natarajan"})
    client.post(f"/api/cases/{case_id}/decision", json={"action": "CLOSE", "closure_outcome": "Substantiated"})
    with get_engine().begin() as conn:          # simulate a failed run that cleared cases before crashing
        conn.execute(delete(T.Evidence))
        conn.execute(delete(T.CaseTimeline))
        conn.execute(delete(T.Case))
    assert client.post("/api/analyze", json={"source": "demo"}).status_code == 200
    c = client.get(f"/api/cases/{case_id}").json()
    assert (c["assigned_to"], c["status"], c["closure_outcome"]) == ("Priya Natarajan", "CLOSED", "Substantiated")
