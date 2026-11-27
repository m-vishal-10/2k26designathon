"""Human reviewer queue, investigation view and decisions."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import ROLE_RANK, get_db, require_role
from app.config import Reviewer
from app.models import AuditLog, OnboardingSession, ReviewerAction
from app.schemas.api import ReviewDecision
from app.services.audit import audit
from app.services.serializers import iso, session_detail, session_summary

router = APIRouter(prefix="/api/review", tags=["review"])

FILTERS = {
    "all": None,
    "high_risk": lambda q: q.filter(OnboardingSession.risk_score >= 65),
    "pending_review": lambda q: q.filter(OnboardingSession.review_status.in_(("pending_review", "live_verification"))),
    "recapture_requested": lambda q: q.filter(OnboardingSession.review_status == "recapture_requested"),
    "approved": lambda q: q.filter(OnboardingSession.review_status == "approved"),
    "rejected": lambda q: q.filter(OnboardingSession.review_status == "rejected"),
}
SORTS = {
    "risk_score": OnboardingSession.risk_score,
    "submitted_at": OnboardingSession.created_at,
    "applicant_name": None,
}
ACTION_STATUS = {
    "approve": "approved", "reject": "rejected", "request_verification": "live_verification",
    "request_recapture": "recapture_requested", "send_to_review": "pending_review",
}


@router.get("/queue")
def queue(filter: Literal["all", "high_risk", "pending_review", "recapture_requested", "approved", "rejected"] = "all",
          sort: Literal["risk_score", "submitted_at", "applicant_name"] = "risk_score",
          order: Literal["asc", "desc"] = "desc", search: str | None = Query(default=None, max_length=80),
          source: Literal["all", "live", "synthetic"] = "all", limit: int = Query(default=100, le=500),
          offset: int = 0, db: Session = Depends(get_db), reviewer: Reviewer = Depends(require_role("analyst"))):
    q = db.query(OnboardingSession).filter(OnboardingSession.status.in_(("completed", "awaiting_challenge")))
    if FILTERS[filter]:
        q = FILTERS[filter](q)
    if source != "all":
        q = q.filter(OnboardingSession.source == source)
    if search:
        from app.models import Applicant
        like = f"%{search}%"
        q = q.join(Applicant).filter(or_(Applicant.full_name.ilike(like), OnboardingSession.id.ilike(like)))
    rows = q.all()
    key = {"risk_score": lambda s: s.risk_score or 0, "submitted_at": lambda s: s.created_at,
           "applicant_name": lambda s: s.applicant.full_name.lower()}[sort]
    rows.sort(key=key, reverse=(order == "desc"))
    counts = {name: (fn(db.query(OnboardingSession).filter(
        OnboardingSession.status.in_(("completed", "awaiting_challenge")))) if fn else
        db.query(OnboardingSession).filter(OnboardingSession.status.in_(("completed", "awaiting_challenge")))).count()
        for name, fn in FILTERS.items()}
    return {"total": len(rows), "counts": counts, "items": [session_summary(s) for s in rows[offset:offset + limit]]}


@router.get("/{session_id}")
def investigation(session_id: str, db: Session = Depends(get_db), reviewer: Reviewer = Depends(require_role("analyst"))):
    s = db.get(OnboardingSession, session_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    audit(db, "case_viewed", reviewer.reviewer_id, session_id)
    db.commit()
    detail = session_detail(s, reviewer_view=True)
    detail["audit_log"] = [{"id": a.id, "actor": a.actor, "event_type": a.event_type, "details": a.details,
                            "created_at": iso(a.created_at)}
                           for a in db.query(AuditLog).filter_by(session_id=session_id).order_by(AuditLog.created_at)]
    return detail


@router.post("/{session_id}/decision")
def decide(session_id: str, body: ReviewDecision, db: Session = Depends(get_db),
           reviewer: Reviewer = Depends(require_role("reviewer"))):
    s = db.get(OnboardingSession, session_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    if s.status not in ("completed", "awaiting_challenge"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Session has not finished automated verification")
    new_status = ACTION_STATUS[body.action]
    automated = s.decision
    # Override = a final outcome that goes against the automated recommendation's direction.
    is_override = (body.action == "approve" and automated != "approve") or \
                  (body.action == "reject" and automated in ("approve", "recapture", "live_verification"))
    if is_override and not (body.reason and len(body.reason.strip()) >= 10):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "A reason of at least 10 characters is required to override the automated decision")
    if body.action == "approve" and automated == "reject" and ROLE_RANK[reviewer.role] < ROLE_RANK["senior_reviewer"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Approving a high-risk rejection candidate requires a senior reviewer")
    action = ReviewerAction(session_id=s.id, reviewer_id=reviewer.reviewer_id, reviewer_role=reviewer.role,
                            action=body.action, reason=(body.reason or "").strip() or None,
                            previous_decision=automated, new_status=new_status, is_override=bool(is_override))
    db.add(action)
    previous_status = s.review_status
    s.review_status = new_status
    audit(db, "reviewer_decision", reviewer.reviewer_id, s.id, action=body.action, previous_status=previous_status,
          new_status=new_status, automated_decision=automated, override=bool(is_override))
    db.commit()
    return {"session_id": s.id, "review_status": s.review_status, "action_id": action.id,
            "is_override": bool(is_override), "reviewer_id": reviewer.reviewer_id, "created_at": iso(action.created_at)}
