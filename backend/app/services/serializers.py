"""Convert ORM objects to API payloads (masked, no file paths)."""
from __future__ import annotations

from app.models import Applicant, OnboardingSession, VerificationChallenge, utcnow
from app.orchestrator.policy import DECISION_LABELS
from app.utils.identifiers import mask_email, mask_phone

EVIDENCE_KINDS = ("id_document", "selfie", "video", "ela_heatmap", "ela_annotated", "evidence_frame", "face_crop", "doc_face")


def iso(dt) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def risk_category(score: float | None) -> str:
    if score is None:
        return "unscored"
    if score >= 80:
        return "critical"
    if score >= 65:
        return "high"
    if score >= 45:
        return "elevated"
    if score >= 25:
        return "moderate"
    return "low"


def applicant_payload(a: Applicant, full: bool = False) -> dict:
    out = {"applicant_id": a.id, "full_name": a.full_name, "date_of_birth": a.date_of_birth,
           "document_type": a.document_type, "document_number": a.document_number_masked,
           "phone": mask_phone(a.phone), "email": mask_email(a.email)}
    if full:  # reviewers may see contact details; document numbers always stay masked
        out.update({"phone": a.phone, "email": a.email})
    return out


def challenge_payload(ch: VerificationChallenge | None) -> dict | None:
    if ch is None:
        return None
    return {"challenge_id": ch.id, "status": "expired" if ch.status == "issued" and utcnow() > ch.expires_at else ch.status,
            "actions": ch.actions, "spoken_number": ch.spoken_number, "trigger_reasons": ch.trigger_reasons,
            "issued_at": iso(ch.issued_at), "expires_at": iso(ch.expires_at), "validation_mode": ch.validation_mode,
            "result": ch.result, "submitted_at": iso(ch.submitted_at)}


def session_summary(s: OnboardingSession) -> dict:
    return {"session_id": s.id, "applicant_name": s.applicant.full_name, "applicant_id": s.applicant_id,
            "status": s.status, "decision": s.decision, "decision_label": DECISION_LABELS.get(s.decision or "", None),
            "review_status": s.review_status, "risk_score": s.risk_score, "risk_category": risk_category(s.risk_score),
            "primary_reason": s.primary_reason, "submitted_at": iso(s.created_at), "completed_at": iso(s.completed_at),
            "source": s.source, "scenario": s.scenario, "document_type": s.applicant.document_type}


def session_detail(s: OnboardingSession, reviewer_view: bool = False) -> dict:
    final = next((a for a in reversed(s.assessments) if a.is_final), s.assessments[-1] if s.assessments else None)
    dev = s.device_records[0] if s.device_records else None
    out = session_summary(s)
    out.update({
        "applicant": applicant_payload(s.applicant, full=reviewer_view),
        "device": {"device_id": dev.device_id, "ip_address": dev.ip_address, "user_agent": dev.user_agent,
                   "metadata": dev.meta, "synthetic_metadata": dev.is_synthetic} if dev else None,
        "evidence_quality": s.evidence_quality,
        "verification_ms": s.verification_ms,
        "progress": s.progress,
        "trace": s.trace,
        "agent_results": [{
            "id": r.id, "agent_name": r.agent_name, "phase": r.phase, "risk_score": r.risk_score,
            "confidence": r.confidence, "status": r.status, "evidence": r.evidence, "reasons": r.reasons,
            "details": r.details, "execution_time_ms": r.execution_time_ms, "model_version": r.model_version,
            "created_at": iso(r.created_at)} for r in s.agent_results],
        "assessments": [{
            "id": a.id, "version": a.version, "stage": a.stage, "base_score": a.base_score, "final_score": a.final_score,
            "decision": a.decision, "decision_label": DECISION_LABELS.get(a.decision), "evidence_quality": a.evidence_quality,
            "contributions": a.contributions, "overrides": a.overrides, "explanation": a.explanation,
            "weights": a.weights, "is_final": a.is_final, "created_at": iso(a.created_at)} for a in s.assessments],
        "final_assessment_id": final.id if final else None,
        "evidence_files": [{"document_id": d.id, "kind": d.kind, "mime_type": d.mime_type, "size_bytes": d.size_bytes,
                            "sha256": d.sha256, "meta": d.meta, "created_at": iso(d.created_at)}
                           for d in s.documents if d.kind in EVIDENCE_KINDS],
        "challenges": [challenge_payload(c) for c in s.challenges],
        "reviewer_actions": [{"id": r.id, "reviewer_id": r.reviewer_id, "reviewer_role": r.reviewer_role,
                              "action": r.action, "reason": r.reason, "previous_decision": r.previous_decision,
                              "new_status": r.new_status, "is_override": r.is_override, "created_at": iso(r.created_at)}
                             for r in s.reviewer_actions],
        "ground_truth": {"label": s.ground_truth_label, "type": s.ground_truth_type} if s.source == "synthetic" else None,
    })
    return out
