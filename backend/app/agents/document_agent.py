"""Document forensics agent.

Format and checksum validation only checks *structure*; it is never presented
as proof of authenticity, and no government system is contacted.
"""
from __future__ import annotations

import io
import re
from datetime import date

import cv2
import numpy as np
from PIL import Image

from app.agents.base import AgentContext, AgentInputError, BaseAgent, clamp, ramp
from app.schemas.agent import AgentResult, EvidenceItem, status_from_risk
from app.services.face_service import crop_face, get_face_service
from app.services.ocr_service import OcrResult, engine_version, run_ocr
from app.utils.identifiers import (mask_document_number, normalise_document_number, ocr_candidates,
                                   validate_document_number)
from app.utils.images import laplacian_sharpness, read_exif

EDITING_SOFTWARE = ("photoshop", "gimp", "canva", "pixlr", "paint.net", "affinity", "snapseed", "picsart", "fotor")
GENERATOR_HINTS = ("stable diffusion", "midjourney", "dall", "firefly", "comfyui", "automatic1111", "novelai",
                   "generative", "sdxl", "flux")

DATE_RE = re.compile(r"\b(\d{2})[/\-.](\d{2})[/\-.](\d{4})\b")
PAN_IN_TEXT = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b")
AADHAAR_IN_TEXT = re.compile(r"\b(\d{4}\s?\d{4}\s?\d{4})\b")
LABELS = {
    "full_name": ("NAME",),
    "date_of_birth": ("DOB", "DATE OF BIRTH", "BIRTH"),
    "document_number": ("ID NO", "ID NUMBER", "DOCUMENT NO", "PAN", "NUMBER", "AADHAAR NO", "CARD NO"),
    "expiry_date": ("EXPIRY", "VALID UNTIL", "VALID TILL", "EXPIRES", "DATE OF EXPIRY"),
    "father_name": ("FATHER",),
    "gender": ("GENDER", "SEX"),
}


def _parse_date(s: str) -> date | None:
    m = DATE_RE.search(s or "")
    if not m:
        return None
    d, mth, y = (int(x) for x in m.groups())
    try:
        return date(y, mth, d)
    except ValueError:
        return None


def ela_analysis(img_bytes: bytes, quality: int = 90) -> tuple[np.ndarray, np.ndarray]:
    """Luminance Error Level Analysis. Returns (error map float32, colour heatmap BGR).

    Luminance-only ELA avoids false hot-spots on saturated coloured print
    (an artefact of chroma subsampling rather than editing).
    """
    with Image.open(io.BytesIO(img_bytes)) as im:
        original = im.convert("RGB")
    buf = io.BytesIO()
    original.save(buf, "JPEG", quality=quality)
    buf.seek(0)
    with Image.open(buf) as resaved_im:
        resaved = np.asarray(resaved_im.convert("L"), dtype=np.float32)
    orig = np.asarray(original.convert("L"), dtype=np.float32)
    diff = np.abs(orig - resaved)
    scale = 255.0 / max(1.0, float(np.percentile(diff, 99.7)))
    vis = np.clip(diff * scale, 0, 255).astype(np.uint8)
    heat = cv2.applyColorMap(vis, cv2.COLORMAP_INFERNO)
    return diff, heat


def suspicious_regions(ela: np.ndarray, block: int = 16,
                       exclude: list[tuple[int, int, int, int]] | None = None) -> tuple[list[dict], dict]:
    """Blocks whose error level is far above the document's typical level.

    ``exclude`` boxes (x, y, w, h) cover regions such as the holder photo whose
    natural texture yields a high error level without any editing.
    """
    h, w = ela.shape
    bh, bw = h // block, w // block
    if bh < 4 or bw < 4:
        return [], {}
    blocks = ela[: bh * block, : bw * block].reshape(bh, block, bw, block).mean(axis=(1, 3))
    valid = np.ones_like(blocks, dtype=bool)
    for (ex, ey, ew, eh) in exclude or []:
        valid[max(0, ey // block):(ey + eh) // block + 1, max(0, ex // block):(ex + ew) // block + 1] = False
    ref = blocks[valid] if valid.any() else blocks.ravel()
    med = float(np.median(ref))
    mad = float(np.median(np.abs(ref - med))) + 0.15
    z = (blocks - med) / mad
    z[~valid] = 0
    mask = (z > 4.5).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((2, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    regions = []
    for i in range(1, n):
        x, y, ww, hh, area = stats[i]
        if area < 3:
            continue
        reg = blocks[labels == i]
        regions.append({
            "x": int(x * block), "y": int(y * block), "w": int(ww * block), "h": int(hh * block),
            "mean_error": round(float(reg.mean()), 3), "z_score": round(float(z[labels == i].mean()), 2),
            "area_ratio": round(float(area / (bh * bw)), 4),
        })
    regions.sort(key=lambda r: -r["z_score"])
    stats_out = {"median_block_error": round(med, 3), "max_block_z": round(float(z.max()), 2),
                 "flagged_block_ratio": round(float(mask.mean()), 4)}
    return regions[:6], stats_out


def find_photo_box(img: np.ndarray, face) -> tuple[int, int, int, int]:
    """Locate the holder-photo rectangle that contains the detected face."""
    x, y, w, h = (int(v) for v in face.box)
    H, W = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 40, 120)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in contours:
        bx, by, bw, bh = cv2.boundingRect(c)
        area = bw * bh
        if not (bx <= x and by <= y and bx + bw >= x + w and by + bh >= y + h):
            continue
        if area > 0.45 * W * H or area < 1.5 * w * h:
            continue
        rect_fill = cv2.contourArea(cv2.convexHull(c)) / max(1, area)
        if rect_fill > 0.85 and (best is None or area < best[2] * best[3]):
            best = (bx, by, bw, bh)
    if best is None:
        best = (int(x - w * 1.0), int(y - h * 0.9), int(w * 3.0), int(h * 2.9))
    m = 12
    return (best[0] - m, best[1] - m, best[2] + 2 * m, best[3] + 2 * m)


def extract_fields(ocr: OcrResult, doc_type: str) -> tuple[dict, dict]:
    """Return (fields, field_boxes). Field values are raw (not masked)."""
    fields: dict[str, str] = {}
    boxes: dict[str, tuple[int, int, int, int]] = {}
    for line in ocr.lines():
        text = " ".join(w.text for w in line)
        if ":" not in text:
            continue
        label, _, value = text.partition(":")
        label_u = label.strip().upper()
        value = value.strip()
        if not value:
            continue
        for key, keys in LABELS.items():
            if key in fields:
                continue
            if any(label_u.endswith(k) or label_u == k for k in keys):
                if key == "full_name" and ("FATHER" in label_u or "MOTHER" in label_u):
                    continue
                fields[key] = value
                vwords = [w for w in line if w.text not in label.split()] or line
                x0 = min(w.box[0] for w in vwords)
                y0 = min(w.box[1] for w in vwords)
                x1 = max(w.box[0] + w.box[2] for w in vwords)
                y1 = max(w.box[1] + w.box[3] for w in vwords)
                boxes[key] = (x0, y0, x1 - x0, y1 - y0)
                break
    full_text = ocr.text.upper()
    if "document_number" not in fields:
        if doc_type == "pan":
            m = PAN_IN_TEXT.search(full_text.replace(" ", ""))
            if m:
                fields["document_number"] = m.group(1)
        elif doc_type == "aadhaar":
            m = AADHAAR_IN_TEXT.search(full_text)
            if m:
                fields["document_number"] = m.group(1)
    return fields, boxes


def _line_geometry(ocr: OcrResult, field_boxes: dict) -> tuple[list[EvidenceItem], float, list[str]]:
    """Font size / alignment anomaly checks on labelled value lines."""
    if len(field_boxes) < 3:
        return [], 0.0, []
    heights = {k: b[3] for k, b in field_boxes.items()}
    lefts = {k: b[0] for k, b in field_boxes.items()}
    med_h = float(np.median(list(heights.values())))
    med_x = float(np.median(list(lefts.values())))
    evidence, flagged, risk = [], [], 0.0
    for k in field_boxes:
        dh = abs(heights[k] - med_h) / (med_h + 1e-6)
        dx = abs(lefts[k] - med_x) / (med_h * 4 + 1e-6)
        r = clamp(ramp(dh, 0.15, 0.45) * 0.7 + ramp(dx, 0.4, 1.5) * 0.3)
        if r >= 35:
            flagged.append(k)
            evidence.append(EvidenceItem(
                signal="font_alignment", kind="heuristic", risk=r,
                value={"field": k, "height_deviation": round(dh, 2), "offset_deviation": round(dx, 2)},
                description=f"'{k}' text height/alignment deviates from other fields "
                            f"(height {dh:.0%} off median) — possible re-typed field"))
        risk = max(risk, r)
    return evidence, risk, flagged


class DocumentAgent(BaseAgent):
    name = "document_agent"
    version = "1.2.0"
    description = "Document tampering forensics, OCR field extraction and format validation"

    def model_version(self) -> str:
        return f"{self.name}@{self.version}|ocr:{engine_version()}|ela-q90|ai-doc-classifier:unavailable"

    def analyse(self, ctx: AgentContext) -> AgentResult:
        if not ctx.document_path:
            raise AgentInputError("No identity document submitted")
        with open(ctx.document_path, "rb") as fh:
            raw = fh.read()
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise AgentInputError("Identity document image could not be decoded")
        doc_type = ctx.applicant.document_type
        evidence: list[EvidenceItem] = []
        reasons: list[str] = []
        components: dict[str, tuple[float, float]] = {}  # name -> (risk, reliability)
        details: dict = {"document_type": doc_type}

        # ---- quality
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        sharp = laplacian_sharpness(gray)
        quality_issues = []
        if sharp < 40:
            quality_issues.append("Document image is blurry")
        if min(img.shape[:2]) < 300:
            quality_issues.append("Document resolution is low")
        details["quality"] = {"sharpness": round(sharp, 1), "width": img.shape[1], "height": img.shape[0],
                              "issues": quality_issues}

        # ---- metadata
        meta = read_exif(ctx.document_path)
        meta_lower = " ".join(f"{k}={v}" for k, v in meta.items()).lower()
        meta_risk = 0.0
        meta_findings = []
        if any(s in meta_lower for s in EDITING_SOFTWARE):
            meta_risk = 70.0
            meta_findings.append("Image metadata names image-editing software")
        if any(s in meta_lower for s in GENERATOR_HINTS):
            meta_risk = 85.0
            meta_findings.append("Image metadata contains generative-AI tool markers")
        details["metadata"] = {"fields": {k: v for k, v in list(meta.items())[:12]}, "findings": meta_findings}
        evidence.append(EvidenceItem(
            signal="metadata", kind="rule", risk=meta_risk, value=meta_findings or None,
            description="; ".join(meta_findings) if meta_findings else
            ("No editing or generator markers in metadata" if meta else "No metadata present (common after re-encoding; not suspicious alone)")))
        components["metadata"] = (meta_risk, 0.8)

        # ---- document face (identity agent input; photo area excluded from ELA)
        fs = get_face_service()
        doc_faces = fs.detect(img) if fs.available else []
        if doc_faces:
            face = doc_faces[0]
            ctx.shared["doc_face"] = (img, face)
            if ctx.save_artifact:
                details["doc_face_artifact"] = ctx.save_artifact("doc_face", crop_face(img, face), {"source": "document"})
        details["doc_face_found"] = bool(doc_faces)

        photo_boxes = [find_photo_box(img, f) for f in doc_faces[:1]]
        # ---- ELA
        ela, heat = ela_analysis(raw)
        regions, ela_stats = suspicious_regions(ela, exclude=photo_boxes)
        ela_stats["excluded_photo_regions"] = [list(b) for b in photo_boxes]
        heat_id = ctx.save_artifact("ela_heatmap", heat, {"method": "ELA q90"}) if ctx.save_artifact else None
        top_z = regions[0]["z_score"] if regions else 0.0
        ela_risk = ramp(top_z, 4.5, 9.0) if regions else 0.0
        details["ela"] = {"heatmap_artifact": heat_id, "regions": regions, **ela_stats}
        evidence.append(EvidenceItem(
            signal="error_level_analysis", kind="heuristic", risk=ela_risk, artifact_id=heat_id,
            value={"regions": len(regions), "max_z": top_z},
            description=f"{len(regions)} region(s) with compression error inconsistent with the rest of the document"
            if regions else "Compression error level is uniform across the document"))
        components["ela"] = (ela_risk, 0.75)

        # ---- OCR + fields
        ocr = run_ocr(img)
        fields: dict = {}
        boxes: dict = {}
        if not ocr.available:
            evidence.append(EvidenceItem(signal="ocr", kind="unavailable", description=ocr.error or "OCR unavailable"))
        else:
            fields, boxes = extract_fields(ocr, doc_type)
            evidence.append(EvidenceItem(
                signal="ocr", kind="model_prediction", value=round(ocr.mean_confidence, 1),
                description=f"Tesseract extracted {len(fields)} field(s), mean word confidence {ocr.mean_confidence:.0f}"))
        details["ocr"] = {"available": ocr.available, "engine": ocr.engine,
                          "mean_confidence": round(ocr.mean_confidence, 1), "text_excerpt": _redact(ocr.text)[:600]}

        # ---- per-field error level: edited text was compressed fewer times than the rest of the
        # printed text, so its error level stands out against the other text fields.
        field_ela = {}
        for key, (x, y, w, h) in boxes.items():
            patch = ela[max(0, y):y + h, max(0, x):x + w]
            if patch.size >= 50:
                field_ela[key] = float(np.mean(np.sort(patch.ravel())[-max(1, patch.size // 5):]))
        overlap_risk, overlapped = 0.0, []
        if len(field_ela) >= 3:
            med = float(np.median(list(field_ela.values()))) + 1e-6
            ratios = {k: v / med for k, v in field_ela.items()}
            details["field_error_ratios"] = {k: round(v, 2) for k, v in ratios.items()}
            for key, ratio in ratios.items():
                r = ramp(ratio, 1.25, 1.6)
                if r >= 35:
                    overlapped.append(key)
                overlap_risk = max(overlap_risk, r)
            overlapped.sort(key=lambda k: -ratios[k])
            evidence.append(EvidenceItem(
                signal="edited_field_region", kind="heuristic", risk=overlap_risk,
                value=details["field_error_ratios"], artifact_id=details.get("annotated_artifact"),
                description=(f"Error level of the {', '.join(overlapped)} field is {max(ratios.values()):.2f}x the other "
                             "text fields — consistent with text re-typed after the card was captured")
                if overlapped else "Error level is consistent across all text fields"))
        else:
            evidence.append(EvidenceItem(signal="edited_field_region", kind="unavailable",
                                         description="Too few text fields located to compare error levels"))
        components["field_overlap"] = (overlap_risk, 0.9)
        if overlapped and ctx.save_artifact:
            annotated = img.copy()
            for key in overlapped:
                x, y, w, h = boxes[key]
                cv2.rectangle(annotated, (x - 6, y - 6), (x + w + 6, y + h + 6), (0, 0, 255), 3)
            for r in regions:
                cv2.rectangle(annotated, (r["x"], r["y"]), (r["x"] + r["w"], r["y"] + r["h"]), (0, 140, 255), 2)
            details["annotated_artifact"] = ctx.save_artifact("ela_annotated", annotated, {"fields": overlapped})

        # ---- font / alignment
        font_ev, font_risk, font_flagged = _line_geometry(ocr, boxes) if ocr.available else ([], 0.0, [])
        evidence += font_ev
        if not font_ev and ocr.available and len(boxes) >= 3:
            evidence.append(EvidenceItem(signal="font_alignment", kind="heuristic", risk=0,
                                         description="Field text heights and alignment are consistent"))
        components["font"] = (font_risk, 0.6)

        # ---- format / date validation (rules)
        fmt_risk = 0.0
        number_raw = fields.get("document_number")
        if number_raw:
            ok, msg = validate_document_number(doc_type, number_raw)
            if not ok:
                for cand in ocr_candidates(doc_type, number_raw)[1:]:
                    if validate_document_number(doc_type, cand)[0]:
                        ok, msg = True, validate_document_number(doc_type, cand)[1] + " after OCR character correction"
                        break
            fmt_risk = max(fmt_risk, 0 if ok else 55)
            evidence.append(EvidenceItem(signal="document_number_format", kind="rule", risk=0 if ok else 55,
                                         value=ok, description=f"Document number: {msg} (format check only)"))
        elif ocr.available:
            fmt_risk = max(fmt_risk, 25)
            evidence.append(EvidenceItem(signal="document_number_format", kind="rule", risk=25,
                                         description="Document number not found on the document"))
        dob = _parse_date(fields.get("date_of_birth", ""))
        if fields.get("date_of_birth") and not dob:
            fmt_risk = max(fmt_risk, 35)
            evidence.append(EvidenceItem(signal="date_format", kind="rule", risk=35,
                                         description="Date of birth on document is not a valid DD/MM/YYYY date"))
        elif dob:
            age = (date.today() - dob).days / 365.25
            ok = 16 <= age <= 110
            evidence.append(EvidenceItem(signal="date_format", kind="rule", risk=0 if ok else 40,
                                         description=f"Date of birth valid; implied age {age:.0f}" if ok
                                         else f"Implied age {age:.0f} is implausible"))
            if not ok:
                fmt_risk = max(fmt_risk, 40)
        expiry = _parse_date(fields.get("expiry_date", ""))
        if expiry:
            expired = expiry < date.today()
            evidence.append(EvidenceItem(signal="expiry", kind="rule", risk=45 if expired else 0,
                                         description=f"Document expired on {expiry.isoformat()}" if expired
                                         else f"Document valid until {expiry.isoformat()}"))
            if expired:
                fmt_risk = max(fmt_risk, 45)
        components["format"] = (fmt_risk, 0.6)
        if quality_issues:
            components["quality"] = (30.0, 0.5)

        # ---- combine: weighted noisy-OR of independent components
        p_clean = 1.0
        for name, (r, rel) in components.items():
            p_clean *= 1 - (r / 100.0) * rel
        risk = clamp((1 - p_clean) * 100)
        details["components"] = {k: round(v[0], 1) for k, v in components.items()}

        conf = 0.55
        if ocr.available and ocr.mean_confidence > 60:
            conf += 0.2
        if len(fields) >= 3:
            conf += 0.05
        conf -= 0.15 * len(quality_issues)
        conf = clamp(conf, 0.15, 0.85)

        # expose sanitised fields; keep raw number only in memory for the cross-check agent
        ctx.shared["doc_fields_raw"] = dict(fields)
        safe_fields = dict(fields)
        if number_raw:
            safe_fields["document_number"] = mask_document_number(doc_type, number_raw)
            details["document_number_normalised_length"] = len(normalise_document_number(doc_type, number_raw))
        details["extracted_fields"] = safe_fields
        details["field_boxes"] = boxes
        details["suspicious_fields"] = sorted(set(overlapped + font_flagged))

        if overlapped:
            reasons.append(f"Possible edit of the {', '.join(overlapped)} field (text error level inconsistent with other fields)")
        elif regions and ela_risk >= 40:
            reasons.append("Localised compression inconsistencies suggest image editing")
        if font_flagged:
            reasons.append(f"Text geometry anomaly in {', '.join(font_flagged)}")
        reasons += meta_findings
        if fmt_risk >= 40:
            reasons.append("Document field format/date validation failed")
        reasons += [f"Capture quality: {q}" for q in quality_issues]
        if not reasons:
            reasons.append("No tampering indicators above threshold; format checks passed (not an authenticity guarantee)")

        return AgentResult(agent_name=self.name, risk_score=risk, confidence=conf,
                           status=status_from_risk(risk, conf), evidence=evidence, reasons=reasons,
                           model_version=self.model_version(), details=details)


def _redact(text: str) -> str:
    text = PAN_IN_TEXT.sub(lambda m: mask_document_number("pan", m.group(1)), text or "")
    return AADHAAR_IN_TEXT.sub(lambda m: mask_document_number("aadhaar", m.group(1)), text)

