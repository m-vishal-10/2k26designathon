"""Session creation and background verification execution."""
from __future__ import annotations

import logging
import threading
from datetime import datetime

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Applicant, DeviceRecord, OnboardingSession, VerificationChallenge
from app.orchestrator.engine import Orchestrator
from app.schemas.api import OnboardingCreate
from app.services.audit import audit
from app.utils.identifiers import hash_identifier, mask_document_number, normalise_document_number, normalise_phone

log = logging.getLogger("sentinel.verification")
_running: set[str] = set()
_lock = threading.Lock()


def create_session(db: Session, payload: OnboardingCreate, source: str = "live", created_at: datetime | None = None,
                   scenario: str | None = None, ground_truth: tuple[str, str] | None = None,
                   synthetic_device: bool = True) -> OnboardingSession:
    a = payload.applicant
    number = normalise_document_number(a.document_type, a.document_number)
    applicant = Applicant(
        full_name=a.full_name.strip(), date_of_birth=a.date_of_birth.isoformat(), phone=a.phone.strip(),
        email=a.email.lower(), document_type=a.document_type,
        document_number_hash=hash_identifier("document", number),
        document_number_masked=mask_document_number(a.document_type, number),
        phone_hash=hash_identifier("phone", normalise_phone(a.phone)), email_hash=hash_identifier("email", a.email.lower()))
    if created_at:
        applicant.created_at = applicant.updated_at = created_at
    db.add(applicant)
    db.flush()
    sess = OnboardingSession(applicant_id=applicant.id, status="created", source=source, scenario=scenario,
                             progress={"phase": "created", "agents": {}})
    if ground_truth:
        sess.ground_truth_label, sess.ground_truth_type = ground_truth
    if created_at:
        sess.created_at = sess.updated_at = created_at
    db.add(sess)
    db.flush()
    dev = DeviceRecord(session_id=sess.id, applicant_id=applicant.id, device_id=payload.device.device_id.strip(),
                       ip_address=payload.device.ip_address, user_agent=payload.device.user_agent,
                       meta=payload.device.metadata, is_synthetic=synthetic_device)
    if created_at:
        dev.created_at = dev.updated_at = created_at
    db.add(dev)
    audit(db, "session_created", "applicant", sess.id, source=source, document_type=a.document_type)
    db.flush()
    return sess


def run_verification(session_id: str) -> None:
    """Run the orchestrator in its own DB session (background thread)."""
    with _lock:
        if session_id in _running:
            return
        _running.add(session_id)
    db = SessionLocal()
    try:
        Orchestrator(db, session_id).run()
    except Exception:  # noqa: BLE001
        log.exception("Verification failed for %s", session_id)
        db.rollback()
        s = db.get(OnboardingSession, session_id)
        if s:
            s.status = "failed"
            s.progress = {**(s.progress or {}), "phase": "failed", "error": "Internal orchestration error"}
            audit(db, "verification_failed", "orchestrator", session_id)
            db.commit()
    finally:
        db.close()
        with _lock:
            _running.discard(session_id)


def start_verification_thread(session_id: str) -> None:
    threading.Thread(target=run_verification, args=(session_id,), daemon=True, name=f"verify-{session_id}").start()


def submit_challenge(db: Session, session_id: str, challenge: VerificationChallenge, mode: str,
                     frames: list[list[str]], transcript: str | None, simulated_outcome: str | None) -> OnboardingSession:
    return Orchestrator(db, session_id).submit_challenge(challenge, mode, frames, transcript, simulated_outcome)
