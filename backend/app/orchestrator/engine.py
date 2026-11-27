"""Agent orchestration engine.

Flow: validate inputs -> plan -> run initial agents (persisting each result and
progress) -> fuse + policy -> adaptively trigger the graph agent and/or a live
challenge -> (after challenge) reassess -> final decision + execution trace.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy.orm import Session

from app.agents import ChallengeAgent, DeviceAgent, DocumentAgent, GraphAgent, IdentityAgent, LivenessAgent
from app.agents.base import AgentContext, ApplicantView, BaseAgent
from app.agents.challenge_agent import issue_challenge
from app.config import get_settings
from app.models import (
    AgentResultRecord,
    Document,
    IdentityRelationship,
    OnboardingSession,
    RiskAssessment,
    VerificationChallenge,
    utcnow,
)
from app.orchestrator.fusion import AGENT_LABELS, fuse
from app.orchestrator.policy import decide
from app.schemas.agent import AgentResult, EvidenceItem
from app.services.audit import audit
from app.services.storage import store_image_array

log = logging.getLogger("sentinel.orchestrator")

AGENT_ORDER = ["document_agent", "liveness_agent", "identity_agent", "device_agent", "graph_agent"]
AGENTS: dict[str, BaseAgent] = {
    "document_agent": DocumentAgent(),
    "liveness_agent": LivenessAgent(),
    "identity_agent": IdentityAgent(),
    "device_agent": DeviceAgent(),
    "graph_agent": GraphAgent(),
}
CHALLENGE_AGENT = ChallengeAgent()


class OrchestrationError(Exception):
    pass


def _now_iso() -> str:
    return utcnow().isoformat() + "Z"


class Orchestrator:
    def __init__(self, db: Session, session_id: str, persist_artifacts: bool = True) -> None:
        self.db = db
        self.session: OnboardingSession = db.get(OnboardingSession, session_id)
        if self.session is None:
            raise OrchestrationError(f"Session {session_id} not found")
        self.persist_artifacts = persist_artifacts
        self.settings = get_settings()

    # ------------------------------------------------------------- helpers
    def _context(self) -> AgentContext:
        s, a = self.session, self.session.applicant
        docs = {d.kind: d.path for d in s.documents}
        dev = s.device_records[0] if s.device_records else None

        def save(kind: str, img, meta: dict) -> str:
            doc = store_image_array(self.db, s.id, kind, img, meta)
            return doc.id

        return AgentContext(
            session_id=s.id, db=self.db,
            applicant=ApplicantView(a.id, a.full_name, a.date_of_birth, a.phone, a.email, a.document_type,
                                    a.document_number_hash, a.document_number_masked),
            document_path=docs.get("id_document"), selfie_path=docs.get("selfie"), video_path=docs.get("video"),
            device_id=dev.device_id if dev else None, ip_address=dev.ip_address if dev else None,
            submitted_at=s.created_at, save_artifact=save if self.persist_artifacts else None)

    def _set_progress(self, **kw: Any) -> None:
        prog = dict(self.session.progress or {})
        agents = dict(prog.get("agents", {}))
        if "agent" in kw:
            name = kw.pop("agent")
            agents[name] = {**agents.get(name, {}), **kw.pop("agent_state")}
        prog.update(kw)
        prog["agents"] = agents
        prog["updated_at"] = _now_iso()
        self.session.progress = prog
        self.db.commit()

    def _persist(self, result: AgentResult, phase: str) -> None:
        self.session.agent_results.append(AgentResultRecord(
            session_id=self.session.id, agent_name=result.agent_name, phase=phase, risk_score=result.risk_score,
            confidence=result.confidence, status=result.status,
            evidence=[e.model_dump() for e in result.evidence], reasons=result.reasons,
            details=_jsonable(result.details), execution_time_ms=result.execution_time_ms,
            model_version=result.model_version))

    def _skipped(self, name: str, reason: str) -> AgentResult:
        return AgentResult(agent_name=name, risk_score=0, confidence=0.6, status="skipped", reasons=[reason],
                           evidence=[EvidenceItem(signal="orchestrator", kind="rule", description=reason, risk=0)],
                           model_version=AGENTS[name].model_version())

    def _record_relationships(self, result: AgentResult) -> None:
        for rel in result.details.get("related_applicants", []):
            for sh in rel.get("shared", []):
                self.db.add(IdentityRelationship(
                    session_id=self.session.id, source_applicant_id=self.session.applicant_id,
                    target_applicant_id=rel["applicant_id"], relation_type=sh["type"],
                    identifier_display=str(sh["identifier"])[:128]))

    def _escalate_cluster(self, result: AgentResult) -> list[str]:
        """Send earlier auto-approved members of a suspicious cluster back to review."""
        ids = set(result.details.get("cluster", {}).get("applicants", [])) - {self.session.applicant_id}
        if not ids:
            return []
        escalated = []
        rows = (self.db.query(OnboardingSession).filter(OnboardingSession.applicant_id.in_(ids))
                .filter(OnboardingSession.review_status == "approved").all())
        for other in rows:
            if other.reviewer_actions:  # never override a human decision automatically
                continue
            other.review_status = "pending_review"
            t = dict(other.trace or {})
            t["retroactive_escalation"] = {"by_session": self.session.id, "at": _now_iso(),
                                           "cluster_id": result.details.get("cluster", {}).get("cluster_id"),
                                           "reason": "Linked to a suspicious identity cluster discovered later"}
            other.trace = t
            audit(self.db, "retroactive_escalation", "graph_agent", other.id, triggered_by=self.session.id,
                  cluster_id=t["retroactive_escalation"]["cluster_id"])
            escalated.append(other.id)
        return escalated

    def _assess(self, results: dict[str, AgentResult], stage: str, challenge: AgentResult | None = None,
                is_final: bool = False) -> RiskAssessment:
        fusion = fuse(results, self.settings.risk_weights, challenge)
        pd = decide(fusion, results, challenge)
        version = len(self.session.assessments) + 1
        ra = RiskAssessment(
            session_id=self.session.id, version=version, stage=stage, base_score=pd.base_score,
            final_score=pd.final_score, decision=pd.decision, evidence_quality=fusion.evidence_quality,
            contributions=[c.as_dict() for c in fusion.contributions], overrides=[o.as_dict() for o in pd.overrides],
            explanation=pd.explanation, weights=fusion.weights, is_final=is_final)
        self.session.assessments.append(ra)
        self.db.flush()
        return ra

    def _load_results(self, phase: str | None = None) -> dict[str, AgentResult]:
        out: dict[str, AgentResult] = {}
        for rec in self.session.agent_results:
            if phase and rec.phase != phase:
                continue
            out[rec.agent_name] = AgentResult(
                agent_name=rec.agent_name, risk_score=rec.risk_score, confidence=rec.confidence, status=rec.status,
                evidence=[EvidenceItem(**e) for e in rec.evidence], reasons=rec.reasons,
                execution_time_ms=rec.execution_time_ms, model_version=rec.model_version, details=rec.details)
        return out

    # ------------------------------------------------------------ planning
    def plan(self, ctx: AgentContext) -> list[dict]:
        plan = []
        inputs = {"document": bool(ctx.document_path), "selfie": bool(ctx.selfie_path),
                  "video": bool(ctx.video_path), "device": bool(ctx.device_id and ctx.ip_address)}
        plan.append({"agent": "document_agent", "execute": inputs["document"],
                     "reason": "Identity document uploaded" if inputs["document"] else "No document uploaded"})
        plan.append({"agent": "liveness_agent", "execute": inputs["selfie"] or inputs["video"],
                     "reason": ("Selfie" + (" and video" if inputs["video"] else "") + " uploaded")
                     if inputs["selfie"] else ("Video uploaded" if inputs["video"] else "No selfie or video uploaded")})
        plan.append({"agent": "identity_agent", "execute": inputs["document"] or inputs["selfie"],
                     "reason": "Cross-check submitted details against document and selfie"})
        plan.append({"agent": "device_agent", "execute": inputs["device"],
                     "reason": "Device and network metadata supplied" if inputs["device"] else "No device metadata"})
        plan.append({"agent": "graph_agent", "execute": None,
                     "reason": "Adaptive: runs if device/identity agents find shared identifiers or elevated risk"})
        return plan

    # --------------------------------------------------------------- run
    def run(self) -> OnboardingSession:
        s = self.session
        started = time.perf_counter()
        ctx = self._context()
        plan = self.plan(ctx)
        trace: dict[str, Any] = {"started_at": _now_iso(), "plan": plan, "steps": [], "executed": [], "skipped": [],
                                 "adaptive_triggers": [], "intermediate_scores": []}
        s.status = "running"
        # clear previous run artefacts (re-verification)
        s.agent_results.clear()
        s.assessments.clear()
        self.db.query(IdentityRelationship).filter_by(session_id=s.id).delete()
        self.db.flush()
        self._set_progress(phase="initial", current=None, started_at=_now_iso(),
                           agents={p["agent"]: {"state": "pending" if p["execute"] is not False else "queued_skip",
                                                "label": AGENT_LABELS[p["agent"]]} for p in plan})
        audit(self.db, "verification_started", "orchestrator", s.id, plan=[(p["agent"], p["execute"]) for p in plan])

        results: dict[str, AgentResult] = {}
        for step in plan:
            name = step["agent"]
            execute = step["execute"]
            reason = step["reason"]
            if name == "graph_agent":
                dev = results.get("device_agent")
                linked = bool(dev and dev.is_available and dev.details.get("related_count", 0) > 0)
                elevated = any(results.get(a) and results[a].risk_score >= 50 for a in ("document_agent", "identity_agent"))
                execute = linked or elevated
                reason = ("Triggered: device agent found identifiers shared with other applicants" if linked
                          else "Triggered: elevated document/identity risk — checking for synthetic-identity links"
                          if elevated else "Skipped: no shared identifiers or elevated risk; link analysis not required")
                if execute:
                    trace["adaptive_triggers"].append({"agent": name, "reason": reason, "at": _now_iso()})
            if execute is False or execute is None:
                if name == "graph_agent":
                    result = self._skipped(name, reason)
                else:
                    result = AGENTS[name].unavailable(reason)
                results[name] = result
                self._persist(result, "initial")
                trace["skipped"].append({"agent": name, "reason": reason})
                trace["steps"].append({"agent": name, "action": "skipped", "reason": reason, "at": _now_iso()})
                self._set_progress(agent=name, agent_state={"state": "skipped", "reason": reason,
                                                            "status": result.status})
                continue
            self._set_progress(current=name, agent=name, agent_state={"state": "running", "started_at": _now_iso()})
            ctx.results = results
            result = AGENTS[name].run(ctx)
            results[name] = result
            self._persist(result, "initial")
            if name == "device_agent":
                self._record_relationships(result)
            if name == "graph_agent" and result.risk_score >= 60:
                escalated = self._escalate_cluster(result)
                if escalated:
                    trace["adaptive_triggers"].append({
                        "agent": "graph_agent", "at": _now_iso(),
                        "reason": f"Retroactive escalation: {len(escalated)} previously auto-approved linked "
                                  "application(s) sent back to human review", "sessions": escalated})
            trace["executed"].append({"agent": name, "reason": reason})
            trace["steps"].append({"agent": name, "action": "executed", "reason": reason, "status": result.status,
                                   "risk": result.risk_score, "confidence": result.confidence,
                                   "time_ms": result.execution_time_ms, "at": _now_iso()})
            self._set_progress(agent=name, agent_state={
                "state": "failed" if result.status == "error" else "done", "status": result.status,
                "risk": result.risk_score, "confidence": result.confidence, "time_ms": result.execution_time_ms,
                "headline": result.reasons[0] if result.reasons else ""})

        ra = self._assess(results, "initial")
        trace["intermediate_scores"].append({"stage": "initial", "score": ra.final_score, "base": ra.base_score,
                                             "decision": ra.decision, "at": _now_iso()})

        # ---- adaptive challenge trigger
        lv = results.get("liveness_agent")
        triggers = []
        if lv and lv.is_available and not lv.details.get("quality_problem"):
            if lv.risk_score >= 40:
                triggers.append(f"Liveness/replay indicators elevated (risk {lv.risk_score:.0f})")
            elif lv.status == "inconclusive":
                triggers.append("Liveness result inconclusive")
            if ra.decision == "live_verification" and not triggers:
                triggers.append("Risk score in live-verification band")
            doc, ident = results.get("document_agent"), results.get("identity_agent")
            if (doc and doc.risk_score >= 55 and ident and ident.risk_score >= 45 and lv.status != "clear"
                    and not triggers):
                triggers.append("Document and identity concerns with non-clear liveness")
        if ra.decision == "reject":
            triggers = []  # already a rejection candidate: no challenge, reviewer decides
        s.verification_ms = round((time.perf_counter() - started) * 1000, 1)
        if triggers:
            ch = issue_challenge(self.db, s.id, triggers)
            trace["adaptive_triggers"].append({"agent": "challenge_agent", "reason": "; ".join(triggers),
                                               "challenge_id": ch.id, "at": _now_iso()})
            trace["steps"].append({"agent": "challenge_agent", "action": "challenge_issued",
                                   "reason": "; ".join(triggers), "at": _now_iso()})
            s.status = "awaiting_challenge"
            s.decision = "live_verification"
            s.review_status = "live_verification"
            s.risk_score = ra.final_score
            s.evidence_quality = ra.evidence_quality
            s.primary_reason = ra.explanation.get("primary_reason")
            s.trace = trace
            self._set_progress(phase="awaiting_challenge", current="challenge_agent",
                               agent="challenge_agent", agent_state={"state": "awaiting_input", "label": AGENT_LABELS["challenge_agent"],
                                                                     "challenge_id": ch.id})
            audit(self.db, "challenge_issued", "orchestrator", s.id, challenge_id=ch.id, triggers=triggers)
            self.db.commit()
            return s

        trace["skipped"].append({"agent": "challenge_agent", "reason": "No adaptive challenge required"})
        self._finalise(ra, trace)
        return s

    def _finalise(self, ra: RiskAssessment, trace: dict) -> None:
        s = self.session
        ra.is_final = True
        ra.stage = "final" if ra.stage == "initial" else ra.stage
        s.status = "completed"
        s.decision = ra.decision
        s.review_status = {"approve": "approved", "recapture": "recapture_requested",
                           "live_verification": "live_verification"}.get(ra.decision, "pending_review")
        s.risk_score = ra.final_score
        s.evidence_quality = ra.evidence_quality
        s.primary_reason = ra.explanation.get("primary_reason")
        s.completed_at = utcnow()
        trace["final"] = {"score": ra.final_score, "decision": ra.decision, "explanation": ra.explanation.get("summary"),
                          "at": _now_iso()}
        s.trace = trace
        self._set_progress(phase="completed", current=None)
        audit(self.db, "decision_made", "orchestrator", s.id, decision=ra.decision, score=ra.final_score,
              rules=[o["rule"] for o in ra.overrides])
        self.db.commit()

    # -------------------------------------------------------- challenge
    def submit_challenge(self, challenge: VerificationChallenge, mode: str, frames: list[list[str]],
                         transcript: str | None, simulated_outcome: str | None) -> OnboardingSession:
        s = self.session
        if s.status != "awaiting_challenge":
            raise OrchestrationError("Session is not awaiting a challenge")
        ctx = self._context()
        result = CHALLENGE_AGENT.evaluate(ctx, challenge, mode, frames, transcript, simulated_outcome)
        outcome = result.details.get("outcome", "failed")
        challenge.status = {"passed": "passed", "expired": "expired"}.get(outcome, "failed")
        challenge.validation_mode = mode
        challenge.submitted_at = utcnow()
        challenge.result = {"risk": result.risk_score, "confidence": result.confidence, "outcome": outcome,
                            "reasons": result.reasons, "simulated": mode == "simulated"}
        self._persist(result, "adaptive")
        trace = dict(s.trace or {})
        trace.setdefault("steps", []).append({
            "agent": "challenge_agent", "action": "executed", "reason": f"Challenge response ({mode})",
            "status": result.status, "risk": result.risk_score, "confidence": result.confidence,
            "time_ms": result.execution_time_ms, "at": _now_iso()})
        trace.setdefault("executed", []).append({"agent": "challenge_agent", "reason": f"Applicant responded ({mode})"})
        self._set_progress(phase="reassessment", agent="challenge_agent", agent_state={
            "state": "done", "status": result.status, "risk": result.risk_score, "confidence": result.confidence,
            "headline": result.reasons[0], "mode": mode})
        results = self._load_results("initial")
        ra = self._assess(results, "reassessment", challenge=result)
        trace.setdefault("intermediate_scores", []).append({"stage": "reassessment", "score": ra.final_score,
                                                            "base": ra.base_score, "decision": ra.decision,
                                                            "at": _now_iso()})
        audit(self.db, "challenge_evaluated", "challenge_agent", s.id, challenge_id=challenge.id, mode=mode,
              outcome=outcome)
        self._finalise(ra, trace)
        return s


def _jsonable(obj: Any) -> Any:
    import numpy as np
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return obj


def latest_challenge(db: Session, session_id: str) -> VerificationChallenge | None:
    return (db.query(VerificationChallenge).filter_by(session_id=session_id)
            .order_by(VerificationChallenge.issued_at.desc()).first())


def evidence_documents(db: Session, session_id: str) -> list[Document]:
    return db.query(Document).filter_by(session_id=session_id).all()
