"""Closed-case protection, investigator reopen requests and admin approval/rejection."""
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        if c.get("/api/dashboard").json().get("status") != "ready":
            assert c.post("/api/analyze", json={"source": "demo"}).status_code == 200
        yield c


def _login(client, user):
    r = client.post("/api/investigator/login", json={"username": user, "password": settings.investigator_demo_password})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _assign(client, case_id, name):
    return client.post(f"/api/cases/{case_id}/decision", json={"action": "ASSIGN", "assignee": name})


def _fresh_case(client):
    return next(c["case_id"] for c in client.get("/api/cases?status=NEW").json()["items"]
                if c["evidence_strength"] != "LOW")


def test_full_reopen_workflow(client):
    case_id = _fresh_case(client)
    marcus, dana = _login(client, "marcus.brennan"), _login(client, "dana.whitfield")
    inv = f"/api/investigator/cases/{case_id}"

    # 1-2: normal assignment and investigation
    assert _assign(client, case_id, "Marcus Brennan").status_code == 200
    ev = client.get(f"{inv}/evidence", headers=marcus).json()["items"]
    item = next(e for e in ev if e["method"] != "PREDICTION")
    assert client.put(f"{inv}/evidence/{item['evidence_id']}/review", headers=marcus,
                      json={"verdict": "CONFIRMED", "note": "checked"}).status_code == 200
    assert client.post(f"{inv}/findings", headers=marcus,
                       json={"category": "Records review", "summary": "Records match the flagged claims"}).status_code == 200

    # Reopen is only for closed cases
    assert client.post(f"{inv}/reopen-request", headers=marcus, json={"reason": "Closed by mistake, please reopen"}).status_code == 409

    # 3: investigator closes the case
    r = client.post(f"{inv}/actions", headers=marcus, json={"action": "CLOSE", "closure_outcome": "Potential FWA"})
    assert r.status_code == 200 and r.json()["case"]["status"] == "CLOSED"

    # 4: reassignment and other status changes are refused by the API; notes still allowed
    assert _assign(client, case_id, "Dana Whitfield").status_code == 409
    assert _assign(client, case_id, "Marcus Brennan").status_code == 409
    assert client.post(f"/api/cases/{case_id}/decision", json={"action": "MARK_UNDER_REVIEW"}).status_code == 409
    assert client.post(f"/api/cases/{case_id}/decision", json={"action": "ADD_NOTE", "notes": "admin note"}).status_code == 200
    assert client.get(f"/api/cases/{case_id}").json()["assigned_to"] == "Marcus Brennan"
    # closed cases are read-only for the investigator too
    assert client.put(f"{inv}/evidence/{item['evidence_id']}/review", headers=marcus, json={"verdict": "DISPUTED"}).status_code == 409
    assert client.post(f"{inv}/findings", headers=marcus, json={"category": "Other", "summary": "more work"}).status_code == 409
    # an approval cannot be faked: there is no pending request yet
    assert client.post("/api/reopen-requests/999999/approve", json={}).status_code == 404

    # 5: reopen request (validation, ownership, one pending at a time)
    assert client.post(f"{inv}/reopen-request", headers=marcus, json={"reason": "oops"}).status_code == 422
    assert client.post(f"{inv}/reopen-request", headers=dana, json={"reason": "Not my case but reopen it"}).status_code == 403
    req = client.post(f"{inv}/reopen-request", headers=marcus,
                      json={"reason": "Case was accidentally submitted before the investigation was completed."})
    assert req.status_code == 200 and req.json()["request"]["status"] == "PENDING"
    assert client.post(f"{inv}/reopen-request", headers=marcus, json={"reason": "Asking a second time please"}).status_code == 409
    ws = client.get(inv, headers=marcus).json()
    assert ws["reopen_requests"][0]["status"] == "PENDING"
    assert {c["case_id"]: c["reopen_status"] for c in client.get("/api/investigator/cases", headers=marcus).json()["items"]}[case_id] == "PENDING"

    # 6: admin sees it
    pending = client.get("/api/reopen-requests?status=PENDING").json()["items"]
    row = next(p for p in pending if p["case_id"] == case_id)
    assert row["requested_by"] == "Marcus Brennan" and "accidentally" in row["reason"] and row["entity_name"]

    # 7: approve -> REOPENED, same case, outcome cleared, history intact
    a = client.post(f"/api/reopen-requests/{row['request_id']}/approve", json={"note": "Approved"})
    assert a.status_code == 200 and a.json()["case"]["status"] == "REOPENED" and a.json()["case"]["closure_outcome"] is None
    assert client.post(f"/api/reopen-requests/{row['request_id']}/approve", json={}).status_code == 409   # only once
    # 8: assignment works again (to another investigator)
    assert _assign(client, case_id, "Dana Whitfield").status_code == 200
    assert client.get(f"{inv}", headers=marcus).status_code == 403
    # 9-10: Dana sees the same case with its full history
    mine = {c["case_id"]: c for c in client.get("/api/investigator/cases", headers=dana).json()["items"]}
    assert mine[case_id]["status"] == "REOPENED"
    ws = client.get(inv, headers=dana).json()
    assert item["evidence_id"] in ws["reviews"] and ws["findings"][0]["summary"] == "Records match the flagged claims"
    actions = [a["action"] for a in client.get(f"/api/cases/{case_id}/audit").json()["items"]]
    for a in ["CASE_ASSIGNED", "EVIDENCE_REVIEWED", "FINDING_ADDED", "CASE_CLOSED", "REOPEN_REQUESTED",
              "REOPEN_APPROVED", "CASE_REOPENED"]:
        assert a in actions
    last_assign = next(a for a in client.get(f"/api/cases/{case_id}/audit").json()["items"] if a["action"] == "CASE_ASSIGNED")
    assert last_assign["details"].get("after_reopen") is True
    # the reopened case is workable again
    assert client.post(f"{inv}/actions", headers=dana, json={"action": "MARK_UNDER_REVIEW"}).status_code == 200

    # 11: a rejected request leaves the case closed and locked
    assert client.post(f"{inv}/actions", headers=dana, json={"action": "CLOSE", "closure_outcome": "Substantiated"}).status_code == 200
    req2 = client.post(f"{inv}/reopen-request", headers=dana, json={"reason": "Need to add one more interview"}).json()["request"]
    rj = client.post(f"/api/reopen-requests/{req2['request_id']}/reject", json={"note": "Outcome stands"})
    assert rj.status_code == 200 and rj.json()["request"]["status"] == "REJECTED"
    c = client.get(f"/api/cases/{case_id}").json()
    assert (c["status"], c["closure_outcome"]) == ("CLOSED", "Substantiated")
    assert _assign(client, case_id, "Marcus Brennan").status_code == 409
    ws = client.get(inv, headers=dana).json()
    assert ws["reopen_requests"][0]["status"] == "REJECTED" and ws["reopen_requests"][0]["decision_note"] == "Outcome stands"
    # a new request may be raised after a rejection
    assert client.post(f"{inv}/reopen-request", headers=dana, json={"reason": "New evidence received from provider"}).status_code == 200


def test_reopened_status_survives_reanalysis(client):
    case_id = _fresh_case(client)
    marcus = _login(client, "marcus.brennan")
    _assign(client, case_id, "Marcus Brennan")
    client.post(f"/api/investigator/cases/{case_id}/actions", headers=marcus,
                json={"action": "CLOSE", "closure_outcome": "No issue identified"})
    rid = client.post(f"/api/investigator/cases/{case_id}/reopen-request", headers=marcus,
                      json={"reason": "Submitted too early by mistake"}).json()["request"]["request_id"]
    client.post(f"/api/reopen-requests/{rid}/approve", json={})
    assert client.post("/api/analyze", json={"source": "demo"}).status_code == 200
    c = client.get(f"/api/cases/{case_id}").json()
    assert (c["status"], c["assigned_to"], c["closure_outcome"]) == ("REOPENED", "Marcus Brennan", None)
