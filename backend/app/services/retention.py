"""Configurable data retention: purge live sessions older than the retention window."""
from __future__ import annotations

import logging
import shutil
from datetime import timedelta

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import OnboardingSession, utcnow
from app.services.audit import audit

log = logging.getLogger("sentinel.retention")


def purge_expired(db: Session, include_synthetic: bool = False) -> int:
    days = get_settings().retention_days
    if days <= 0:
        return 0
    cutoff = utcnow() - timedelta(days=days)
    q = db.query(OnboardingSession).filter(OnboardingSession.created_at < cutoff)
    if not include_synthetic:
        q = q.filter(OnboardingSession.source == "live")
    count = 0
    for s in q.all():
        shutil.rmtree(get_settings().upload_dir / s.id, ignore_errors=True)
        db.delete(s.applicant)
        count += 1
    if count:
        audit(db, "retention_purge", "system", None, purged_sessions=count, retention_days=days)
        log.info("Purged %d sessions older than %d days", count, days)
    db.commit()
    return count
