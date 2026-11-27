"""Onboarding session endpoints (applicant channel + results)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.config import get_settings
from app.models import Document, OnboardingSession
from app.schemas.api import OnboardingCreate, OnboardingCreated, UploadResponse, VerifyResponse
from app.services.audit import audit
from app.services.serializers import challenge_payload, session_detail
from app.services.storage import UploadError, store_upload
from app.services.verification import create_session, start_verification_thread

router = APIRouter(prefix="/api/onboarding", tags=["onboarding"])


def _session(db: Session, session_id: str) -> OnboardingSession:
    s = db.get(OnboardingSession, session_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return s


@router.post("/create", response_model=OnboardingCreated, status_code=status.HTTP_201_CREATED)
def create(payload: OnboardingCreate, db: Session = Depends(get_db)):
    s = create_session(db, payload)
    db.commit()
    return OnboardingCreated(session_id=s.id, applicant_id=s.applicant_id, status=s.status)


async def _upload(session_id: str, kind: str, file: UploadFile, db: Session) -> UploadResponse:
    s = _session(db, session_id)
    if s.status in ("running", "awaiting_challenge"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Evidence cannot change while verification is in progress")
    limit_mb = get_settings().max_video_mb if kind == "video" else get_settings().max_image_mb
    data = await file.read(int(limit_mb * 1024 * 1024) + 1)
    try:
        doc = store_upload(db, session_id, kind, data)
    except UploadError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    s.status = "evidence_uploaded"
    audit(db, "evidence_uploaded", "applicant", session_id, kind=kind, size_bytes=doc.size_bytes, sha256=doc.sha256)
    db.commit()
    return UploadResponse(session_id=session_id, document_id=doc.id, kind=kind, size_bytes=doc.size_bytes,
                          sha256=doc.sha256)


@router.post("/{session_id}/documents", response_model=UploadResponse)
async def upload_document(session_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    return await _upload(session_id, "id_document", file, db)


@router.post("/{session_id}/selfie", response_model=UploadResponse)
async def upload_selfie(session_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    return await _upload(session_id, "selfie", file, db)


@router.post("/{session_id}/video", response_model=UploadResponse)
async def upload_video(session_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    return await _upload(session_id, "video", file, db)


@router.post("/{session_id}/verify", response_model=VerifyResponse, status_code=status.HTTP_202_ACCEPTED)
def verify(session_id: str, db: Session = Depends(get_db)):
    s = _session(db, session_id)
    if s.status in ("running", "awaiting_challenge"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Verification already {s.status}")
    kinds = {d.kind for d in db.query(Document).filter_by(session_id=session_id)}
    if not kinds & {"id_document", "selfie", "video"}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Upload at least a document or a selfie first")
    s.status = "running"
    s.progress = {"phase": "queued", "agents": {}}
    db.commit()
    start_verification_thread(session_id)
    return VerifyResponse(session_id=session_id, status="running", message="Verification started")


@router.get("/{session_id}/status")
def get_status(session_id: str, db: Session = Depends(get_db)):
    s = _session(db, session_id)
    db.refresh(s)
    ch = s.challenges[-1] if s.challenges else None
    return {"session_id": s.id, "status": s.status, "progress": s.progress, "decision": s.decision,
            "risk_score": s.risk_score, "challenge": challenge_payload(ch) if s.status == "awaiting_challenge" else None}


@router.get("/{session_id}/results")
def get_results(session_id: str, db: Session = Depends(get_db), reviewer=Depends(require_role("analyst"))):
    s = _session(db, session_id)
    return session_detail(s, reviewer_view=True)
