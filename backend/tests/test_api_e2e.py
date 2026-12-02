"""Integration + end-to-end tests through the HTTP API (real agents, isolated DB)."""
from __future__ import annotations

import json
import time
from datetime import date

import pytest

from conftest import auth


def wait(client, sid, until=("completed", "awaiting_challenge", "failed"), timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"/api/onboarding/{sid}/status").json()
        if s["status"] in until:
            return s
        time.sleep(0.25)
    raise TimeoutError(sid)


def submit_scenario(client, demo_dir, sc, **override):
    app = {**sc["applicant"], **override.get("applicant", {})}
    dev = {**sc["device"], **override.get("device", {})}
    r = client.post("/api/onboarding/create", json={"applicant": app, "device": dev})
    assert r.status_code == 201, r.text
    sid = r.json()["session_id"]
    for key, ep in (("document", "documents"), ("selfie", "selfie"), ("video", "video")):
        if key in sc["files"]:
            up = client.post(f"/api/onboarding/{sid}/{ep}", files={"file": (sc["files"][key], (demo_dir / sc["files"][key]).read_bytes())})
            assert up.status_code == 200, up.text
    assert client.post(f"/api/onboarding/{sid}/verify").status_code == 202
    return sid, wait(client, sid)


@pytest.fixture(scope="module")
def scenarios(demo_dir):
    return {s["id"]: s for s in json.loads((demo_dir / "scenarios.json").read_text())["scenarios"]}


# ------------------------------------------------------------ validation
def test_health_and_system(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    caps = client.get("/api/system/status").json()["capabilities"]
    assert any(c["name"] == "Deepfake classifier" for c in caps)


def test_create_validation(client):
    bad = {"applicant": {"full_name": "X", "date_of_birth": "2099-01-01", "phone": "1", "email": "nope",
                         "document_type": "pan", "document_number": "1"},
           "device": {"device_id": "d", "ip_address": "999.1.1.1"}}
    r = client.post("/api/onboarding/create", json=bad)
    assert r.status_code == 422 and r.json()["error"] == "Validation failed"


def test_upload_validation(client, scenarios):
    sc = scenarios["A"]
    sid = client.post("/api/onboarding/create", json={"applicant": sc["applicant"], "device": sc["device"]}).json()["session_id"]
    r = client.post(f"/api/onboarding/{sid}/selfie", files={"file": ("x.jpg", b"GIF89a not really")})
    assert r.status_code == 422
    r = client.post(f"/api/onboarding/{sid}/video", files={"file": ("x.mp4", b"\x00" * 64)})
    assert r.status_code == 422
    assert client.post(f"/api/onboarding/{sid}/verify").status_code == 422  # nothing uploaded yet
    assert client.get("/api/onboarding/SES-DOESNOTEXIST/status").status_code == 404


def test_auth_and_roles(client):
    assert client.get("/api/review/queue").status_code == 401
    assert client.get("/api/review/queue", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/review/queue", headers=auth("analyst")).status_code == 200


# ------------------------------------------------------------ scenarios
def test_scenario_a_genuine_approve(client, demo_dir, scenarios):
    sid, st = submit_scenario(client, demo_dir, scenarios["A"])
    assert st["status"] == "completed" and st["decision"] == "approve", st
    res = client.get(f"/api/onboarding/{sid}/results", headers=auth()).json()
    names = {r["agent_name"] for r in res["agent_results"]}
    assert {"document_agent", "liveness_agent", "identity_agent", "device_agent", "graph_agent"} <= names
    graph = next(r for r in res["agent_results"] if r["agent_name"] == "graph_agent")
    assert graph["status"] == "skipped"  # adaptive: nothing shared
    assert res["trace"]["skipped"] and res["trace"]["plan"]
    assert res["assessments"][-1]["explanation"]["summary"]
    assert "Weighted risk contributions" in res["assessments"][-1]["explanation"]["chart_label"]


def test_scenario_b_tampering_human_review_and_override(client, demo_dir, scenarios):
    sid, st = submit_scenario(client, demo_dir, scenarios["B"])
    assert st["decision"] == "human_review", st
    inv = client.get(f"/api/review/{sid}", headers=auth()).json()
    doc = next(r for r in inv["agent_results"] if r["agent_name"] == "document_agent")
    assert "full_name" in doc["details"]["suspicious_fields"]
    assert {f["kind"] for f in inv["evidence_files"]} >= {"id_document", "selfie", "ela_heatmap", "doc_face"}
    heat = next(f for f in inv["evidence_files"] if f["kind"] == "ela_heatmap")
    assert client.get(f"/api/files/{heat['document_id']}").status_code == 401
    assert client.get(f"/api/files/{heat['document_id']}", headers=auth("analyst")).status_code == 200
    # analysts cannot decide; approving needs a reason (override)
    assert client.post(f"/api/review/{sid}/decision", json={"action": "approve"}, headers=auth("analyst")).status_code == 403
    assert client.post(f"/api/review/{sid}/decision", json={"action": "approve"}, headers=auth()).status_code == 422
    r = client.post(f"/api/review/{sid}/decision", headers=auth(),
                    json={"action": "approve", "reason": "Verified original card via branch visit; edit was a typo fix."})
    assert r.status_code == 200 and r.json()["is_override"] is True
    inv = client.get(f"/api/review/{sid}", headers=auth()).json()
    assert inv["review_status"] == "approved" and inv["reviewer_actions"][0]["reviewer_id"] == "reviewer1"
    assert any(a["event_type"] == "reviewer_decision" for a in inv["audit_log"])
    # reports
    pdf = client.get(f"/api/reports/{sid}/pdf", headers=auth("analyst"))
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    rep = client.get(f"/api/reports/{sid}/json", headers=auth("analyst")).json()
    for key in ("session", "applicant", "agent_results", "final_risk_score", "final_decision", "decision_explanation",
                "model_versions", "reviewer_actions", "audit_history", "evidence_references"):
        assert key in rep
    assert "XXXX" in rep["applicant"]["document_number"]
    assert scenarios["B"]["applicant"]["document_number"] not in json.dumps(rep)


def test_scenario_c_replay_challenge_flow(client, demo_dir, scenarios):
    sid, st = submit_scenario(client, demo_dir, scenarios["C"])
    assert st["status"] == "awaiting_challenge" and st["decision"] == "live_verification", st
    ch = st["challenge"]
    assert len(ch["actions"]) == 4 and ch["spoken_number"]
    again = client.post("/api/challenge/generate", json={"session_id": sid}).json()
    assert again["challenge_id"] == ch["challenge_id"]
    r = client.post(f"/api/challenge/{sid}/submit", json={"challenge_id": ch["challenge_id"], "mode": "simulated",
                                                          "simulated_outcome": "pass"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "completed" and body["decision"] == "human_review"  # simulated never clears risk
    assert body["challenge"]["validation_mode"] == "simulated"
    res = client.get(f"/api/onboarding/{sid}/results", headers=auth()).json()
    assert [a["stage"] for a in res["assessments"]] == ["initial", "reassessment"]
    assert any(r["agent_name"] == "challenge_agent" and r["phase"] == "adaptive" for r in res["agent_results"])
    # resubmitting the same challenge is rejected
    assert client.post(f"/api/challenge/{sid}/submit", json={"challenge_id": ch["challenge_id"], "mode": "simulated",
                                                             "simulated_outcome": "pass"}).status_code == 409


def test_scenario_d_fraud_ring(client, demo_dir, scenarios):
    sc = scenarios["D"]
    ring_names = ["Neha Joshi", "Imran Khan", "Tara Menon", "Varun Gill"]
    for i, name in enumerate(ring_names):  # earlier ring members on the same device/IP
        submit_scenario(client, demo_dir, sc, applicant={
            "full_name": name, "email": f"ring{i}@example.com", "document_number": f"KLMP{chr(65 + i)}736{i}R",
            "date_of_birth": date(1990 + i, 1, 1).isoformat()})
    sid, st = submit_scenario(client, demo_dir, sc)
    assert st["decision"] in ("human_review", "reject"), st
    res = client.get(f"/api/onboarding/{sid}/results", headers=auth()).json()
    graph = next(r for r in res["agent_results"] if r["agent_name"] == "graph_agent")
    device = next(r for r in res["agent_results"] if r["agent_name"] == "device_agent")
    assert graph["status"] != "skipped" and graph["details"]["cluster"]["size"] >= 4
    assert device["details"]["shared_counts"]["device"] >= 3
    g = client.get("/api/graph", headers=auth("analyst")).json()
    assert any(c["size"] >= 5 and c["risk"] >= 60 for c in g["clusters"])
    q = client.get("/api/review/queue?filter=high_risk", headers=auth("analyst")).json()
    assert any(i["session_id"] == sid for i in q["items"])


def test_rejection_candidate_requires_senior(client, demo_dir, scenarios, db):
    from app.models import OnboardingSession
    sid, _ = submit_scenario(client, demo_dir, scenarios["A"], applicant={"full_name": "Senior Check", "email": "sc@example.com"})
    s = db.get(OnboardingSession, sid)
    s.decision = "reject"
    db.commit()
    reason = {"action": "approve", "reason": "Called applicant on registered number; identity confirmed."}
    assert client.post(f"/api/review/{sid}/decision", json=reason, headers=auth()).status_code == 403
    assert client.post(f"/api/review/{sid}/decision", json=reason, headers=auth("senior")).status_code == 200


def test_analytics_and_dashboard(client):
    data = client.get("/api/analytics", headers=auth("analyst")).json()
    assert data["dashboard"]["totals"]["sessions"] > 0
    assert "risk_distribution" in data["dashboard"] and "trend" in data["dashboard"]
    assert "disclaimer" in data["evaluation"]


def test_live_camera_challenge_without_head_turns_fails(client, demo_dir, scenarios):
    import base64
    sid, st = submit_scenario(client, demo_dir, scenarios["C"], applicant={"email": "lc@example.com"})
    assert st["status"] == "awaiting_challenge"
    frame = "data:image/jpeg;base64," + base64.b64encode((demo_dir / "C_selfie.jpg").read_bytes()).decode()
    ch = st["challenge"]
    frames = [[frame] * 3 for _ in ch["actions"]]  # a static replayed image cannot turn its head
    r = client.post(f"/api/challenge/{sid}/submit", json={"challenge_id": ch["challenge_id"], "mode": "live_camera",
                                                          "frames": frames})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["challenge"]["status"] == "failed" and body["challenge"]["validation_mode"] == "live_camera"
    assert body["decision"] in ("human_review", "reject")


def test_root_landing_page(client):
    r = client.get("/")
    assert r.status_code == 200 and "SENTINEL API" in r.text and 'href="/docs"' in r.text
    assert client.head("/").status_code == 200
