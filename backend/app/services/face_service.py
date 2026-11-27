"""Face detection (YuNet), landmarks and embeddings (SFace) via OpenCV DNN.

Both are pretrained models from the OpenCV model zoo. If the ONNX files are
missing the service reports itself as unavailable and agents degrade
gracefully instead of guessing.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

import cv2
import numpy as np

from app.config import get_settings

log = logging.getLogger("sentinel.face")

YUNET_FILE = "face_detection_yunet_2023mar.onnx"
SFACE_FILE = "face_recognition_sface_2021dec.onnx"
# OpenCV's published cosine threshold for SFace (same identity if >= 0.363).
SFACE_COSINE_THRESHOLD = 0.363


@dataclass
class Face:
    box: tuple[float, float, float, float]  # x, y, w, h (in original image coordinates)
    landmarks: np.ndarray  # 5x2: right eye, left eye, nose, right mouth, left mouth
    score: float
    raw: np.ndarray  # YuNet raw row (scaled to original coordinates) for alignCrop

    @property
    def area(self) -> float:
        return self.box[2] * self.box[3]

    def yaw_ratio(self) -> float:
        """Signed horizontal nose offset relative to the eye midpoint.

        ~0 when facing the camera; sign indicates turn direction in image space.
        """
        re, le, nose = self.landmarks[0], self.landmarks[1], self.landmarks[2]
        mid = (re + le) / 2
        eye_dist = float(np.linalg.norm(le - re)) + 1e-6
        return float((nose[0] - mid[0]) / eye_dist)


class FaceService:
    _lock = threading.Lock()

    def __init__(self) -> None:
        model_dir = get_settings().model_dir
        self.detector = None
        self.recognizer = None
        self.error: str | None = None
        try:
            det_path, rec_path = model_dir / YUNET_FILE, model_dir / SFACE_FILE
            if not det_path.exists() or not rec_path.exists():
                raise FileNotFoundError(f"Face models not found in {model_dir}. Run scripts/download_models.py")
            self.detector = cv2.FaceDetectorYN.create(str(det_path), "", (320, 320), 0.7, 0.3, 50)
            self.recognizer = cv2.FaceRecognizerSF.create(str(rec_path), "")
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            log.warning("Face models unavailable: %s", exc)

    @property
    def available(self) -> bool:
        return self.detector is not None and self.recognizer is not None

    detector_version = "opencv-zoo/yunet-2023mar"
    recognizer_version = "opencv-zoo/sface-2021dec"

    def detect(self, img: np.ndarray) -> list[Face]:
        if not self.available or img is None:
            return []
        h, w = img.shape[:2]
        scale = min(1.0, 800.0 / max(h, w))
        small = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1 else img
        with self._lock:
            self.detector.setInputSize((small.shape[1], small.shape[0]))
            _, faces = self.detector.detect(small)
        out: list[Face] = []
        if faces is None:
            return out
        for row in faces:
            row = row.copy()
            row[:14] = row[:14] / scale
            lm = row[4:14].reshape(5, 2)
            out.append(Face(box=tuple(float(v) for v in row[:4]), landmarks=lm, score=float(row[14]), raw=row))
        out.sort(key=lambda f: f.area, reverse=True)
        return out

    def embed(self, img: np.ndarray, face: Face) -> np.ndarray | None:
        if not self.available:
            return None
        with self._lock:
            aligned = self.recognizer.alignCrop(img, face.raw)
            return self.recognizer.feature(aligned).copy()

    def cosine(self, a: np.ndarray, b: np.ndarray) -> float:
        with self._lock:
            return float(self.recognizer.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


_instance: FaceService | None = None
_init_lock = threading.Lock()


def get_face_service() -> FaceService:
    global _instance
    with _init_lock:
        if _instance is None:
            _instance = FaceService()
    return _instance


def crop_face(img: np.ndarray, face: Face, pad: float = 0.35) -> np.ndarray:
    x, y, w, h = face.box
    px, py = w * pad, h * pad
    x0, y0 = max(0, int(x - px)), max(0, int(y - py))
    x1, y1 = min(img.shape[1], int(x + w + px)), min(img.shape[0], int(y + h + py))
    return img[y0:y1, x0:x1].copy()
