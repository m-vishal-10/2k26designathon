"""Shared synthetic-asset generation helpers (documents, selfies, videos).

All documents are clearly marked SYNTHETIC SPECIMEN and do not reproduce any
government emblem or security feature. Faces come from two public-domain test
images bundled under backend/data/samples (NASA astronaut portrait from
scikit-image, US Navy portrait of Grace Hopper from the OpenCV test data).
"""
from __future__ import annotations

import io
import random
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "backend" / "data" / "samples"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for cand in (FONT_DIR / name, Path(cv2.__file__).parent / name):
        if cand.exists():
            return ImageFont.truetype(str(cand), size)
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size)


def serif_font(size: int) -> ImageFont.FreeTypeFont:
    for cand in (FONT_DIR / "DejaVuSerif-Bold.ttf", FONT_DIR / "DejaVuSerif.ttf"):
        if cand.exists():
            return ImageFont.truetype(str(cand), size)
    return font(size, True)


def base_faces() -> dict[str, np.ndarray]:
    faces = {}
    for name in ("astronaut", "grace_hopper"):
        img = cv2.imread(str(SAMPLES / f"{name}.png"))
        if img is None:
            raise FileNotFoundError(f"Missing sample face {name}.png; run scripts/download_models.py")
        if img.shape[0] < 400:
            img = cv2.resize(img, (512, 512), interpolation=cv2.INTER_CUBIC)
        faces[name] = img
    return faces


# --------------------------------------------------------------------- faces
def jitter_portrait(img: np.ndarray, rng: random.Random, out_size=(480, 600)) -> np.ndarray:
    h, w = img.shape[:2]
    ang = rng.uniform(-4, 4)
    scale = rng.uniform(0.95, 1.08)
    M = cv2.getRotationMatrix2D((w / 2 + rng.uniform(-8, 8), h / 2 + rng.uniform(-8, 8)), ang, scale)
    out = cv2.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REFLECT)
    out = cv2.resize(out, out_size, interpolation=cv2.INTER_CUBIC)
    alpha, beta = rng.uniform(0.9, 1.1), rng.uniform(-12, 12)
    out = cv2.convertScaleAbs(out, alpha=alpha, beta=beta)
    noise = np.random.default_rng(rng.randrange(1 << 30)).normal(0, rng.uniform(2.0, 4.0), out.shape)
    return np.clip(out.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def make_selfie(face: np.ndarray, rng: random.Random) -> np.ndarray:
    return jitter_portrait(face, rng)


def make_blurry(selfie: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(selfie, (0, 0), 7)


def screen_replay(img: np.ndarray, rng: random.Random, bezel: bool = True) -> np.ndarray:
    """Simulate photographing an image displayed on a screen."""
    h, w = img.shape[:2]
    out = img.astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    f1, f2 = rng.uniform(0.55, 0.9), rng.uniform(0.35, 0.6)
    th = rng.uniform(0, np.pi)
    moire = (np.sin(f1 * (xx * np.cos(th) + yy * np.sin(th))) + np.sin(f2 * (xx * np.sin(th) - yy * np.cos(th))))
    out += moire[..., None] * rng.uniform(12, 18)
    # pixel grid
    grid = ((xx.astype(int) % 3 == 0) | (yy.astype(int) % 3 == 0)).astype(np.float32)
    out *= (1 - 0.08 * grid[..., None])
    # display colour cast + gamma
    out[..., 0] *= rng.uniform(1.12, 1.25)
    out[..., 2] *= rng.uniform(0.78, 0.88)
    out = 255 * np.power(np.clip(out / 255, 0, 1), rng.uniform(0.8, 0.9))
    # glare
    cx, cy = rng.randrange(w // 4, 3 * w // 4), rng.randrange(h // 6, h // 2)
    glare = np.exp(-(((xx - cx) / (w * 0.08)) ** 2 + ((yy - cy) / (h * 0.05)) ** 2))
    out += glare[..., None] * 230
    out = np.clip(out, 0, 255).astype(np.uint8)
    if bezel:
        b = int(min(h, w) * rng.uniform(0.06, 0.09))
        framed = np.full((h + 2 * b, w + 2 * b, 3), rng.randrange(8, 20), np.uint8)
        framed[b:b + h, b:b + w] = out
        out = cv2.resize(framed, (w, h))
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def face_swap(target: np.ndarray, donor: np.ndarray, fs, rng: random.Random) -> np.ndarray:
    """Crude face swap: paste the donor face over the target face and smooth it."""
    tf = fs.detect(target)
    df = fs.detect(donor)
    if not tf or not df:
        return target
    x, y, w, h = [int(v) for v in tf[0].box]
    dx, dy, dw, dh = [int(v) for v in df[0].box]
    patch = donor[max(0, dy):dy + dh, max(0, dx):dx + dw]
    patch = cv2.resize(patch, (w, h))
    # GAN-like over-smoothing removes the sensor noise present in the rest of the frame
    patch = cv2.GaussianBlur(cv2.bilateralFilter(patch, 9, 75, 75), (0, 0), 1.1)
    mask = np.zeros((h, w), np.uint8)
    cv2.ellipse(mask, (w // 2, h // 2), (int(w * 0.45), int(h * 0.48)), 0, 0, 360, 255, -1)
    center = (x + w // 2, y + h // 2)
    try:
        out = cv2.seamlessClone(patch, target, mask, center, cv2.NORMAL_CLONE)
    except cv2.error:
        out = target.copy()
        out[y:y + h, x:x + w][mask > 0] = patch[mask > 0]
    return out


# ----------------------------------------------------------------- documents
CARD_W, CARD_H = 1012, 638
DOC_TITLES = {
    "pan": ("PERMANENT ACCOUNT NUMBER CARD — DEMO", (230, 238, 246), (26, 58, 110)),
    "aadhaar": ("RESIDENT IDENTITY CARD — DEMO", (246, 242, 232), (130, 60, 20)),
    "generic": ("NATIONAL IDENTITY CARD — DEMO", (234, 244, 236), (24, 96, 60)),
}


def render_document(doc_type: str, person: dict, face_img: np.ndarray | None, rng: random.Random,
                    expiry: str | None = None) -> tuple[Image.Image, dict]:
    """Render a synthetic card. Returns (PIL image, field layout boxes)."""
    title, bg, accent = DOC_TITLES[doc_type]
    img = Image.new("RGB", (CARD_W, CARD_H), bg)
    d = ImageDraw.Draw(img)
    # subtle guilloche-like background pattern
    for i in range(0, CARD_W, 14):
        d.line([(i, 0), (i - 200, CARD_H)], fill=tuple(max(0, c - 6) for c in bg), width=1)
    d.rectangle([0, 0, CARD_W, 92], fill=accent)
    d.text((32, 26), title, font=font(30, True), fill=(255, 255, 255))
    d.text((CARD_W - 300, CARD_H - 44), "SYNTHETIC SPECIMEN", font=font(24, True), fill=(200, 60, 60))
    if face_img is not None:
        face = Image.fromarray(cv2.cvtColor(face_img, cv2.COLOR_BGR2RGB)).resize((250, 312))
        if doc_type != "generic":
            face = face.convert("L").convert("RGB") if rng.random() < 0.3 else face
        img.paste(face, (40, 130))
        d.rectangle([40, 130, 290, 442], outline=accent, width=3)
    number = person["document_number"]
    if doc_type == "aadhaar":
        number = " ".join(number[i:i + 4] for i in range(0, 12, 4))
    rows = [("Name", person["full_name"].upper()), ("Date of Birth", person["dob_display"])]
    if doc_type == "pan":
        rows.insert(1, ("Father Name", person.get("father_name", "R KUMAR").upper()))
        rows.append(("PAN", number))
    elif doc_type == "aadhaar":
        rows.append(("Gender", person.get("gender", "F")))
        rows.append(("Aadhaar No", number))
    else:
        rows.append(("ID No", number))
        rows.append(("Expiry", expiry or "31/12/2031"))
    layout = {}
    y = 140
    lf, vf = font(26), font(30, True)
    for label, value in rows:
        d.text((330, y), f"{label}:", font=lf, fill=(60, 60, 60))
        lw = d.textlength(f"{label}: ", font=lf)
        vx = 330 + int(lw)
        d.text((vx, y - 2), value, font=vf, fill=(15, 15, 15))
        vw = int(d.textlength(value, font=vf))
        layout[label] = (vx, y - 2, vw, 36, value)
        y += 70
    d.text((330, y + 10), "Issued for demonstration purposes only", font=font(18), fill=(110, 110, 110))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    return img, layout


def jpeg_bytes(img: Image.Image, quality: int, exif: dict | None = None) -> bytes:
    buf = io.BytesIO()
    kwargs = {"quality": quality}
    if exif:
        ex = Image.Exif()
        for tag, val in exif.items():
            ex[tag] = val
        kwargs["exif"] = ex.tobytes()
    img.save(buf, "JPEG", **kwargs)
    return buf.getvalue()


EXIF_MAKE, EXIF_MODEL, EXIF_SOFTWARE = 0x010F, 0x0110, 0x0131


def capture_document(img: Image.Image, rng: random.Random) -> bytes:
    """Simulate a phone scan of the card: slight noise and camera EXIF."""
    arr = np.asarray(img).astype(np.float32)
    arr += np.random.default_rng(rng.randrange(1 << 30)).normal(0, 2.5, arr.shape)
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    return jpeg_bytes(out, 92, {EXIF_MAKE: "DemoPhone", EXIF_MODEL: "SyntheticCam 1"})


def tamper_document(original_jpeg: bytes, layout: dict, field: str, new_value: str, rng: random.Random,
                    software: str | None = "Adobe Photoshop 25.0") -> bytes:
    """Overwrite one field value, as a fraudster editing a scanned card would."""
    img = Image.open(io.BytesIO(original_jpeg)).convert("RGB")
    d = ImageDraw.Draw(img)
    x, y, w, h, _ = layout[field]
    arr = np.asarray(img)
    bg = tuple(int(c) for c in np.median(arr[y - 6:y - 2, x:x + max(w, 200)].reshape(-1, 3), axis=0))
    pad_w = max(w, int(d.textlength(new_value, font=font(34, True)))) + 24
    d.rectangle([x - 4, y - 2, x + pad_w, y + h + 4], fill=bg)
    d.text((x + rng.randint(2, 6), y - 6 + rng.randint(-2, 2)), new_value, font=font(34, True), fill=(25, 25, 30))
    exif = {EXIF_SOFTWARE: software} if software else None
    return jpeg_bytes(img, 96, exif)


# --------------------------------------------------------------------- video
def smooth_warp(img: np.ndarray, rng: np.random.Generator, amp: float, phase: float) -> np.ndarray:
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = amp * np.sin(2 * np.pi * (yy / h * 1.5 + phase)) * np.exp(-((xx - w / 2) / (w * 0.35)) ** 2)
    dy = amp * np.cos(2 * np.pi * (xx / w * 1.2 + phase * 0.7)) * np.exp(-((yy - h * 0.55) / (h * 0.3)) ** 2)
    return cv2.remap(img, xx + dx, yy + dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def write_video(path: Path, frames: list[np.ndarray], fps: float = 12.0) -> None:
    h, w = frames[0].shape[:2]
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for f in frames:
        vw.write(f)
    vw.release()


def genuine_video(face: np.ndarray, rng: random.Random, n: int = 30) -> list[np.ndarray]:
    nrng = np.random.default_rng(rng.randrange(1 << 30))
    base = cv2.resize(face, (360, 450))
    frames = []
    for i in range(n):
        t = i / n
        h, w = base.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), 3 * np.sin(2 * np.pi * t), 1 + 0.02 * np.sin(4 * np.pi * t))
        M[0, 2] += 6 * np.sin(2 * np.pi * t * 1.3)
        f = cv2.warpAffine(base, M, (w, h), borderMode=cv2.BORDER_REFLECT)
        f = smooth_warp(f, nrng, amp=4.0, phase=t * 2)
        f = cv2.convertScaleAbs(f, alpha=1 + 0.05 * np.sin(2 * np.pi * t), beta=0)
        f = np.clip(f.astype(np.float32) + nrng.normal(0, 3, f.shape), 0, 255).astype(np.uint8)
        frames.append(f)
    return frames


def replay_video(face: np.ndarray, rng: random.Random, n: int = 30) -> list[np.ndarray]:
    still = screen_replay(cv2.resize(face, (360, 450)), rng)
    frames = []
    nrng = np.random.default_rng(rng.randrange(1 << 30))
    current = still
    for i in range(n):
        if i % 3 == 0:  # low-fps playback: frames repeat
            h, w = still.shape[:2]
            M = np.float32([[1, 0, nrng.normal(0, 1.2)], [0, 1, nrng.normal(0, 1.2)]])
            current = cv2.warpAffine(still, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
        frames.append(current.copy())
    return frames
