"""Adaptive challenge agent: randomised live actions, server-side validation.

Validation modes:
* ``live_camera`` – frames captured from the applicant's camera are analysed
  server-side (head-turn direction from landmarks, same-person check against
  the selfie, frame-to-frame liveness). Blink is a low-reliability heuristic;
  the spoken number relies on a client-side transcript.
* ``simulated`` – a demo operator chose the outcome. Recorded as simulated
  evidence with low confidence; it can never clear risk on its own.
"""
from __future__ import annotations

import base64
import secrets
from datetime import timedelta

import cv2
import numpy as np

from app.agents.base import AgentContext, BaseAgent, clamp
from app.config import get_settings
from app.models import VerificationChallenge, utcnow
from app.schemas.agent import AgentResult, EvidenceItem
from app.services.face_service import SFACE_COSINE_THRESHOLD, get_face_service

ACTION_TEXT = {
    "turn_left": "Turn your head to your LEFT",
    "turn_right": "Turn your head to your RIGHT",
    "blink_twice": "Blink twice",
    "read_number": "Read the number aloud: {number}",
    "look_center": "Look straight at the camera",
}
YAW_THRESHOLD = 0.14


def generate_actions() -> tuple[list[dict], str]:
    rng = secrets.SystemRandom()
    number = "".join(str(rng.randrange(10)) for _ in range(4))
    turns = ["turn_left", "turn_right"]
    rng.shuffle(turns)
    extra = rng.choice(["blink_twice", "read_number"])
    seq = ["look_center"] + turns
    seq.insert(rng.randrange(1, len(seq) + 1), extra)
    actions = [{"step": i + 1, "action": a, "instruction": ACTION_TEXT[a].format(number=number)}
               for i, a in enumerate(seq)]
    return actions, number


def issue_challenge(ctx_db, session_id: str, trigger_reasons: list[str]) -> VerificationChallenge:
    now = utcnow()
    for old in ctx_db.query(VerificationChallenge).filter_by(session_id=session_id, status="issued").all():
        old.status = "expired"
    actions, number = generate_actions()
    ch = VerificationChallenge(
        session_id=session_id, nonce=secrets.token_urlsafe(24), actions=actions, spoken_number=number,
        trigger_reasons=trigger_reasons, issued_at=now,
        expires_at=now + timedelta(seconds=get_settings().challenge_ttl_seconds), status="issued")
    ctx_db.add(ch)
    ctx_db.flush()
    return ch


def _decode(b64: str) -> np.ndarray | None:
    try:
        if "," in b64[:64]:
            b64 = b64.split(",", 1)[1]
        data = base64.b64decode(b64, validate=False)
        if len(data) > 3 * 1024 * 1024:
            return None
        return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    except Exception:  # noqa: BLE001
        return None


class ChallengeAgent(BaseAgent):
    name = "challenge_agent"
    version = "1.0.0"
    description = "Randomised liveness challenge with server-side validation"

    def evaluate(self, ctx: AgentContext, challenge: VerificationChallenge, mode: str,
                 frames: list[list[str]], transcript: str | None, simulated_outcome: str | None) -> AgentResult:
        import time
        start = time.perf_counter()
        result = self._evaluate(ctx, challenge, mode, frames, transcript, simulated_outcome)
        result.execution_time_ms = round((time.perf_counter() - start) * 1000, 1)
        return result

    def _evaluate(self, ctx, challenge, mode, frames, transcript, simulated_outcome) -> AgentResult:
        base_details = {"challenge_id": challenge.id, "validation_mode": mode,
                        "actions": [a["action"] for a in challenge.actions]}
        if utcnow() > challenge.expires_at:
            return AgentResult(agent_name=self.name, risk_score=60, confidence=0.5, status="suspicious",
                               evidence=[EvidenceItem(signal="expiry", kind="rule", risk=60,
                                                      description="Challenge response arrived after expiry")],
                               reasons=["Challenge expired before a response was received"],
                               model_version=self.model_version(), details={**base_details, "outcome": "expired"})
        if mode == "simulated":
            passed = simulated_outcome == "pass"
            return AgentResult(
                agent_name=self.name, risk_score=30 if passed else 75, confidence=0.25,
                status="inconclusive" if passed else "suspicious",
                evidence=[EvidenceItem(signal="simulated_challenge", kind="simulated", risk=30 if passed else 75,
                                       description=f"Demo operator simulated a {'passed' if passed else 'failed'} "
                                                   "challenge. No camera evidence was validated.")],
                reasons=[f"SIMULATED challenge {'pass' if passed else 'failure'} — demonstration only, "
                         "not a validated live check"],
                model_version=self.model_version(),
                details={**base_details, "outcome": "passed" if passed else "failed", "simulated": True})

        # ---- live camera validation
        fs = get_face_service()
        if not fs.available:
            return self.unavailable("Face model unavailable; live challenge cannot be validated", base_details)
        if len(frames) != len(challenge.actions):
            return AgentResult(agent_name=self.name, risk_score=50, confidence=0.4, status="inconclusive",
                               evidence=[EvidenceItem(signal="frames", kind="rule", risk=50,
                                                      description="Frame sets do not match the requested actions")],
                               reasons=["Incomplete challenge submission"], model_version=self.model_version(),
                               details={**base_details, "outcome": "failed"})
        selfie_emb = None
        if ctx.selfie_path:
            simg = cv2.imread(ctx.selfie_path)
            sf = fs.detect(simg) if simg is not None else []
            if sf:
                selfie_emb = fs.embed(simg, sf[0])

        evidence: list[EvidenceItem] = []
        step_results = []
        yaws: dict[str, list[float]] = {}
        sims: list[float] = []
        all_gray = []
        face_frames = total_frames = 0
        for action, frame_set in zip(challenge.actions, frames):
            a = action["action"]
            step_yaw, eye_tex = [], []
            for b64 in frame_set[:8]:
                img = _decode(b64)
                if img is None:
                    continue
                total_frames += 1
                all_gray.append(cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (160, 120)))
                faces = fs.detect(img)
                if not faces:
                    continue
                face_frames += 1
                f = faces[0]
                step_yaw.append(f.yaw_ratio())
                if selfie_emb is not None and len(sims) < 6:
                    emb = fs.embed(img, f)
                    sims.append(fs.cosine(selfie_emb, emb))
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                ex, ey = (int(v) for v in f.landmarks[0])
                eye_tex.append(float(gray[max(0, ey - 6):ey + 6, max(0, ex - 12):ex + 12].std()))
            yaws[a] = step_yaw
            step_results.append({"action": a, "frames_with_face": len(step_yaw),
                                 "yaw_values": [round(y, 3) for y in step_yaw],
                                 "_eye": eye_tex})

        # head turns: compare peak yaw against the centre baseline
        center = float(np.median(yaws.get("look_center") or [0.0]))
        lpk = max(yaws.get("turn_left") or [center], key=lambda y: abs(y - center)) - center
        rpk = max(yaws.get("turn_right") or [center], key=lambda y: abs(y - center)) - center
        turned = abs(lpk) > YAW_THRESHOLD and abs(rpk) > YAW_THRESHOLD
        opposite = turned and np.sign(lpk) != np.sign(rpk)
        # Unmirrored camera: turning to the subject's left moves the nose to image-right (+).
        mirrored = opposite and lpk < 0
        head_ok = bool(opposite)
        evidence.append(EvidenceItem(
            signal="head_turn_sequence", kind="model_prediction", risk=0 if head_ok else 80,
            value={"left_peak": round(lpk, 3), "right_peak": round(rpk, 3), "mirrored_camera": bool(mirrored)},
            description="Requested left/right head turns observed in landmark geometry"
            + (" (mirrored camera detected)" if mirrored else "") if head_ok
            else "Requested head turns were not observed"))

        blink_step = next((s for s in step_results if s["action"] == "blink_twice"), None)
        if blink_step is not None:
            tex = blink_step.pop("_eye", [])
            dips = 0
            if len(tex) >= 3:
                med = float(np.median(tex))
                dips = int(sum(1 for t in tex if t < med * 0.7))
            evidence.append(EvidenceItem(signal="blink_challenge", kind="heuristic", value=dips,
                                         description=f"{dips} low eye-texture frame(s) during blink step "
                                                     "(low-reliability proxy; not used to pass/fail)"))
        for s in step_results:
            s.pop("_eye", None)
        if any(a["action"] == "read_number" for a in challenge.actions):
            if transcript:
                said = "".join(ch for ch in transcript if ch.isdigit())
                ok = said == challenge.spoken_number
                evidence.append(EvidenceItem(signal="spoken_number", kind="heuristic", risk=0 if ok else 40,
                                             value=ok, description="Client-side speech transcript "
                                             + ("matched" if ok else "did not match") + " the requested number "
                                             "(transcript produced in the browser, not server-verified)"))
            else:
                evidence.append(EvidenceItem(signal="spoken_number", kind="unavailable",
                                             description="No speech transcript supplied; spoken number not verified"))

        same_person = None
        if sims:
            same_person = float(np.median(sims)) >= SFACE_COSINE_THRESHOLD
            evidence.append(EvidenceItem(
                signal="challenge_face_match", kind="model_prediction", risk=0 if same_person else 85,
                value=round(float(np.median(sims)), 3),
                description="Person performing the challenge matches the selfie" if same_person
                else "Person performing the challenge does not match the selfie"))
        else:
            evidence.append(EvidenceItem(signal="challenge_face_match", kind="unavailable",
                                         description="No selfie embedding to compare against"))

        motion = float(np.mean([np.mean(cv2.absdiff(all_gray[i], all_gray[i - 1]))
                                for i in range(1, len(all_gray))])) if len(all_gray) > 1 else 0.0
        live_motion = motion > 1.5
        evidence.append(EvidenceItem(signal="challenge_motion", kind="heuristic", risk=0 if live_motion else 60,
                                     value=round(motion, 2),
                                     description="Frame-to-frame motion consistent with a live capture" if live_motion
                                     else "Very little motion between challenge frames"))
        face_ratio = face_frames / max(1, total_frames)
        passed = head_ok and (same_person is not False) and live_motion and face_ratio >= 0.6
        risk = 5.0 if passed else clamp(55 + (0 if head_ok else 20) + (25 if same_person is False else 0))
        conf = 0.8 if passed and same_person else 0.6
        reasons = (["Live camera challenge passed: requested head turns observed"
                    + (" and the same person as the selfie" if same_person else "")]
                   if passed else ["Live camera challenge failed: "
                                   + ", ".join(x for x, bad in (("head turns not observed", not head_ok),
                                                                ("different person", same_person is False),
                                                                ("insufficient motion", not live_motion),
                                                                ("face not visible", face_ratio < 0.6)) if bad)])
        return AgentResult(agent_name=self.name, risk_score=risk, confidence=conf,
                           status="clear" if passed else "high_risk" if risk >= 70 else "suspicious",
                           evidence=evidence, reasons=reasons, model_version=self.model_version(),
                           details={**base_details, "outcome": "passed" if passed else "failed",
                                    "steps": step_results, "face_frame_ratio": round(face_ratio, 2),
                                    "simulated": False})

    def analyse(self, ctx: AgentContext) -> AgentResult:  # pragma: no cover - use evaluate()
        raise NotImplementedError("ChallengeAgent is driven via issue_challenge()/evaluate()")
