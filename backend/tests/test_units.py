"""Unit tests: identifiers, agents on controlled inputs, fusion and policy."""
from __future__ import annotations

import random
from pathlib import Path

import cv2
import pytest

import synthlib as sl
from app.agents.base import AgentContext, ApplicantView
from app.agents.document_agent import DocumentAgent, ela_analysis
from app.agents.identity_agent import IdentityAgent
from app.agents.liveness_agent import LivenessAgent
from app.orchestrator.fusion import fuse
from app.orchestrator.policy import band, decide
from app.schemas.agent import AgentResult
from app.services.ocr_service import ocr_available
from app.utils.identifiers import (
    hash_identifier,
    mask_document_number,
    ocr_candidates,
    validate_document_number,
    verhoeff_check_digit,
    verhoeff_valid,
)

WEIGHTS = {"liveness_agent": .25, "document_agent": .25, "identity_agent": .2, "device_agent": .15, "graph_agent": .15}


# ------------------------------------------------------------ identifiers
def test_verhoeff_roundtrip():
    body = "52819047361"
    full = body + verhoeff_check_digit(body)
    assert verhoeff_valid(full)
    assert not verhoeff_valid(full[:-1] + str((int(full[-1]) + 1) % 10))


def test_document_validation_and_masking():
    assert validate_document_number("pan", "ABCPE1234F")[0]
    assert not validate_document_number("pan", "ABC1234567")[0]
    assert mask_document_number("pan", "ABCPE1234F") == "XXXXXX234F"
    assert mask_document_number("aadhaar", "528190473618").startswith("XXXX XXXX")


def test_ocr_candidates_recover_confusions():
    assert "BXQPM4821K" in ocr_candidates("pan", "BKQPM4821K")
    assert "ABCPE1234F" in ocr_candidates("pan", "ABCPE12З4F".replace("З", "3"))
    assert "ID7K2M9Q4T" in ocr_candidates("generic", "ID7K2M9Q4TT")


# ------------------------------------------------------------ assets
@pytest.fixture(scope="module")
def assets(tmp_path_factory) -> dict[str, Path]:
    out = tmp_path_factory.mktemp("assets")
    rng = random.Random(7)
    faces = sl.base_faces()
    person = {"full_name": "Ananya Sharma", "dob_display": "14/03/1994", "document_number": "ABCPS1234K",
              "father_name": "Ravi Sharma"}
    img, layout = sl.render_document("pan", person, sl.jitter_portrait(faces["astronaut"], rng, (250, 312)), rng)
    genuine = sl.capture_document(img, rng)
    (out / "doc.jpg").write_bytes(genuine)
    (out / "doc_tampered.jpg").write_bytes(sl.tamper_document(genuine, layout, "Name", "ANANYA VERMA", rng))
    selfie = sl.make_selfie(faces["astronaut"], rng)
    cv2.imwrite(str(out / "selfie.jpg"), selfie)
    cv2.imwrite(str(out / "replay.jpg"), sl.screen_replay(selfie, rng))
    cv2.imwrite(str(out / "other.jpg"), sl.make_selfie(faces["grace_hopper"], rng))
    cv2.imwrite(str(out / "blurry.jpg"), sl.make_blurry(selfie))
    sl.write_video(out / "genuine_video.mp4", sl.genuine_video(faces["astronaut"], rng))
    sl.write_video(out / "replay_video.mp4", sl.replay_video(faces["astronaut"], rng))
    return {p.stem: p for p in out.iterdir()}


def ctx(**kw) -> AgentContext:
    app = ApplicantView("APL-T", "Ananya Sharma", "1994-03-14", "9999999999", "a@example.com", "pan",
                        hash_identifier("document", "ABCPS1234K"), "XXXXXX234K")
    return AgentContext(session_id="SES-T", applicant=app, db=None, **{k: str(v) for k, v in kw.items()})


# ------------------------------------------------------------ agents
@pytest.mark.skipif(not ocr_available(), reason="tesseract not installed")
def test_document_agent_genuine_vs_tampered(assets):
    g = DocumentAgent().run(ctx(document_path=assets["doc"]))
    t = DocumentAgent().run(ctx(document_path=assets["doc_tampered"]))
    assert g.risk_score < 35 and g.status == "clear"
    assert t.risk_score >= 70 and "full_name" in t.details["suspicious_fields"]
    assert g.details["extracted_fields"]["full_name"] == "ANANYA SHARMA"
    assert g.details["extracted_fields"]["document_number"].startswith("XXXX")  # masked
    kinds = {e.kind for e in t.evidence}
    assert {"heuristic", "rule", "model_prediction"} <= kinds


def test_ela_returns_heatmap(assets):
    ela, heat = ela_analysis(assets["doc"].read_bytes())
    assert ela.shape[:2] == heat.shape[:2] and heat.shape[2] == 3


@pytest.mark.skipif(not ocr_available(), reason="tesseract not installed")
def test_identity_agent_match_and_mismatch(assets):
    c = ctx(document_path=assets["doc"], selfie_path=assets["selfie"])
    DocumentAgent().run(c)
    r = IdentityAgent().run(c)
    assert r.details["fields"]["full_name"]["status"] == "match"
    assert r.details["face"]["status"] == "match"
    assert r.risk_score < 20
    c2 = ctx(document_path=assets["doc"], selfie_path=assets["other"])
    DocumentAgent().run(c2)
    r2 = IdentityAgent().run(c2)
    assert r2.details["face"]["status"] == "mismatch"
    assert r2.risk_score >= 60


def test_liveness_agent_selfie_and_video(assets):
    assert LivenessAgent().run(ctx(selfie_path=assets["selfie"])).risk_score < 30
    replay = LivenessAgent().run(ctx(selfie_path=assets["replay"]))
    assert replay.status not in ("error", "unavailable"), replay.reasons + [str(replay.details)]
    assert replay.details["replay_risk"] >= 50
    assert all(e.kind != "model_prediction" or e.signal in ("face_detection", "deepfake_classifier", "identity_consistency")
               for e in replay.evidence)
    blurry = LivenessAgent().run(ctx(selfie_path=assets["blurry"]))
    assert blurry.details["quality_problem"] and blurry.status == "inconclusive"
    gv = LivenessAgent().run(ctx(video_path=assets["genuine_video"]))
    rv = LivenessAgent().run(ctx(video_path=assets["replay_video"]))
    assert gv.risk_score < 30 < 60 <= rv.risk_score
    assert rv.details["video"]["frames_analysed"] >= 4


def test_agent_missing_input_is_unavailable_not_fraud():
    r = LivenessAgent().run(ctx())
    assert r.status == "unavailable" and r.risk_score == 0 and r.confidence == 0


def test_agent_failure_is_isolated(tmp_path):
    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"not an image")
    r = DocumentAgent().run(ctx(document_path=bad))
    assert r.status in ("unavailable", "error") and r.risk_score == 0


# ------------------------------------------------------------ fusion/policy
def R(name, risk, conf=0.8, status=None, **details) -> AgentResult:
    from app.schemas.agent import status_from_risk
    return AgentResult(agent_name=name, risk_score=risk, confidence=conf, status=status or status_from_risk(risk, conf),
                       model_version="t", details=details)


def all_clear(**over):
    base = {n: R(n, 5) for n in WEIGHTS}
    base.update(over)
    return base


def test_bands():
    assert [band(s) for s in (0, 24.9, 25, 44, 45, 64, 65, 79, 80, 100)] == [
        "approve", "approve", "recapture", "recapture", "live_verification", "live_verification",
        "human_review", "human_review", "reject", "reject"]


def test_clean_session_approves():
    res = all_clear()
    d = decide(fuse(res, WEIGHTS), res)
    assert d.decision == "approve" and d.final_score < 25


def test_single_strong_signal_cannot_reject():
    res = all_clear(document_agent=R("document_agent", 99, 0.9))
    d = decide(fuse(res, WEIGHTS), res)
    assert d.decision == "human_review" and d.final_score <= 79


def test_multiple_independent_signals_reject():
    res = all_clear(document_agent=R("document_agent", 90), identity_agent=R("identity_agent", 85))
    d = decide(fuse(res, WEIGHTS), res)
    assert d.decision == "reject"
    assert any(o.rule == "MULTIPLE_INDEPENDENT_INDICATORS" for o in d.overrides)


def test_agent_failure_not_fraud_evidence():
    res = all_clear(document_agent=R("document_agent", 0, 0, status="error"))
    f = fuse(res, WEIGHTS)
    d = decide(f, res)
    assert "document_agent" in f.failed
    assert d.decision == "recapture"  # missing critical evidence -> recapture, never reject
    assert d.final_score < 45


def test_low_quality_triggers_recapture():
    res = all_clear(liveness_agent=R("liveness_agent", 30, 0.3, status="inconclusive", quality_problem=True))
    assert decide(fuse(res, WEIGHTS), res).decision == "recapture"


def test_replay_requires_live_verification_and_challenge_adjusts():
    res = all_clear(liveness_agent=R("liveness_agent", 75, 0.6))
    assert decide(fuse(res, WEIGHTS), res).decision == "live_verification"
    passed = R("challenge_agent", 5, 0.8, outcome="passed", simulated=False)
    d = decide(fuse(res, WEIGHTS, passed), res, passed)
    assert d.decision == "approve"
    failed = R("challenge_agent", 85, 0.6, outcome="failed", simulated=False)
    assert decide(fuse(res, WEIGHTS, failed), res, failed).decision in ("human_review", "reject")
    simulated = R("challenge_agent", 30, 0.25, outcome="passed", simulated=True)
    assert decide(fuse(res, WEIGHTS, simulated), res, simulated).decision == "human_review"


def test_contributions_sum_to_base_score():
    res = all_clear(document_agent=R("document_agent", 60), device_agent=R("device_agent", 40))
    f = fuse(res, WEIGHTS)
    assert abs(sum(c.contribution for c in f.contributions) - f.base_score) < 0.05
