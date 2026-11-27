"""Liveness, deepfake and replay detection agent.

Signal provenance:
* Face detection/landmarks/embeddings: pretrained YuNet + SFace (model_prediction).
* Replay & splice indicators (FFT moiré, bezel, glare, noise inconsistency,
  motion statistics, blink proxy): heuristics. Heuristics are reported as
  *indicators* and never as proof that media is fake.
* Deepfake classifier: optional ONNX model (SENTINEL_DEEPFAKE_MODEL). When not
  configured, the evidence is explicitly marked unavailable.
"""
from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np

from app.agents.base import AgentContext, AgentInputError, BaseAgent, clamp, ramp
from app.config import get_settings
from app.schemas.agent import AgentResult, EvidenceItem, status_from_risk
from app.services.face_service import Face, crop_face, get_face_service
from app.utils.images import fft_highfreq_peaks, laplacian_sharpness, noise_sigma

log = logging.getLogger("sentinel.agents.liveness")

MAX_VIDEO_FRAMES = 40


class _DeepfakeClassifier:
    """Optional binary deepfake classifier loaded from an ONNX file.

    Expected: input 1x3x224x224 RGB in [0,1] normalised with ImageNet stats,
    output logits or probabilities with index 1 == "fake".
    """

    def __init__(self) -> None:
        self.net = None
        self.name = None
        path = get_settings().deepfake_model_path
        if path and Path(path).exists():
            try:
                self.net = cv2.dnn.readNetFromONNX(path)
                self.name = Path(path).name
            except Exception as exc:  # noqa: BLE001
                log.warning("Could not load deepfake model %s: %s", path, exc)

    def predict(self, face_bgr: np.ndarray) -> float | None:
        if self.net is None:
            return None
        rgb = cv2.cvtColor(cv2.resize(face_bgr, (224, 224)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        rgb = (rgb - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        blob = rgb.transpose(2, 0, 1)[None]
        self.net.setInput(blob)
        out = self.net.forward().flatten()
        if out.size == 1:
            return float(1 / (1 + np.exp(-out[0])))
        e = np.exp(out - out.max())
        return float((e / e.sum())[1])


_classifier: _DeepfakeClassifier | None = None


def _get_classifier() -> _DeepfakeClassifier:
    global _classifier
    if _classifier is None:
        _classifier = _DeepfakeClassifier()
    return _classifier


def _ring_region(img: np.ndarray, face: Face) -> tuple[np.ndarray, np.ndarray]:
    """Return (face core crop, surrounding ring pixels) as grayscale arrays."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    x, y, w, h = [int(v) for v in face.box]
    H, W = gray.shape
    cx0, cy0 = max(0, x + w // 6), max(0, y + h // 6)
    cx1, cy1 = min(W, x + w - w // 6), min(H, y + h - h // 6)
    core = gray[cy0:cy1, cx0:cx1]
    ex0, ey0 = max(0, x - w // 2), max(0, y - h // 2)
    ex1, ey1 = min(W, x + w + w // 2), min(H, y + h + h // 2)
    mask = np.zeros_like(gray, dtype=bool)
    mask[ey0:ey1, ex0:ex1] = True
    mask[max(0, y - h // 10):min(H, y + h + h // 10), max(0, x - w // 10):min(W, x + w + w // 10)] = False
    return core, gray[mask]


def _ring_noise(img: np.ndarray, face: Face) -> tuple[float, float]:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    residual = np.abs(gray - cv2.GaussianBlur(gray, (3, 3), 0))
    x, y, w, h = [int(v) for v in face.box]
    H, W = gray.shape
    core = residual[max(0, y + h // 5):min(H, y + h - h // 5), max(0, x + w // 5):min(W, x + w - w // 5)]
    ex0, ey0 = max(0, x - w // 2), max(0, y - h // 2)
    ex1, ey1 = min(W, x + w + w // 2), min(H, y + h + h // 2)
    mask = np.zeros(gray.shape, dtype=bool)
    mask[ey0:ey1, ex0:ex1] = True
    mask[max(0, y - h // 8):min(H, y + h + h // 8), max(0, x - w // 8):min(W, x + w + w // 8)] = False
    ring = residual[mask]
    if core.size < 50 or ring.size < 50:
        return 0.0, 0.0
    return float(np.median(core)), float(np.median(ring))


def _bezel_score(img: np.ndarray) -> float:
    """Detect a dark rectangular frame (device bezel) hugging the image borders."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    b = max(4, int(min(H, W) * 0.05))
    strips = [gray[:b, :], gray[-b:, :], gray[:, :b], gray[:, -b:]]
    dark = [float((s < 35).mean()) for s in strips]
    uniform = [float(s.std() < 18) for s in strips]
    inner = gray[b * 2:-b * 2, b * 2:-b * 2]
    contrast = float(inner.mean() - np.mean([s.mean() for s in strips])) if inner.size else 0.0
    sides = sum(1 for d, u in zip(dark, uniform) if d > 0.85 and u)
    return float(sides / 4 * (1.0 if contrast > 40 else 0.5))


def _glare_ratio(img: np.ndarray) -> float:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    glare = (hsv[..., 2] > 248) & (hsv[..., 1] < 25)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(glare.astype(np.uint8))
    big = sum(int(s[cv2.CC_STAT_AREA]) for s in stats[1:] if s[cv2.CC_STAT_AREA] > glare.size * 0.004)
    return float(big / glare.size)


def _screen_color_cast(img: np.ndarray) -> float:
    """Blue-shifted white balance typical of emissive displays (0..1)."""
    b, g, r = [float(c.mean()) for c in cv2.split(img.astype(np.float32))]
    return float(max(0.0, (b - r) / (b + r + 1e-6)))


class LivenessAgent(BaseAgent):
    name = "liveness_agent"
    version = "1.3.0"
    description = "Selfie/video liveness, replay and deepfake indicators"

    def model_version(self) -> str:
        fs = get_face_service()
        clf = _get_classifier()
        parts = [f"{self.name}@{self.version}", fs.detector_version if fs.available else "no-face-model"]
        if fs.available:
            parts.append(fs.recognizer_version)
        parts.append(f"deepfake-clf:{clf.name}" if clf.name else "deepfake-clf:unavailable")
        return "|".join(parts)

    # ------------------------------------------------------------------ image
    def _analyse_image(self, img: np.ndarray, ctx: AgentContext) -> dict:
        fs = get_face_service()
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        out: dict = {"evidence": [], "quality_issues": []}
        sharp = laplacian_sharpness(gray)
        bright = float(gray.mean())
        out["quality"] = {"sharpness": round(sharp, 1), "brightness": round(bright, 1),
                          "width": img.shape[1], "height": img.shape[0]}
        if sharp < 25:
            out["quality_issues"].append("Selfie is blurry (low Laplacian variance)")
        if bright < 45 or bright > 225:
            out["quality_issues"].append("Selfie exposure is outside the usable range")

        faces = fs.detect(img) if fs.available else []
        out["face_count"] = len(faces)
        if not fs.available:
            out["evidence"].append(EvidenceItem(signal="face_detection", kind="unavailable",
                                                description="Face detection model not available"))
        elif not faces:
            out["quality_issues"].append("No face detected in selfie")
            out["evidence"].append(EvidenceItem(signal="face_detection", kind="model_prediction", value=0,
                                                description="YuNet detected no face"))
        else:
            out["evidence"].append(EvidenceItem(
                signal="face_detection", kind="model_prediction", value=round(faces[0].score, 3),
                description=f"YuNet detected {len(faces)} face(s); primary score {faces[0].score:.2f} with 5 landmarks"))
        if len(faces) > 1:
            out["evidence"].append(EvidenceItem(signal="multiple_faces", kind="model_prediction", risk=45,
                                                value=len(faces), description="More than one face in the selfie frame"))

        # --- replay indicators (heuristic)
        fft = fft_highfreq_peaks(gray)
        moire_risk = ramp(fft["max_residual"], 2.0, 2.6)
        bezel = _bezel_score(img)
        glare = _glare_ratio(img)
        cast = _screen_color_cast(img)
        out["replay_signals"] = {
            "moire_fft": round(moire_risk, 1), "bezel_frame": round(bezel * 100, 1),
            "specular_glare": round(ramp(glare, 0.004, 0.04), 1), "screen_color_cast": round(ramp(cast, 0.06, 0.22), 1),
        }
        out["evidence"] += [
            EvidenceItem(signal="moire_fft", kind="heuristic", risk=moire_risk,
                         value={k: round(v, 3) for k, v in fft.items()},
                         description=(f"Periodic spectral peaks {fft['max_residual']:.2f} above spectrum baseline — screen moiré indicator"
                                      if moire_risk >= 40 else "No periodic interference pattern in the spectrum")),
            EvidenceItem(signal="bezel_frame", kind="heuristic", risk=bezel * 100, value=round(bezel, 2),
                         description="Dark uniform border consistent with a device bezel" if bezel > 0.4
                         else "No device bezel pattern at image borders"),
            EvidenceItem(signal="specular_glare", kind="heuristic", risk=ramp(glare, 0.004, 0.04),
                         value=round(glare, 4), description="Large specular highlight regions (glass/screen glare)"
                         if glare > 0.01 else "No significant screen glare"),
            EvidenceItem(signal="screen_color_cast", kind="heuristic", risk=ramp(cast, 0.06, 0.22),
                         value=round(cast, 3), description="Blue-shifted white balance typical of displays"
                         if cast > 0.1 else "White balance consistent with ambient capture"),
        ]
        rs = out["replay_signals"]
        replay = max(rs.values()) * 0.6 + float(np.mean(list(rs.values()))) * 0.4
        # Several independent replay cues reinforce each other.
        strong = sum(1 for v in rs.values() if v >= 50)
        replay = clamp(replay + (strong - 1) * 12 if strong > 1 else replay)
        out["replay_risk"] = replay

        # --- splice / face-swap indicators (heuristic)
        deepfake = 0.0
        if faces:
            f = faces[0]
            core_noise, ring_noise = _ring_noise(img, f)
            ratio = (core_noise + 0.05) / (ring_noise + 0.05)
            core, ring = _ring_region(img, f)
            sharp_core = laplacian_sharpness(core) if core.size > 100 else 0.0
            # Skin is normally at least as textured as its surroundings; a face that is markedly
            # smoother/less noisy than the rest of the frame is a common blending/GAN artefact.
            smooth_ratio = float(np.clip(ratio, 0, 3))
            splice_risk = ramp(0.95 - smooth_ratio, 0.0, 0.3)
            out["splice"] = {"face_noise": round(core_noise, 3), "surround_noise": round(ring_noise, 3),
                             "noise_ratio": round(ratio, 3), "face_sharpness": round(sharp_core, 1)}
            out["evidence"].append(EvidenceItem(
                signal="face_noise_consistency", kind="heuristic", risk=splice_risk, value=round(ratio, 3),
                description=(f"Face region is smoother than its surroundings (noise ratio {ratio:.2f}); "
                             "possible blending/face-swap indicator"
                             if splice_risk >= 40 else f"Face and surrounding noise levels are consistent (ratio {ratio:.2f})")))
            deepfake = splice_risk
            clf = _get_classifier()
            prob = clf.predict(crop_face(img, f)) if clf.net is not None else None
            if prob is None:
                out["evidence"].append(EvidenceItem(
                    signal="deepfake_classifier", kind="unavailable",
                    description="No pretrained deepfake classifier configured (set SENTINEL_DEEPFAKE_MODEL); "
                                "deepfake risk relies on heuristic indicators only"))
            else:
                out["evidence"].append(EvidenceItem(signal="deepfake_classifier", kind="model_prediction",
                                                    risk=prob * 100, value=round(prob, 3),
                                                    description=f"Classifier fake score {prob:.2f} ({clf.name})"))
                deepfake = max(deepfake, prob * 100) * 0.6 + min(deepfake, prob * 100) * 0.4
                out["model_used"] = True
        out["deepfake_risk"] = deepfake
        out["faces"] = faces
        return out

    # ------------------------------------------------------------------ video
    def _analyse_video(self, path: str, ctx: AgentContext) -> dict:
        fs = get_face_service()
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            raise AgentInputError("Video could not be opened")
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        step = max(1, total // MAX_VIDEO_FRAMES) if total > 0 else 1
        frames: list[tuple[float, np.ndarray]] = []
        idx = 0
        while len(frames) < MAX_VIDEO_FRAMES:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                h, w = frame.shape[:2]
                if max(h, w) > 720:
                    s = 720 / max(h, w)
                    frame = cv2.resize(frame, (int(w * s), int(h * s)))
                frames.append((idx / fps, frame))
            idx += 1
        cap.release()
        if len(frames) < 4:
            raise AgentInputError("Video too short for liveness analysis (need at least 4 frames)")

        per_frame = []
        embeddings = []
        for t, frame in frames:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = fs.detect(frame) if fs.available else []
            fft = fft_highfreq_peaks(gray)
            rec = {"t": round(t, 2), "face": bool(faces), "fft_peaks": fft["max_residual"],
                   "sharpness": laplacian_sharpness(gray)}
            if faces:
                f = faces[0]
                rec.update({"yaw": f.yaw_ratio(), "box": f.box, "landmarks": f.landmarks.copy()})
                # eye patch brightness as a crude blink proxy
                re_, le_ = f.landmarks[0], f.landmarks[1]
                ed = int(max(6, np.linalg.norm(le_ - re_) * 0.22))
                patches = []
                for ex, ey in (re_, le_):
                    ex, ey = int(ex), int(ey)
                    p = gray[max(0, ey - ed // 2):ey + ed // 2, max(0, ex - ed):ex + ed]
                    if p.size:
                        patches.append(float(p.std()))
                rec["eye_texture"] = float(np.mean(patches)) if patches else None
                if len(embeddings) < 10 and len(per_frame) % 3 == 0:
                    emb = fs.embed(frame, f)
                    if emb is not None:
                        embeddings.append((t, emb))
            per_frame.append(rec)

        face_frames = [r for r in per_frame if r["face"]]
        out: dict = {"evidence": [], "quality_issues": [], "frames_analysed": len(per_frame),
                     "duration_s": round(frames[-1][0], 2), "fps": round(fps, 1)}
        face_ratio = len(face_frames) / len(per_frame)
        out["face_presence_ratio"] = round(face_ratio, 2)
        if face_ratio < 0.5:
            out["quality_issues"].append("Face visible in fewer than half of the video frames")

        # Motion statistics: genuine capture shows natural micro-movement.
        motion = 0.0
        yaw_range = 0.0
        if len(face_frames) >= 3:
            lms = np.stack([r["landmarks"] for r in face_frames])
            size = float(np.mean([r["box"][2] for r in face_frames])) + 1e-6
            centred = lms - lms.mean(axis=1, keepdims=True)  # remove translation
            motion = float(np.mean(np.std(centred, axis=0)) / size)
            yaws = [r["yaw"] for r in face_frames]
            yaw_range = float(max(yaws) - min(yaws))
        diffs = [float(np.mean(cv2.absdiff(cv2.cvtColor(frames[i][1], cv2.COLOR_BGR2GRAY),
                                           cv2.cvtColor(frames[i - 1][1], cv2.COLOR_BGR2GRAY))))
                 for i in range(1, len(frames))]
        dup_ratio = float(np.mean([d < 0.6 for d in diffs])) if diffs else 0.0
        out["motion"] = {"landmark_motion": round(motion, 4), "yaw_range": round(yaw_range, 3),
                         "duplicate_frame_ratio": round(dup_ratio, 2)}
        static_risk = ramp(0.006 - motion, 0.0, 0.005) if face_frames else 0.0
        out["evidence"].append(EvidenceItem(
            signal="facial_motion", kind="heuristic", risk=static_risk, value=round(motion, 4),
            description="Facial landmarks are almost rigid across frames (static photo/replay indicator)"
            if static_risk >= 50 else "Natural facial micro-motion observed across frames"))
        out["evidence"].append(EvidenceItem(
            signal="head_movement", kind="heuristic", value=round(yaw_range, 3),
            description=f"Head yaw range {yaw_range:.2f} (nose offset / eye distance)"))
        dup_risk = ramp(dup_ratio, 0.2, 0.7)
        out["evidence"].append(EvidenceItem(
            signal="duplicate_frames", kind="heuristic", risk=dup_risk, value=round(dup_ratio, 2),
            description=f"{dup_ratio:.0%} of sampled frames are near-identical (frozen/looped playback indicator)"
            if dup_risk >= 40 else "No frozen or looped frame sequences"))

        # Blink proxy (eye-region texture dips). Low reliability; reported as heuristic.
        eye = [r.get("eye_texture") for r in face_frames if r.get("eye_texture") is not None]
        blinks = 0
        if len(eye) >= 8:
            e = np.array(eye)
            base = np.median(e)
            below = e < base * 0.72
            blinks = int(np.sum(below[1:] & ~below[:-1]))
            out["evidence"].append(EvidenceItem(
                signal="blink_proxy", kind="heuristic", value=blinks,
                description=f"{blinks} possible blink event(s) from eye-region texture (low-reliability proxy; "
                            "5-point landmarks do not support eye-aspect-ratio)"))
        else:
            out["evidence"].append(EvidenceItem(signal="blink_proxy", kind="unavailable",
                                                description="Not enough face frames for blink analysis"))
        out["blinks"] = blinks

        # Replay via moiré over time.
        peaks = np.array([r["fft_peaks"] for r in per_frame])
        moire_risk = ramp(float(np.median(peaks)), 2.0, 2.6)
        out["evidence"].append(EvidenceItem(
            signal="moire_fft_temporal", kind="heuristic", risk=moire_risk, value=round(float(np.median(peaks)), 3),
            description=f"Median spectral peak residual {np.median(peaks):.2f} per frame"
            + (" — screen re-capture indicator" if moire_risk >= 40 else " — no periodic interference")))
        first = frames[len(frames) // 2][1]
        bezel = _bezel_score(first)
        cast = _screen_color_cast(first)
        out["evidence"].append(EvidenceItem(signal="bezel_frame", kind="heuristic", risk=bezel * 100,
                                            value=round(bezel, 2),
                                            description="Device bezel visible around the recording" if bezel > 0.4
                                            else "No device bezel detected"))
        out["evidence"].append(EvidenceItem(signal="screen_color_cast", kind="heuristic",
                                            risk=ramp(cast, 0.06, 0.22), value=round(cast, 3),
                                            description="Display-like colour cast" if cast > 0.1
                                            else "Colour balance consistent with camera capture"))
        replay_parts = [moire_risk, bezel * 100, ramp(cast, 0.06, 0.22), static_risk, dup_risk]
        strong = sum(1 for v in replay_parts if v >= 50)
        replay = clamp(max(replay_parts) * 0.65 + float(np.mean(replay_parts)) * 0.35 + max(0, strong - 1) * 10)

        # Identity drift across frames (face-swap flicker indicator) using SFace embeddings.
        drift_risk = 0.0
        if len(embeddings) >= 3:
            sims = [fs.cosine(embeddings[0][1], e) for _, e in embeddings[1:]]
            min_sim = float(min(sims))
            drift_risk = ramp(0.55 - min_sim, 0.0, 0.35)
            worst_t = embeddings[1 + int(np.argmin(sims))][0]
            out["identity_drift"] = {"min_similarity": round(min_sim, 3), "mean_similarity": round(float(np.mean(sims)), 3)}
            out["evidence"].append(EvidenceItem(
                signal="identity_consistency", kind="model_prediction", risk=drift_risk, value=round(min_sim, 3),
                timestamp_s=worst_t if drift_risk >= 40 else None,
                description=f"Minimum SFace similarity between frames {min_sim:.2f}"
                + (" — identity flicker, possible face-swap indicator" if drift_risk >= 40 else " — identity stable")))

        # Suspicious frames: no face, or spectral peaks well above median.
        suspicious = []
        med = float(np.median(peaks))
        for (t, frame), r in zip(frames, per_frame):
            score = (0 if r["face"] else 50) + ramp(r["fft_peaks"], 2.0, 2.8) * 0.5
            if score >= 35 or (replay >= 50 and r["fft_peaks"] >= med):
                suspicious.append((score, t, frame))
        suspicious.sort(key=lambda s: -s[0])
        out["suspicious_frames"] = []
        for score, t, frame in suspicious[:3]:
            art = ctx.save_artifact("evidence_frame", frame, {"timestamp_s": t}) if ctx.save_artifact else None
            out["suspicious_frames"].append({"timestamp_s": round(t, 2), "score": round(score, 1), "artifact_id": art})
            out["evidence"].append(EvidenceItem(signal="suspicious_frame", kind="heuristic", risk=clamp(score),
                                                timestamp_s=round(t, 2), artifact_id=art,
                                                description=f"Frame at {t:.2f}s flagged (missing face or strong moiré)"))
        out["replay_risk"] = replay
        out["deepfake_risk"] = drift_risk
        out["liveness_indicators"] = {
            "natural_motion": motion >= 0.006, "head_movement": yaw_range >= 0.08,
            "blink_observed": blinks > 0, "face_consistently_present": face_ratio >= 0.8,
        }
        return out

    # ---------------------------------------------------------------- analyse
    def analyse(self, ctx: AgentContext) -> AgentResult:
        if not ctx.selfie_path and not ctx.video_path:
            raise AgentInputError("No selfie or video submitted")
        fs = get_face_service()
        evidence: list[EvidenceItem] = []
        reasons: list[str] = []
        details: dict = {"inputs": [], "quality_issues": []}
        replay_scores, deepfake_scores = [], []
        confidence = 0.45
        face_crop_saved = None

        if ctx.selfie_path:
            img = cv2.imread(ctx.selfie_path)
            if img is None:
                details["quality_issues"].append("Selfie could not be decoded")
            else:
                details["inputs"].append("selfie")
                r = self._analyse_image(img, ctx)
                evidence += r["evidence"]
                details["selfie"] = {k: v for k, v in r.items() if k not in ("evidence", "faces")}
                details["quality_issues"] += r["quality_issues"]
                replay_scores.append(r["replay_risk"])
                deepfake_scores.append(r["deepfake_risk"])
                if r["faces"] and ctx.save_artifact:
                    face_crop_saved = ctx.save_artifact("face_crop", crop_face(img, r["faces"][0]), {"source": "selfie"})
                if r.get("model_used"):
                    confidence += 0.15

        if ctx.video_path:
            try:
                v = self._analyse_video(ctx.video_path, ctx)
                details["inputs"].append("video")
                evidence += v["evidence"]
                details["video"] = {k: v2 for k, v2 in v.items() if k != "evidence"}
                details["quality_issues"] += v["quality_issues"]
                replay_scores.append(v["replay_risk"])
                deepfake_scores.append(v["deepfake_risk"])
                confidence += 0.2 if v["face_presence_ratio"] >= 0.8 else 0.05
            except AgentInputError as exc:
                details["quality_issues"].append(str(exc))

        if not replay_scores:
            return self.unavailable("Submitted selfie/video could not be analysed", details)

        if not fs.available:
            confidence -= 0.15
        if details["quality_issues"]:
            confidence -= 0.15 * min(2, len(details["quality_issues"]))
        confidence = clamp(confidence, 0.1, 0.85)  # heuristic-led: never fully certain

        replay = float(max(replay_scores))
        deepfake = float(max(deepfake_scores))
        overall = clamp(max(replay, deepfake) * 0.8 + (replay + deepfake) / 2 * 0.2)
        quality_problem = any("No face" in q or "blurry" in q or "exposure" in q or "fewer than half" in q
                              for q in details["quality_issues"])
        if quality_problem:
            overall = max(overall, 30.0)
        details.update({"replay_risk": round(replay, 1), "deepfake_risk": round(deepfake, 1),
                        "face_crop_artifact": face_crop_saved, "quality_problem": quality_problem,
                        "signal_breakdown": {e.signal: round(e.risk, 1) for e in evidence if e.risk is not None}})

        if replay >= 50:
            reasons.append(f"Replay/screen re-capture indicators present (replay risk {replay:.0f}); "
                           "heuristic indicators require confirmation via live challenge")
        if deepfake >= 50:
            reasons.append(f"Face manipulation indicators present (deepfake risk {deepfake:.0f}); "
                           "not conclusive on their own")
        for q in details["quality_issues"]:
            reasons.append(f"Capture quality: {q}")
        if not reasons:
            reasons.append("No replay or manipulation indicators above threshold")

        status = status_from_risk(overall, confidence)
        if quality_problem and status == "clear":
            status = "inconclusive"
        return AgentResult(agent_name=self.name, risk_score=overall, confidence=confidence, status=status,
                           evidence=evidence, reasons=reasons, model_version=self.model_version(), details=details)
