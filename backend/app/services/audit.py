"""Audit trail helper. Details must never contain raw document numbers or images."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.models import AuditLog

log = logging.getLogger("sentinel.audit")


def audit(db: Session, event_type: str, actor: str, session_id: str | None = None, **details) -> AuditLog:
    entry = AuditLog(session_id=session_id, actor=actor, event_type=event_type, details=details)
    db.add(entry)
    log.info("audit event=%s actor=%s session=%s", event_type, actor, session_id)
    return entry
