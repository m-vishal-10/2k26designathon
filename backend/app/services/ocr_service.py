"""OCR via Tesseract (pytesseract). Reports unavailability instead of failing."""
from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field

import cv2
import numpy as np

log = logging.getLogger("sentinel.ocr")

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None


@dataclass
class OcrWord:
    text: str
    conf: float
    box: tuple[int, int, int, int]  # x, y, w, h
    line_key: tuple[int, int, int]


@dataclass
class OcrResult:
    available: bool
    engine: str
    text: str = ""
    words: list[OcrWord] = field(default_factory=list)
    mean_confidence: float = 0.0
    error: str | None = None

    def lines(self) -> list[list[OcrWord]]:
        grouped: dict[tuple[int, int, int], list[OcrWord]] = {}
        for w in self.words:
            grouped.setdefault(w.line_key, []).append(w)
        return [sorted(ws, key=lambda w: w.box[0]) for _, ws in sorted(grouped.items())]


def ocr_available() -> bool:
    return pytesseract is not None and shutil.which("tesseract") is not None


def engine_version() -> str:
    if not ocr_available():
        return "tesseract-unavailable"
    try:
        return f"tesseract-{pytesseract.get_tesseract_version()}"
    except Exception:  # noqa: BLE001
        return "tesseract"


def run_ocr(img_bgr: np.ndarray) -> OcrResult:
    if not ocr_available():
        return OcrResult(False, "tesseract", error="Tesseract binary or pytesseract not installed")
    try:
        h, w = img_bgr.shape[:2]
        scale = 1600 / w if w < 1600 else 1.0
        img = cv2.resize(img_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale != 1 else img_bgr
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        data = pytesseract.image_to_data(gray, config="--psm 11", output_type=pytesseract.Output.DICT)
        text = pytesseract.image_to_string(gray, config="--psm 6")
    except Exception as exc:  # noqa: BLE001
        log.warning("OCR failed: %s", exc)
        return OcrResult(False, engine_version(), error=str(exc))
    words: list[OcrWord] = []
    for i, t in enumerate(data["text"]):
        t = (t or "").strip()
        conf = float(data["conf"][i])
        if not t or conf < 0:
            continue
        box = tuple(int(v / scale) for v in (data["left"][i], data["top"][i], data["width"][i], data["height"][i]))
        words.append(OcrWord(t, conf, box, (data["block_num"][i], data["par_num"][i], data["line_num"][i])))
    mean_conf = float(np.mean([w.conf for w in words])) if words else 0.0
    return OcrResult(True, engine_version(), text=text, words=words, mean_confidence=mean_conf)
