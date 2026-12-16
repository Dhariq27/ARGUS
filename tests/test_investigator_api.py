"""Investigator API: the admin -> investigator assignment link, per-investigator scoping, and shared guardrails."""
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

PW = settings.investigator_demo_password


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        if c.get("/api/dashboard").json().get("status") != "ready":
            assert c.post("/api/analyze", json={"source": "demo"}).status_code == 200
        yield c


def _login(client, username):
    r = client.post("/api/investigator/login", json={"username": username, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _assign(client, case_id, name):
    r = client.post(f"/api/cases/{case_id}/decision", json={"action": "ASSIGN", "assignee": name, "user_id": "admin"})
    assert r.status_code == 200, r.text


def _cases(client, status=None, evidence=None):
    q = "&".join(f"{k}={v}" for k, v in (("status", status), ("evidence_strength", evidence)) if v)
    return [c["case_id"] for c in client.get(f"/api/cases?{q}").json()["items"]]


def test_sign_in_is_required(client):
    assert client.get("/api/investigator/cases").status_code == 401
    assert client.get("/api/investigator/cases", headers={"Authorization": "Bearer forged.token"}).status_code == 401
    bad = client.post("/api/investigator/login", json={"username": "marcus.brennan", "password": "wrong"})
    assert bad.status_code == 401


def test_admin_assignment_reaches_only_that_investigator(client):
    case_id = _cases(client)[3]
    _assign(client, case_id, "Marcus Brennan")
    marcus, dana = _login(client, "marcus.brennan"), _login(client, "Dana Whitfield")   # id or name both work

    mine = {c["case_id"]: c for c in client.get("/api/investigator/cases", headers=marcus).json()["items"]}
    assert case_id in mine and mine[case_id]["assigned_at"] and mine[case_id]["is_new"] is True
    assert case_id not in [c["case_id"] for c in client.get("/api/investigator/cases", headers=dana).json()["items"]]
    assert client.get(f"/api/investigator/cases/{case_id}", headers=dana).status_code == 403

    ws = client.get(f"/api/investigator/cases/{case_id}", headers=marcus)
    assert ws.status_code == 200 and ws.headers["cache-control"] == "no-store"
    body = ws.json()
    assert body["risk_components"]["final"]["score"] == body["risk_score"]       # same data as the admin view
    assert body["next_steps"] and isinstance(body["related_cases"], list)
    again = {c["case_id"]: c for c in client.get("/api/investigator/cases", headers=marcus).json()["items"]}
    assert again[case_id]["is_new"] is False                                      # opened -> no longer new

    # Reassignment by the admin removes access immediately
    _assign(client, case_id, "Dana Whitfield")
    assert client.get(f"/api/investigator/cases/{case_id}", headers=marcus).status_code == 403
    assert client.get(f"/api/investigator/cases/{case_id}", headers=dana).status_code == 200


def test_investigator_actions_are_visible_to_admin(client):
    case_id = _cases(client)[4]
    _assign(client, case_id, "Marcus Brennan")
    h = _login(client, "marcus.brennan")

    r = client.post(f"/api/investigator/cases/{case_id}/actions", json={"action": "MARK_UNDER_REVIEW"}, headers=h)
    assert r.status_code == 200, r.text
    admin_view = client.get(f"/api/cases/{case_id}").json()
    assert admin_view["status"] == "UNDER_REVIEW" and admin_view["assigned_to"] == "Marcus Brennan"
    audit = client.get(f"/api/cases/{case_id}/audit").json()["items"]
    assert audit[0]["user_id"] == "Marcus Brennan" and audit[0]["action"] == "STATUS_CHANGED"

    # Assignment stays the admin's job
    assert client.post(f"/api/investigator/cases/{case_id}/actions",
                       json={"action": "ASSIGN", "notes": "x"}, headers=h).status_code == 422


def test_checklist_findings_and_claims(client):
    case_id = _cases(client)[5]
    _assign(client, case_id, "Marcus Brennan")
    h = _login(client, "marcus.brennan")
    ev = client.get(f"/api/investigator/cases/{case_id}/evidence", headers=h).json()["items"]
    item = next(e for e in ev if e["method"] != "PREDICTION")

    r = client.put(f"/api/investigator/cases/{case_id}/evidence/{item['evidence_id']}/review",
                   json={"verdict": "CONFIRMED", "note": "Matches remittance data"}, headers=h)
    assert r.status_code == 200 and r.json()["review"]["verdict"] == "CONFIRMED"
    prog = {c["case_id"]: c["progress"] for c in client.get("/api/investigator/cases", headers=h).json()["items"]}
    assert prog[case_id]["reviewed"] == 1 and prog[case_id]["total"] >= 1

    f = client.post(f"/api/investigator/cases/{case_id}/findings", headers=h, json={
        "category": "Billing pattern", "summary": "Duplicate pairs confirmed on 3 dates",
        "evidence_ids": [item["evidence_id"], "NOT-IN-CASE"]})
    assert f.status_code == 200 and f.json()["finding"]["evidence_ids"] == [item["evidence_id"]]
    assert client.post(f"/api/investigator/cases/{case_id}/findings", headers=h,
                       json={"category": "Gossip", "summary": "not a category"}).status_code == 422

    claims = client.get(f"/api/investigator/cases/{case_id}/claims", headers=h).json()
    assert claims["total_flagged_claims"] > 0 and claims["items"][0]["rules"]
    pid = client.get(f"/api/investigator/cases/{case_id}", headers=h).json()["provider_ids"][0]
    assert client.get(f"/api/investigator/cases/{case_id}/providers/{pid}", headers=h).status_code == 200
    assert client.get(f"/api/investigator/cases/{case_id}/providers/P9999", headers=h).status_code == 404


def test_shared_guardrails_apply(client):
    low = _cases(client, status="NEW", evidence="LOW")[0]
    _assign(client, low, "Marcus Brennan")
    h = _login(client, "marcus.brennan")
    url = f"/api/investigator/cases/{low}/actions"
    assert client.post(url, json={"action": "ESCALATE"}, headers=h).status_code == 422      # needs justification
    assert client.post(url, json={"action": "CLOSE"}, headers=h).status_code == 422         # needs an outcome
    assert client.post(url, json={"action": "CLOSE", "closure_outcome": "Insufficient evidence"},
                       headers=h).status_code == 200
    assert client.get(f"/api/cases/{low}").json()["closure_outcome"] == "Insufficient evidence"
    assert client.post(url, json={"action": "MONITOR"}, headers=h).status_code == 409       # closed is final here
    assert client.post(url, json={"action": "ADD_NOTE", "notes": "Filed records"}, headers=h).status_code == 200


def test_investigator_work_survives_reanalysis(client):
    case_id = _cases(client)[6]
    _assign(client, case_id, "Marcus Brennan")
    h = _login(client, "marcus.brennan")
    client.post(f"/api/investigator/cases/{case_id}/findings", headers=h,
                json={"category": "Records review", "summary": "Records requested from facility"})
    assert client.post("/api/analyze", json={"source": "demo"}).status_code == 200
    ws = client.get(f"/api/investigator/cases/{case_id}", headers=h)
    assert ws.status_code == 200 and ws.json()["findings"][0]["summary"] == "Records requested from facility"
