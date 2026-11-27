"""SQLAlchemy ORM entities (10 tables required by the spec)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Applicant(TimestampMixin, Base):
    __tablename__ = "applicants"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("APL"))
    full_name: Mapped[str] = mapped_column(String(200))
    date_of_birth: Mapped[str] = mapped_column(String(10))  # ISO yyyy-mm-dd
    phone: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(200))
    document_type: Mapped[str] = mapped_column(String(32))
    # Document numbers are never stored in clear text: salted hash + masked form.
    document_number_hash: Mapped[str] = mapped_column(String(64), index=True)
    document_number_masked: Mapped[str] = mapped_column(String(32))
    phone_hash: Mapped[str] = mapped_column(String(64), index=True)
    email_hash: Mapped[str] = mapped_column(String(64), index=True)

    sessions: Mapped[list[OnboardingSession]] = relationship(back_populates="applicant")


class OnboardingSession(TimestampMixin, Base):
    __tablename__ = "onboarding_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("SES"))
    applicant_id: Mapped[str] = mapped_column(ForeignKey("applicants.id", ondelete="CASCADE"), index=True)
    # created | evidence_uploaded | running | awaiting_challenge | completed | failed
    status: Mapped[str] = mapped_column(String(32), default="created")
    # pending_review | approved | rejected | recapture_requested | live_verification | none
    review_status: Mapped[str] = mapped_column(String(32), default="none")
    decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    risk_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_quality: Mapped[float | None] = mapped_column(Float, nullable=True)
    primary_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    progress: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    trace: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(16), default="live")  # live | synthetic
    scenario: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ground_truth_label: Mapped[str | None] = mapped_column(String(16), nullable=True)  # genuine | fraud
    ground_truth_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    applicant: Mapped[Applicant] = relationship(back_populates="sessions")
    documents: Mapped[list[Document]] = relationship(back_populates="session", cascade="all, delete-orphan")
    agent_results: Mapped[list[AgentResultRecord]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="AgentResultRecord.created_at")
    assessments: Mapped[list[RiskAssessment]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="RiskAssessment.version")
    device_records: Mapped[list[DeviceRecord]] = relationship(back_populates="session", cascade="all, delete-orphan")
    reviewer_actions: Mapped[list[ReviewerAction]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="ReviewerAction.created_at")
    challenges: Mapped[list[VerificationChallenge]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="VerificationChallenge.issued_at")


class Document(TimestampMixin, Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("DOC"))
    session_id: Mapped[str] = mapped_column(ForeignKey("onboarding_sessions.id", ondelete="CASCADE"), index=True)
    # id_document | selfie | video | ela_heatmap | evidence_frame | face_crop | doc_face
    kind: Mapped[str] = mapped_column(String(32))
    path: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    session: Mapped[OnboardingSession] = relationship(back_populates="documents")


class AgentResultRecord(TimestampMixin, Base):
    __tablename__ = "agent_results"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("AGR"))
    session_id: Mapped[str] = mapped_column(ForeignKey("onboarding_sessions.id", ondelete="CASCADE"), index=True)
    agent_name: Mapped[str] = mapped_column(String(64))
    phase: Mapped[str] = mapped_column(String(32), default="initial")  # initial | adaptive | reassessment
    risk_score: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32))
    evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    reasons: Mapped[list[Any]] = mapped_column(JSON, default=list)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    execution_time_ms: Mapped[float] = mapped_column(Float, default=0)
    model_version: Mapped[str] = mapped_column(String(128))

    session: Mapped[OnboardingSession] = relationship(back_populates="agent_results")


class RiskAssessment(TimestampMixin, Base):
    __tablename__ = "risk_assessments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("RSK"))
    session_id: Mapped[str] = mapped_column(ForeignKey("onboarding_sessions.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    stage: Mapped[str] = mapped_column(String(32), default="initial")  # initial | reassessment | final
    base_score: Mapped[float] = mapped_column(Float)
    final_score: Mapped[float] = mapped_column(Float)
    decision: Mapped[str] = mapped_column(String(32))
    evidence_quality: Mapped[float] = mapped_column(Float)
    contributions: Mapped[list[Any]] = mapped_column(JSON, default=list)
    overrides: Mapped[list[Any]] = mapped_column(JSON, default=list)
    explanation: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    weights: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_final: Mapped[bool] = mapped_column(Boolean, default=False)

    session: Mapped[OnboardingSession] = relationship(back_populates="assessments")


class DeviceRecord(TimestampMixin, Base):
    __tablename__ = "device_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("DEV"))
    session_id: Mapped[str] = mapped_column(ForeignKey("onboarding_sessions.id", ondelete="CASCADE"), index=True)
    applicant_id: Mapped[str] = mapped_column(ForeignKey("applicants.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[str] = mapped_column(String(128))
    ip_address: Mapped[str] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)

    session: Mapped[OnboardingSession] = relationship(back_populates="device_records")


class IdentityRelationship(TimestampMixin, Base):
    __tablename__ = "identity_relationships"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("REL"))
    session_id: Mapped[str] = mapped_column(ForeignKey("onboarding_sessions.id", ondelete="CASCADE"), index=True)
    source_applicant_id: Mapped[str] = mapped_column(ForeignKey("applicants.id", ondelete="CASCADE"), index=True)
    target_applicant_id: Mapped[str] = mapped_column(ForeignKey("applicants.id", ondelete="CASCADE"), index=True)
    relation_type: Mapped[str] = mapped_column(String(32))  # device | ip | phone | email | document
    identifier_display: Mapped[str] = mapped_column(String(128))
    strength: Mapped[float] = mapped_column(Float, default=1.0)


class ReviewerAction(TimestampMixin, Base):
    __tablename__ = "reviewer_actions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("RVA"))
    session_id: Mapped[str] = mapped_column(ForeignKey("onboarding_sessions.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[str] = mapped_column(String(64))
    reviewer_role: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))  # approve | reject | request_verification | ...
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    previous_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str] = mapped_column(String(32))
    is_override: Mapped[bool] = mapped_column(Boolean, default=False)

    session: Mapped[OnboardingSession] = relationship(back_populates="reviewer_actions")


class AuditLog(TimestampMixin, Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("AUD"))
    session_id: Mapped[str | None] = mapped_column(
        ForeignKey("onboarding_sessions.id", ondelete="CASCADE"), nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(64))
    event_type: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class VerificationChallenge(TimestampMixin, Base):
    __tablename__ = "verification_challenges"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("CHL"))
    session_id: Mapped[str] = mapped_column(ForeignKey("onboarding_sessions.id", ondelete="CASCADE"), index=True)
    nonce: Mapped[str] = mapped_column(String(64), unique=True)
    actions: Mapped[list[Any]] = mapped_column(JSON, default=list)
    spoken_number: Mapped[str | None] = mapped_column(String(16), nullable=True)
    trigger_reasons: Mapped[list[Any]] = mapped_column(JSON, default=list)
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="issued")  # issued | passed | failed | expired
    validation_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)  # live_camera | simulated
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    session: Mapped[OnboardingSession] = relationship(back_populates="challenges")
