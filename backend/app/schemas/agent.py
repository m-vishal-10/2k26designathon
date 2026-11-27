"""Standardised agent output schema shared by every agent."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

AgentStatus = Literal["clear", "suspicious", "high_risk", "inconclusive", "unavailable", "error", "skipped"]

# How a piece of evidence was produced. The orchestrator and UI use this to keep
# real model output, heuristics, deterministic rules, simulations and missing
# capabilities clearly apart.
EvidenceKind = Literal["model_prediction", "heuristic", "rule", "simulated", "unavailable"]


class EvidenceItem(BaseModel):
    signal: str
    kind: EvidenceKind
    description: str
    value: Any = None
    risk: float | None = Field(default=None, ge=0, le=100)
    artifact_id: str | None = None  # reference to a stored Document (heatmap, frame, ...)
    timestamp_s: float | None = None  # for video evidence


class AgentResult(BaseModel):
    agent_name: str
    risk_score: float = Field(ge=0, le=100)
    confidence: float = Field(ge=0, le=1)
    status: AgentStatus
    evidence: list[EvidenceItem] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    execution_time_ms: float = 0
    model_version: str
    details: dict[str, Any] = Field(default_factory=dict)

    @field_validator("risk_score")
    @classmethod
    def _round_risk(cls, v: float) -> float:
        return round(float(v), 2)

    @field_validator("confidence")
    @classmethod
    def _round_conf(cls, v: float) -> float:
        return round(float(v), 3)

    @property
    def is_available(self) -> bool:
        return self.status not in ("unavailable", "error", "skipped")


def status_from_risk(risk: float, confidence: float) -> AgentStatus:
    if confidence < 0.35:
        return "inconclusive"
    if risk >= 70:
        return "high_risk"
    if risk >= 40:
        return "suspicious"
    return "clear"
