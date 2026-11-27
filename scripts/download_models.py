"""Download the pretrained OpenCV-zoo face models and public-domain sample faces.

Usage: python scripts/download_models.py
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "backend" / "data" / "models"
SAMPLES = ROOT / "backend" / "data" / "samples"

FILES = [
    (MODELS / "face_detection_yunet_2023mar.onnx",
     "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"),
    (MODELS / "face_recognition_sface_2021dec.onnx",
     "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"),
    (SAMPLES / "grace_hopper.png", "https://raw.githubusercontent.com/opencv/opencv_extra/4.x/testdata/dnn/grace_hopper_227.png"),
]


def main() -> int:
    MODELS.mkdir(parents=True, exist_ok=True)
    SAMPLES.mkdir(parents=True, exist_ok=True)
    for path, url in FILES:
        if path.exists() and path.stat().st_size > 10_000:
            print(f"✓ {path.name} already present")
            continue
        print(f"↓ {path.name}")
        urllib.request.urlretrieve(url, path)
        print(f"  sha256 {hashlib.sha256(path.read_bytes()).hexdigest()[:16]}…  {path.stat().st_size} bytes")
    astro = SAMPLES / "astronaut.png"
    if not astro.exists():
        try:
            import cv2
            from skimage import data
            cv2.imwrite(str(astro), cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR))
            print("✓ astronaut.png exported from scikit-image (public domain NASA image)")
        except Exception as exc:  # noqa: BLE001
            print(f"! could not export astronaut sample: {exc}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
