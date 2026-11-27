"""Confidence-aware weighted risk fusion."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas.agent import AgentResult

WEIGHTED_AGENTS = ("liveness_agent", "document_agent", "identity_agent", "device_agent", "graph_agent")
AGENT_LABELS = {
    "liveness_agent": "Liveness & deepfake",
    "document_agent": "Document forensics",
    "identity_agent": "Identity cross-check",
    "device_agent": "Device & velocity",
    "graph_agent": "Identity graph",
    "challenge_agent": "Adaptive challenge",
}


@dataclass
class Contribution:
    agent: str
    label: str
    weight: float
    effective_weight: float
    risk: float
    adjusted_risk: float
    confidence: float
    contribution: float
    availability: str  # available | skipped_not_required | missing | failed
    evidence_kinds: dict[str, int]
    note: str = ""

    def as_dict(self) -> dict:
        return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


@dataclass
class FusionResult:
    base_score: float
    evidence_quality: float
    contributions: list[Contribution]
    missing: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    weights: dict[str, float] = field(default_factory=dict)


def _kinds(r: AgentResult) -> dict[str, int]:
    out: dict[str, int] = {}
    for e in r.evidence:
        out[e.kind] = out.get(e.kind, 0) + 1
    return out


def fuse(results: dict[str, AgentResult], weights: dict[str, float],
         challenge: AgentResult | None = None) -> FusionResult:
    contributions: list[Contribution] = []
    missing, failed = [], []
    total_eff = 0.0
    weighted = 0.0
    quality = 0.0
    for name in WEIGHTED_AGENTS:
        w = weights.get(name, 0.0)
        r = results.get(name)
        if r is None or r.status in ("unavailable", "error"):
            availability = "failed" if r is not None and r.status == "error" else "missing"
            (failed if availability == "failed" else missing).append(name)
            contributions.append(Contribution(name, AGENT_LABELS[name], w, 0.0, 0.0, 0.0, 0.0, 0.0, availability,
                                              _kinds(r) if r else {},
                                              note="Excluded from score; weight redistributed (not treated as fraud evidence)"))
            continue
        risk = r.risk_score
        conf = r.confidence
        adjusted = risk
        note = ""
        availability = "available"
        if r.status == "skipped":
            availability = "skipped_not_required"
            note = "Skipped by orchestrator: trigger conditions not met (counts as no linkage found)"
        if name == "liveness_agent" and challenge is not None and not challenge.details.get("simulated"):
            if challenge.details.get("outcome") == "passed":
                adjusted = risk * 0.3
                note = "Reduced: live camera challenge passed"
            elif challenge.details.get("outcome") in ("failed", "expired"):
                adjusted = max(risk, 80.0)
                conf = max(conf, 0.7)
                note = "Raised: live camera challenge failed"
        eff = w * (0.5 + 0.5 * conf)
        total_eff += eff
        weighted += eff * adjusted
        quality += w * conf
        contributions.append(Contribution(name, AGENT_LABELS[name], w, eff, risk, adjusted, conf, 0.0,
                                          availability, _kinds(r), note))
    base = weighted / total_eff if total_eff > 0 else 0.0
    for c in contributions:
        if c.effective_weight > 0 and total_eff > 0:
            c.contribution = c.effective_weight * c.adjusted_risk / total_eff
    return FusionResult(base_score=round(base, 2), evidence_quality=round(min(1.0, quality), 3),
                        contributions=contributions, missing=missing, failed=failed, weights=dict(weights))
