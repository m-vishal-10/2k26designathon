"""Graph, analytics, reports, challenge, evidence files, demo scenarios and system status."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import current_reviewer, get_db, require_role
from app.config import BACKEND_DIR, Reviewer, get_settings
from app.models import Document, OnboardingSession, VerificationChallenge, utcnow
from app.orchestrator.engine import AGENTS, CHALLENGE_AGENT, OrchestrationError, latest_challenge
from app.reports.builder import build_json_report, build_pdf_report
from app.schemas.api import ChallengeGenerate, ChallengeSubmit
from app.services import analytics as analytics_service
from app.services.audit import audit
from app.services.face_service import get_face_service
from app.services.graph_service import graph_payload
from app.services.ocr_service import engine_version, ocr_available
from app.services.serializers import challenge_payload, session_summary
from app.services.verification import submit_challenge

router = APIRouter(prefix="/api", tags=["platform"])
DEMO_DIR = BACKEND_DIR / "data" / "demo"


def _session(db: Session, session_id: str) -> OnboardingSession:
    s = db.get(OnboardingSession, session_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return s


# ------------------------------------------------------------------ graph
@router.get("/graph", tags=["graph"])
def graph(min_cluster_size: int = 2, db: Session = Depends(get_db), _: Reviewer = Depends(require_role("analyst"))):
    payload = graph_payload(db, min_cluster_size=max(2, min_cluster_size))
    sessions = {n["session_id"] for n in payload["nodes"] if n.get("type") == "applicant"}
    lookup = {s.id: session_summary(s) for s in db.query(OnboardingSession).filter(OnboardingSession.id.in_(sessions))}
    for n in payload["nodes"]:
        if n.get("type") == "applicant":
            n["summary"] = lookup.get(n.get("session_id"))
    return payload


# -------------------------------------------------------------- analytics
@router.get("/analytics", tags=["analytics"])
def analytics(db: Session = Depends(get_db), _: Reviewer = Depends(require_role("analyst"))):
    return {"dashboard": analytics_service.dashboard(db), "evaluation": analytics_service.evaluation(db)}


# ---------------------------------------------------------------- reports
@router.get("/reports/{session_id}/json", tags=["reports"])
def report_json(session_id: str, db: Session = Depends(get_db), reviewer: Reviewer = Depends(require_role("analyst"))):
    s = _session(db, session_id)
    data = build_json_report(db, s, reviewer.reviewer_id)
    audit(db, "report_generated", reviewer.reviewer_id, s.id, format="json")
    db.commit()
    return Response(json.dumps(data, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="sentinel_{s.id}.json"'})


@router.get("/reports/{session_id}/pdf", tags=["reports"])
def report_pdf(session_id: str, db: Session = Depends(get_db), reviewer: Reviewer = Depends(require_role("analyst"))):
    s = _session(db, session_id)
    if not s.assessments:
        raise HTTPException(status.HTTP_409_CONFLICT, "Session has not been verified yet")
    pdf = build_pdf_report(db, s, reviewer.reviewer_id)
    audit(db, "report_generated", reviewer.reviewer_id, s.id, format="pdf")
    db.commit()
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="sentinel_{s.id}.pdf"'})


# -------------------------------------------------------------- challenge
@router.post("/challenge/generate", tags=["challenge"])
def challenge_generate(body: ChallengeGenerate, db: Session = Depends(get_db)):
    """Return the active challenge for a session awaiting one, or issue a fresh one if it expired."""
    s = _session(db, body.session_id)
    if s.status != "awaiting_challenge":
        raise HTTPException(status.HTTP_409_CONFLICT, "Session is not awaiting an adaptive challenge")
    ch = latest_challenge(db, s.id)
    if ch is None or ch.status != "issued" or utcnow() > ch.expires_at:
        from app.agents.challenge_agent import issue_challenge
        reasons = ch.trigger_reasons if ch else ["Re-issued challenge"]
        ch = issue_challenge(db, s.id, reasons)
        audit(db, "challenge_reissued", "challenge_agent", s.id, challenge_id=ch.id)
        db.commit()
    return challenge_payload(ch)


@router.post("/challenge/{session_id}/submit", tags=["challenge"])
def challenge_submit(session_id: str, body: ChallengeSubmit, db: Session = Depends(get_db)):
    s = _session(db, session_id)
    ch = db.get(VerificationChallenge, body.challenge_id)
    if ch is None or ch.session_id != s.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Challenge not found for this session")
    if ch.status != "issued":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Challenge already {ch.status}")
    if body.mode == "simulated" and body.simulated_outcome is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "simulated_outcome is required in simulated mode")
    if body.mode == "live_camera" and not body.frames:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "frames are required in live_camera mode")
    try:
        s = submit_challenge(db, session_id, ch, body.mode, body.frames, body.spoken_transcript, body.simulated_outcome)
    except OrchestrationError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.refresh(ch)
    return {"session_id": s.id, "status": s.status, "decision": s.decision, "risk_score": s.risk_score,
            "challenge": challenge_payload(ch)}


# ---------------------------------------------------------- evidence files
@router.get("/files/{document_id}", tags=["evidence"])
def evidence_file(document_id: str, db: Session = Depends(get_db), reviewer: Reviewer = Depends(require_role("analyst"))):
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evidence not found")
    path = Path(doc.path).resolve()
    if get_settings().upload_dir.resolve() not in path.parents or not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evidence not available")
    return FileResponse(path, media_type=doc.mime_type, headers={"Cache-Control": "private, max-age=300"})


# ------------------------------------------------------------ demo assets
@router.get("/demo/scenarios", tags=["demo"])
def demo_scenarios():
    manifest = DEMO_DIR / "scenarios.json"
    if not manifest.exists():
        return {"scenarios": [], "message": "Run scripts/generate_demo_cases.py"}
    data = json.loads(manifest.read_text())
    for sc in data["scenarios"]:
        sc["files"] = {k: f"/api/demo/files/{v}" for k, v in sc["files"].items()}
    return data


@router.get("/demo/files/{name}", tags=["demo"])
def demo_file(name: str):
    path = (DEMO_DIR / name).resolve()
    if DEMO_DIR.resolve() not in path.parents or not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demo file not found")
    return FileResponse(path)


# ----------------------------------------------------------------- system
@router.get("/auth/me", tags=["auth"])
def whoami(reviewer: Reviewer = Depends(current_reviewer)):
    return {"reviewer_id": reviewer.reviewer_id, "role": reviewer.role, "display_name": reviewer.display_name}


@router.get("/system/status", tags=["system"])
def system_status():
    fs = get_face_service()
    settings = get_settings()
    from app.agents.liveness_agent import _get_classifier
    clf = _get_classifier()
    return {
        "weights": settings.risk_weights,
        "capabilities": [
            {"name": "Face detection & landmarks", "available": fs.available, "kind": "model_prediction",
             "detail": fs.detector_version if fs.available else fs.error},
            {"name": "Face embeddings (face match)", "available": fs.available, "kind": "model_prediction",
             "detail": fs.recognizer_version if fs.available else fs.error},
            {"name": "OCR", "available": ocr_available(), "kind": "model_prediction", "detail": engine_version()},
            {"name": "Deepfake classifier", "available": clf.net is not None, "kind": "model_prediction",
             "detail": clf.name or "Not configured (SENTINEL_DEEPFAKE_MODEL); heuristic indicators only"},
            {"name": "Replay / moiré / splice indicators", "available": True, "kind": "heuristic",
             "detail": "FFT, bezel, glare, colour cast, noise consistency, motion statistics"},
            {"name": "Error Level Analysis & metadata", "available": True, "kind": "heuristic", "detail": "Luminance ELA q90"},
            {"name": "Device & network intelligence", "available": True, "kind": "rule",
             "detail": "Synthetic device/IP metadata only — no external device-intelligence feed"},
            {"name": "Government ID database verification", "available": False, "kind": "unavailable",
             "detail": "Not implemented; format and checksum validation only"},
        ],
        "agents": [{"name": n, "version": a.model_version(), "description": a.description} for n, a in AGENTS.items()]
        + [{"name": CHALLENGE_AGENT.name, "version": CHALLENGE_AGENT.model_version(), "description": CHALLENGE_AGENT.description}],
        "limits": {"max_image_mb": settings.max_image_mb, "max_video_mb": settings.max_video_mb,
                   "challenge_ttl_seconds": settings.challenge_ttl_seconds, "retention_days": settings.retention_days},
    }
