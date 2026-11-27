"""Common agent infrastructure: context, timing, error isolation and logging."""
from __future__ import annotations

import logging
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np
from sqlalchemy.orm import Session

from app.schemas.agent import AgentResult, EvidenceItem

log = logging.getLogger("sentinel.agents")


@dataclass
class ApplicantView:
    applicant_id: str
    full_name: str
    date_of_birth: str
    phone: str
    email: str
    document_type: str
    document_number_hash: str
    document_number_masked: str


@dataclass
class AgentContext:
    session_id: str
    applicant: ApplicantView
    db: Session
    document_path: str | None = None
    selfie_path: str | None = None
    video_path: str | None = None
    device_id: str | None = None
    ip_address: str | None = None
    submitted_at: Any = None
    results: dict[str, AgentResult] = field(default_factory=dict)
    # Callback: (kind, image_bgr, meta) -> stored document id. Lets agents persist
    # evidence artifacts (heatmaps, frames) without knowing about storage.
    save_artifact: Callable[[str, np.ndarray, dict], str] | None = None
    shared: dict[str, Any] = field(default_factory=dict)


class AgentInputError(Exception):
    """Raised by an agent when required input is missing or invalid."""


class BaseAgent:
    name: str = "base_agent"
    version: str = "0.0"
    description: str = ""

    def model_version(self) -> str:
        return f"{self.name}@{self.version}"

    def analyse(self, ctx: AgentContext) -> AgentResult:  # pragma: no cover - abstract
        raise NotImplementedError

    def unavailable(self, reason: str, details: dict | None = None) -> AgentResult:
        return AgentResult(
            agent_name=self.name, risk_score=0, confidence=0, status="unavailable",
            evidence=[EvidenceItem(signal="input", kind="unavailable", description=reason)],
            reasons=[reason], model_version=self.model_version(), details=details or {},
        )

    def run(self, ctx: AgentContext) -> AgentResult:
        """Execute with timing and failure isolation. Never raises."""
        start = time.perf_counter()
        try:
            result = self.analyse(ctx)
        except AgentInputError as exc:
            result = self.unavailable(str(exc))
        except Exception as exc:  # noqa: BLE001 - failures must never reject an applicant
            log.error("agent=%s session=%s failed: %s", self.name, ctx.session_id, exc)
            log.debug(traceback.format_exc())
            result = AgentResult(
                agent_name=self.name, risk_score=0, confidence=0, status="error",
                evidence=[EvidenceItem(signal="execution", kind="unavailable",
                                       description=f"Agent failed: {type(exc).__name__}")],
                reasons=["Agent execution failed; treated as missing evidence, not as fraud evidence"],
                model_version=self.model_version(), details={"error": type(exc).__name__},
            )
        result.execution_time_ms = round((time.perf_counter() - start) * 1000, 1)
        log.info("agent=%s session=%s status=%s risk=%.1f conf=%.2f time_ms=%.0f",
                 self.name, ctx.session_id, result.status, result.risk_score, result.confidence,
                 result.execution_time_ms)
        return result


def clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return float(max(lo, min(hi, v)))


def ramp(value: float, low: float, high: float) -> float:
    """Linear 0..100 risk ramp between ``low`` (0 risk) and ``high`` (100 risk)."""
    if high == low:
        return 100.0 if value >= high else 0.0
    return clamp((value - low) / (high - low) * 100.0)
