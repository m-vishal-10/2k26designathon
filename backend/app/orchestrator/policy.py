"""Decision policy: bands, hard overrides and explanations."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.orchestrator.fusion import AGENT_LABELS, FusionResult
from app.schemas.agent import AgentResult

DECISIONS = ("approve", "recapture", "live_verification", "human_review", "reject")
DECISION_LABELS = {
    "approve": "Approve",
    "recapture": "Request recapture",
    "live_verification": "Live verification",
    "human_review": "Human review",
    "reject": "High-risk rejection candidate",
}
BANDS = [(25, "approve"), (45, "recapture"), (65, "live_verification"), (80, "human_review"), (101, "reject")]
REVIEW_STATUS = {
    "approve": "approved",
    "recapture": "recapture_requested",
    "live_verification": "live_verification",
    "human_review": "pending_review",
    "reject": "pending_review",  # rejection candidates are confirmed by a reviewer
}
FAMILIES = {
    "biometric": ("liveness_agent",),
    "document": ("document_agent",),
    "identity": ("identity_agent",),
    "network": ("device_agent", "graph_agent"),
}


def band(score: float) -> str:
    for upper, decision in BANDS:
        if score < upper:
            return decision
    return "reject"


@dataclass
class Override:
    rule: str
    description: str
    effect: str

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class PolicyDecision:
    base_score: float
    final_score: float
    decision: str
    review_status: str
    overrides: list[Override] = field(default_factory=list)
    explanation: dict = field(default_factory=dict)


def _risk(results: dict[str, AgentResult], name: str) -> float:
    r = results.get(name)
    return r.risk_score if r is not None and r.is_available else 0.0


def _conf(results: dict[str, AgentResult], name: str) -> float:
    r = results.get(name)
    return r.confidence if r is not None and r.is_available else 0.0


def decide(fusion: FusionResult, results: dict[str, AgentResult], challenge: AgentResult | None = None) -> PolicyDecision:
    score = fusion.base_score
    floor, cap = 0.0, 100.0
    overrides: list[Override] = []
    forced: str | None = None

    def raise_floor(value: float, rule: str, desc: str) -> None:
        nonlocal floor
        if value > floor:
            floor = value
        overrides.append(Override(rule, desc, f"minimum score {value:.0f}"))

    adj = {c.agent: c.adjusted_risk for c in fusion.contributions if c.availability != "missing"}
    strong_families = []
    for fam, agents in FAMILIES.items():
        if any(adj.get(a, 0) >= 70 and _conf(results, a) >= 0.5 for a in agents):
            strong_families.append(fam)

    live_ch = challenge is not None and not challenge.details.get("simulated")
    ch_passed = live_ch and challenge.details.get("outcome") == "passed"
    ch_failed = challenge is not None and challenge.details.get("outcome") in ("failed", "expired") and live_ch
    simulated = challenge is not None and challenge.details.get("simulated")

    if len(strong_families) >= 2:
        raise_floor(80, "MULTIPLE_INDEPENDENT_INDICATORS",
                    f"Strong fraud indicators from {len(strong_families)} independent signal families "
                    f"({', '.join(strong_families)})")
    doc, ident, live = _risk(results, "document_agent"), _risk(results, "identity_agent"), adj.get("liveness_agent", 0)
    if doc >= 55 and ident >= 45:
        raise_floor(65, "DOCUMENT_TAMPER_WITH_MISMATCH",
                    "Document tampering indicators corroborated by applicant/document mismatch")
    elif doc >= 70 and _conf(results, "document_agent") >= 0.5:
        raise_floor(65, "DOCUMENT_TAMPERING", "Strong document tampering indicators require reviewer inspection")
    if ident >= 70 and _conf(results, "identity_agent") >= 0.5:
        raise_floor(65, "IDENTITY_MISMATCH", "Strong identity inconsistency (face or multiple field mismatches)")
    network = max(_risk(results, "device_agent"), _risk(results, "graph_agent"))
    if network >= 60:
        raise_floor(65, "LINKED_FRAUD_NETWORK", "Applicant is linked to a suspicious device/identity cluster")
    elif network >= 40:
        raise_floor(45, "SHARED_INFRASTRUCTURE", "Device or identifiers shared with other identities; "
                                                 "a live agent call is recommended before approval")
    if live >= 50 and not ch_passed and not ch_failed:
        raise_floor(45, "BIOMETRIC_INDICATORS_UNCONFIRMED",
                    "Replay/deepfake indicators are heuristic and must be confirmed with a live challenge")
    if ch_failed:
        raise_floor(65, "LIVE_CHALLENGE_FAILED", "Applicant failed the live camera challenge")
    if simulated:
        raise_floor(65, "SIMULATED_CHALLENGE", "Challenge outcome was simulated for demonstration; "
                                               "a reviewer must confirm before any approval")
    if ch_passed:
        overrides.append(Override("LIVE_CHALLENGE_PASSED", "Live camera challenge passed; biometric indicators "
                                                           "down-weighted", "liveness risk reduced"))

    if len(strong_families) <= 1 and floor < 80:
        cap = 79.0
        if score > cap:
            overrides.append(Override("SINGLE_SIGNAL_CAP", "A single signal family cannot trigger rejection",
                                      "maximum score 79"))

    final = min(max(score, floor), cap)

    # Evidence quality & failures: prefer recapture over approval/rejection.
    lv = results.get("liveness_agent")
    dv = results.get("document_agent")
    quality_problem = bool(lv and lv.details.get("quality_problem")) or bool(
        dv and dv.details.get("quality", {}).get("issues"))
    critical_missing = [a for a in fusion.missing + fusion.failed if fusion.weights.get(a, 0) >= 0.2]
    decision = band(final)
    if decision in ("approve", "recapture") and quality_problem and final < 45:
        forced = "recapture"
        overrides.append(Override("LOW_EVIDENCE_QUALITY", "Capture quality is too low to assess reliably",
                                  "decision set to recapture"))
    if decision == "approve" and critical_missing:
        forced = "recapture"
        overrides.append(Override("CRITICAL_EVIDENCE_MISSING",
                                  "Critical evidence unavailable: " + ", ".join(AGENT_LABELS[a] for a in critical_missing)
                                  + " (not treated as fraud)", "decision set to recapture"))
    if decision == "approve" and fusion.evidence_quality < 0.4:
        forced = "recapture"
        overrides.append(Override("LOW_CONFIDENCE", f"Overall evidence quality {fusion.evidence_quality:.2f} "
                                                    "is too low to approve automatically", "decision set to recapture"))
    if forced:
        decision = forced
        final = max(final, 25.0)

    explanation = build_explanation(fusion, results, decision, final, overrides, challenge)
    return PolicyDecision(base_score=fusion.base_score, final_score=round(final, 1), decision=decision,
                          review_status=REVIEW_STATUS[decision], overrides=overrides, explanation=explanation)


def build_explanation(fusion: FusionResult, results: dict[str, AgentResult], decision: str, final: float,
                      overrides: list[Override], challenge: AgentResult | None) -> dict:
    ranked = sorted([c for c in fusion.contributions if c.contribution > 0], key=lambda c: -c.contribution)
    negative, positive = [], []
    for name, r in results.items():
        if name == "challenge_agent" or not r.is_available:
            continue
        label = AGENT_LABELS.get(name, name)
        if r.risk_score >= 40:
            negative += [f"{label}: {x}" for x in r.reasons[:3]]
        else:
            positive += [f"{label}: {x}" for x in r.reasons[:2]]
    if challenge is not None:
        (positive if challenge.details.get("outcome") == "passed" and not challenge.details.get("simulated")
         else negative).append("Adaptive challenge: " + (challenge.reasons[0] if challenge.reasons
                                                         else f"outcome {challenge.details.get('outcome', 'unknown')}"))
    missing = [f"{AGENT_LABELS[a]} unavailable" for a in fusion.missing] + \
              [f"{AGENT_LABELS[a]} failed during execution" for a in fusion.failed]
    for name, r in results.items():
        for e in r.evidence:
            if e.kind == "unavailable" and r.is_available:
                missing.append(f"{AGENT_LABELS.get(name, name)}: {e.description}")
    drivers = [f"{c.label} contributed {c.contribution:.1f} pts (risk {c.adjusted_risk:.0f}, confidence {c.confidence:.2f})"
               for c in ranked[:3]]
    primary = negative[0] if negative else (overrides[0].description if overrides else "No significant risk indicators")
    summary = (f"Decision: {DECISION_LABELS[decision]} (identity-risk score {final:.0f}/100). "
               + (f"Main drivers: {'; '.join(d.split(' contributed')[0] for d in drivers[:2])}. " if ranked and final >= 25 else "")
               + (f"Policy: {overrides[0].description}." if overrides else ""))
    return {
        "summary": summary.strip(), "decision_label": DECISION_LABELS[decision], "primary_reason": primary,
        "drivers": drivers, "negative_findings": negative, "positive_findings": positive,
        "missing_evidence": missing, "policy_rules": [o.as_dict() for o in overrides],
        "chart_label": "Weighted risk contributions (not SHAP values)",
    }
