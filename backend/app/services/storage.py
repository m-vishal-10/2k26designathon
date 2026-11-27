"""Secure evidence storage: type/size validation and opaque file names."""
from __future__ import annotations

import hashlib
import io
import secrets
from pathlib import Path

import cv2
from PIL import Image
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Document

IMAGE_FORMATS = {"JPEG": ("image/jpeg", "jpg"), "PNG": ("image/png", "png"), "WEBP": ("image/webp", "webp")}


class UploadError(ValueError):
    pass


def _video_signature(data: bytes) -> tuple[str, str] | None:
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand.startswith(b"qt"):
            return "video/quicktime", "mov"
        return "video/mp4", "mp4"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm", "webm"
    if data[:4] == b"RIFF" and data[8:12] == b"AVI ":
        return "video/x-msvideo", "avi"
    return None


def validate_image(data: bytes) -> tuple[str, str, dict]:
    settings = get_settings()
    if not data:
        raise UploadError("Empty file")
    if len(data) > settings.max_image_mb * 1024 * 1024:
        raise UploadError(f"Image exceeds {settings.max_image_mb} MB limit")
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = im.format
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            size = im.size
    except Exception as exc:  # noqa: BLE001
        raise UploadError("File is not a valid image") from exc
    if fmt not in IMAGE_FORMATS:
        raise UploadError(f"Unsupported image format {fmt}; use JPEG, PNG or WEBP")
    if min(size) < 64 or max(size) > 8000:
        raise UploadError("Image dimensions must be between 64 and 8000 pixels")
    mime, ext = IMAGE_FORMATS[fmt]
    return mime, ext, {"width": size[0], "height": size[1], "format": fmt}


def validate_video(data: bytes) -> tuple[str, str, dict]:
    settings = get_settings()
    if not data:
        raise UploadError("Empty file")
    if len(data) > settings.max_video_mb * 1024 * 1024:
        raise UploadError(f"Video exceeds {settings.max_video_mb} MB limit")
    sig = _video_signature(data)
    if not sig:
        raise UploadError("Unsupported video container; use MP4, WEBM, MOV or AVI")
    return sig[0], sig[1], {}


def session_dir(session_id: str) -> Path:
    if not session_id.replace("-", "").isalnum():
        raise UploadError("Invalid session id")
    d = get_settings().upload_dir / session_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def store_bytes(db: Session, session_id: str, kind: str, data: bytes, mime: str, ext: str,
                meta: dict | None = None) -> Document:
    path = session_dir(session_id) / f"{kind}_{secrets.token_hex(8)}.{ext}"
    path.write_bytes(data)
    path.chmod(0o600)
    doc = Document(session_id=session_id, kind=kind, path=str(path), mime_type=mime,
                   sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), meta=meta or {})
    db.add(doc)
    db.flush()
    return doc


def store_image_array(db: Session, session_id: str, kind: str, img_bgr, meta: dict | None = None,
                      quality: int = 88) -> Document:
    ok, buf = cv2.imencode(".jpg", img_bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise UploadError("Failed to encode generated image")
    return store_bytes(db, session_id, kind, buf.tobytes(), "image/jpeg", "jpg", meta)


def store_upload(db: Session, session_id: str, kind: str, data: bytes) -> Document:
    if kind == "video":
        mime, ext, meta = validate_video(data)
        path = session_dir(session_id) / f"probe_{secrets.token_hex(4)}.{ext}"
        path.write_bytes(data)
        cap = cv2.VideoCapture(str(path))
        ok = cap.isOpened() and cap.read()[0]
        meta.update({"fps": cap.get(cv2.CAP_PROP_FPS), "frames": cap.get(cv2.CAP_PROP_FRAME_COUNT)})
        cap.release()
        path.unlink(missing_ok=True)
        if not ok:
            raise UploadError("Video could not be decoded")
    else:
        mime, ext, meta = validate_image(data)
    # Replace any previous evidence of the same kind for this session.
    for old in db.query(Document).filter_by(session_id=session_id, kind=kind).all():
        Path(old.path).unlink(missing_ok=True)
        db.delete(old)
    return store_bytes(db, session_id, kind, data, mime, ext, meta)
