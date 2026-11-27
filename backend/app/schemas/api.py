"""Request/response schemas for the REST API."""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

DocumentType = Literal["pan", "aadhaar", "generic"]


class ApplicantCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    date_of_birth: date
    phone: str = Field(min_length=7, max_length=20)
    email: EmailStr
    document_type: DocumentType
    document_number: str = Field(min_length=4, max_length=32)


class DeviceInfo(BaseModel):
    device_id: str = Field(min_length=3, max_length=128)
    ip_address: str = Field(min_length=3, max_length=64)
    user_agent: str | None = Field(default=None, max_length=300)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("ip_address")
    @classmethod
    def _ip(cls, v: str) -> str:
        v = v.strip()
        ipv4 = re.fullmatch(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})", v)
        if ipv4 and all(0 <= int(p) <= 255 for p in ipv4.groups()):
            return v
        if ":" in v and re.fullmatch(r"[0-9a-fA-F:]+", v):
            return v
        raise ValueError("ip_address must be a valid IPv4 or IPv6 address")


class OnboardingCreate(BaseModel):
    applicant: ApplicantCreate
    device: DeviceInfo

    @field_validator("applicant")
    @classmethod
    def _dob_reasonable(cls, v: ApplicantCreate) -> ApplicantCreate:
        today = date.today()
        age = (today - v.date_of_birth).days / 365.25
        if age < 0 or age > 120:
            raise ValueError("date_of_birth is not plausible")
        return v

    @field_validator("applicant")
    @classmethod
    def _email_lower(cls, v: ApplicantCreate) -> ApplicantCreate:
        v.email = v.email.lower()
        return v


class OnboardingCreated(BaseModel):
    session_id: str
    applicant_id: str
    status: str


class UploadResponse(BaseModel):
    session_id: str
    document_id: str
    kind: str
    size_bytes: int
    sha256: str


class VerifyResponse(BaseModel):
    session_id: str
    status: str
    message: str


class ReviewDecision(BaseModel):
    action: Literal["approve", "reject", "request_verification", "request_recapture", "send_to_review"]
    reason: str | None = Field(default=None, max_length=2000)


class ChallengeGenerate(BaseModel):
    session_id: str


class ChallengeSubmit(BaseModel):
    challenge_id: str
    mode: Literal["live_camera", "simulated"]
    # live_camera: base64-encoded JPEG frames, one list per requested action, in order
    frames: list[list[str]] = Field(default_factory=list)
    spoken_transcript: str | None = Field(default=None, max_length=200)
    # simulated: what the demo operator chose to simulate
    simulated_outcome: Literal["pass", "fail"] | None = None


class ErrorResponse(BaseModel):
    error: str
    detail: Any = None
