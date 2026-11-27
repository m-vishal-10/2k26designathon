"""Generate the four mandatory, reproducible demonstration scenarios (A–D).

Writes evidence files + scenarios.json to backend/data/demo/. The frontend's
"Load demo scenario" button pre-fills the onboarding wizard from this manifest.

Usage: python scripts/generate_demo_cases.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import synthlib as sl  # noqa: E402
from generate_synthetic_data import RINGS  # noqa: E402

OUT = sl.ROOT / "backend" / "data" / "demo"

SCENARIOS = [
    {
        "id": "A", "title": "Genuine applicant", "expected": "approve", "expected_label": "APPROVE",
        "ground_truth": {"label": "genuine", "type": "genuine"},
        "description": "Authentic synthetic Aadhaar-style card, matching details, consistent selfie and live video, "
                       "fresh device with no relationships.",
        "applicant": {"full_name": "Priya Nair", "date_of_birth": "1993-08-21", "phone": "9845012876",
                      "email": "priya.nair@example.com", "document_type": "aadhaar", "document_number": None},
        "device": {"device_id": "AND-5G-DEMO0A01", "ip_address": "49.36.112.20", "user_agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8)"},
    },
    {
        "id": "B", "title": "Document tampering", "expected": "human_review", "expected_label": "HUMAN REVIEW",
        "ground_truth": {"label": "fraud", "type": "document_tampering"},
        "description": "PAN-style card whose name field was re-typed in an image editor; the edited name "
                       "('RAHUL MEHRA') does not match the name the applicant entered.",
        "applicant": {"full_name": "Rahul Mehta", "date_of_birth": "1989-02-11", "phone": "9876501234",
                      "email": "rahul.mehta@example.com", "document_type": "pan", "document_number": "BXQPM4821K"},
        "device": {"device_id": "IOS-17-DEMO0B02", "ip_address": "117.204.88.31", "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X)"},
    },
    {
        "id": "C", "title": "Replay attack", "expected": "live_verification", "expected_label": "RECAPTURE / LIVE VERIFICATION",
        "ground_truth": {"label": "fraud", "type": "replay_attack"},
        "description": "Selfie and video are re-captures of a screen (moiré, bezel, glare, frozen frames). "
                       "The orchestrator triggers a randomised live challenge.",
        "applicant": {"full_name": "Arjun Rao", "date_of_birth": "1996-11-04", "phone": "9900112233",
                      "email": "arjun.rao@example.com", "document_type": "generic", "document_number": "ID7K2M9Q4T"},
        "device": {"device_id": "AND-4G-DEMO0C03", "ip_address": "106.51.77.140", "user_agent": "Mozilla/5.0 (Linux; Android 13; SM-A546E)"},
    },
    {
        "id": "D", "title": "Synthetic identity fraud ring", "expected": "human_review", "expected_label": "HIGH RISK / REVIEW",
        "ground_truth": {"label": "fraud", "type": "fraud_ring"},
        "description": "Clean-looking synthetic identity submitted from a device and IP shared by a ring of other "
                       "applicants, reusing a ring phone number.",
        "applicant": {"full_name": "Kavya Iyer", "date_of_birth": "1998-05-17", "phone": RINGS[0]["phones"][0],
                      "email": "kavya.iyer.kyc@example.com", "document_type": "pan", "document_number": "KLMPI7364R"},
        "device": {"device_id": RINGS[0]["devices"][0], "ip_address": RINGS[0]["ip"], "user_agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8)"},
    },
]


def main() -> int:
    import logging
    logging.disable(logging.WARNING)
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    faces = sl.base_faces()
    from app.utils.identifiers import verhoeff_check_digit
    body = "52819047361"
    SCENARIOS[0]["applicant"]["document_number"] = body + verhoeff_check_digit(body)

    def person(sc, **over):
        a = dict(sc["applicant"])
        from datetime import date
        a["dob_display"] = date.fromisoformat(a["date_of_birth"]).strftime("%d/%m/%Y")
        a["father_name"] = "Suresh " + a["full_name"].split()[-1]
        a["gender"] = "F" if a["full_name"].split()[0] in ("Priya", "Kavya") else "M"
        a.update(over)
        return a

    def save_img(name, img):
        cv2.imwrite(str(OUT / name), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        return name

    # A — genuine
    a = SCENARIOS[0]
    img, _ = sl.render_document("aadhaar", person(a), sl.jitter_portrait(faces["astronaut"], rng, (250, 312)), rng)
    (OUT / "A_document.jpg").write_bytes(sl.capture_document(img, rng))
    a["files"] = {"document": "A_document.jpg", "selfie": save_img("A_selfie.jpg", sl.make_selfie(faces["astronaut"], rng))}
    sl.write_video(OUT / "A_video.mp4", sl.genuine_video(faces["astronaut"], rng))
    a["files"]["video"] = "A_video.mp4"

    # B — tampered: card originally issued to "Rohan Mehta" (other DOB); name edited, DOB left
    b = SCENARIOS[1]
    orig = person(b, full_name="Rohan Malhotra")
    img, layout = sl.render_document("pan", orig, sl.jitter_portrait(faces["grace_hopper"], rng, (250, 312)), rng)
    scanned = sl.capture_document(img, rng)
    (OUT / "B_document.jpg").write_bytes(sl.tamper_document(scanned, layout, "Name", "RAHUL MEHRA", rng))
    b["files"] = {"document": "B_document.jpg", "selfie": save_img("B_selfie.jpg", sl.make_selfie(faces["grace_hopper"], rng))}

    # C — replay
    c = SCENARIOS[2]
    img, _ = sl.render_document("generic", person(c), sl.jitter_portrait(faces["astronaut"], rng, (250, 312)), rng)
    (OUT / "C_document.jpg").write_bytes(sl.capture_document(img, rng))
    c["files"] = {"document": "C_document.jpg",
                  "selfie": save_img("C_selfie.jpg", sl.screen_replay(sl.make_selfie(faces["astronaut"], rng), rng))}
    sl.write_video(OUT / "C_video.mp4", sl.replay_video(faces["astronaut"], rng))
    c["files"]["video"] = "C_video.mp4"

    # D — ring member with clean documents
    d = SCENARIOS[3]
    img, _ = sl.render_document("pan", person(d), sl.jitter_portrait(faces["grace_hopper"], rng, (250, 312)), rng)
    (OUT / "D_document.jpg").write_bytes(sl.capture_document(img, rng))
    d["files"] = {"document": "D_document.jpg", "selfie": save_img("D_selfie.jpg", sl.make_selfie(faces["grace_hopper"], rng))}

    (OUT / "scenarios.json").write_text(json.dumps({
        "note": "Reproducible demonstration scenarios generated by scripts/generate_demo_cases.py (seed 42). "
                "Scenario D relies on the fraud-ring records created by generate_synthetic_data.py + seed_database.py.",
        "scenarios": SCENARIOS}, indent=2))
    print(f"Wrote {len(SCENARIOS)} demo scenarios to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
