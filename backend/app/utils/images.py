"""Image helpers shared by agents."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def load_bgr(path: str | Path) -> np.ndarray | None:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    return img


def decode_bgr(data: bytes) -> np.ndarray | None:
    arr = np.frombuffer(data, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def laplacian_sharpness(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def brightness(gray: np.ndarray) -> float:
    return float(gray.mean())


def noise_sigma(gray: np.ndarray) -> float:
    """Robust noise estimate (median absolute deviation of high-pass residual)."""
    g = gray.astype(np.float32)
    residual = g - cv2.GaussianBlur(g, (3, 3), 0)
    return float(1.4826 * np.median(np.abs(residual - np.median(residual))))


_FFT_CACHE: dict = {}


def _fft_geometry(n: int = 256):
    if n not in _FFT_CACHE:
        yy, xx = np.mgrid[-n // 2:n // 2, -n // 2:n // 2]
        r = np.sqrt(xx ** 2 + yy ** 2).astype(int)
        band = (r > 20) & (r < n // 2 - 3) & (np.abs(xx) > 2) & (np.abs(yy) > 2)
        win = np.outer(np.hanning(n), np.hanning(n)).astype(np.float32)
        _FFT_CACHE[n] = (r, band, win)
    return _FFT_CACHE[n]


def fft_highfreq_peaks(gray: np.ndarray) -> dict[str, float]:
    """Find isolated periodic peaks in the mid/high-frequency spectrum.

    Screen re-captures commonly show moiré / pixel-grid interference, which
    appears as narrow peaks standing well above the radial median of the
    spectrum. Analysed on a native-resolution centre crop (no resampling, so
    the interference frequencies are preserved). Axis-aligned energy is
    excluded because JPEG blocking and borders concentrate there.
    """
    n = 256
    h, w = gray.shape[:2]
    if min(h, w) < n:
        gray = cv2.resize(gray, (max(w, n), max(h, n)))
        h, w = gray.shape[:2]
    crop = gray[h // 2 - n // 2:h // 2 + n // 2, w // 2 - n // 2:w // 2 + n // 2].astype(np.float32)
    crop -= crop.mean()
    r, band, win = _fft_geometry(n)
    mag = np.log1p(np.abs(np.fft.fftshift(np.fft.fft2(crop * win))))
    radial = np.bincount(r.ravel(), weights=mag.ravel()) / np.maximum(1, np.bincount(r.ravel()))
    resid = (mag - radial[r]) * band
    local_max = resid == cv2.dilate(resid.astype(np.float32), np.ones((5, 5), np.uint8))
    peaks = local_max & (resid > 2.2) & band
    return {"peak_count": int(peaks.sum()), "max_residual": float(resid.max()),
            "high_freq_level": float(radial[60:120].mean())}


def jpeg_blockiness(gray: np.ndarray) -> float:
    """Ratio of luminance discontinuity on 8x8 block boundaries vs elsewhere."""
    g = gray.astype(np.float32)
    dx = np.abs(np.diff(g, axis=1))
    if dx.shape[1] < 16:
        return 1.0
    cols = np.arange(dx.shape[1])
    boundary = dx[:, (cols % 8) == 7].mean()
    inner = dx[:, (cols % 8) != 7].mean() + 1e-6
    return float(boundary / inner)


def save_jpeg(path: str | Path, img_bgr: np.ndarray, quality: int = 90) -> None:
    cv2.imwrite(str(path), img_bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])


def read_exif(path: str | Path) -> dict[str, str]:
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            info = {k: str(v) for k, v in (im.info or {}).items() if isinstance(v, (str, int, float))}
    except Exception:  # noqa: BLE001
        return {}
    from PIL.ExifTags import TAGS
    out = {str(TAGS.get(k, k)): str(v)[:120] for k, v in exif.items()}
    for k, v in info.items():
        if k.lower() in {"software", "comment", "description", "parameters", "prompt"}:
            out[k] = str(v)[:200]
    return out
