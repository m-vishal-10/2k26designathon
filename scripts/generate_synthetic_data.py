"""Generate ~200 synthetic onboarding applications with ground-truth labels.

Writes images/videos and a manifest to backend/data/synthetic/. Deterministic
for a given --seed. Every identity, document and device record is fictional.

Usage: python scripts/generate_synthetic_data.py [--seed 2026] [--count 200]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import synthlib as sl  # noqa: E402

OUT = sl.ROOT / "backend" / "data" / "synthetic"

FIRST = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Krishna", "Ishaan", "Rohan", "Kabir",
         "Ananya", "Diya", "Saanvi", "Aadhya", "Myra", "Ira", "Meera", "Kavya", "Riya", "Neha", "Pooja", "Sneha",
         "Tara", "Nikhil", "Rahul", "Siddharth", "Varun", "Karan", "Imran", "Farah", "Zoya", "Joseph", "Maria",
         "Harpreet", "Gurpreet", "Lakshmi", "Deepa", "Suresh", "Manoj", "Asha", "Lata", "Vikram", "Priya", "Anil"]
LAST = ["Sharma", "Verma", "Iyer", "Nair", "Reddy", "Patel", "Shah", "Mehta", "Gupta", "Rao", "Das", "Bose", "Khan",
        "Singh", "Kaur", "Menon", "Pillai", "Joshi", "Kulkarni", "Desai", "Chopra", "Malhotra", "Banerjee", "Fernandes",
        "D'Souza", "Mishra", "Pandey", "Chatterjee", "Naidu", "Gill"]
UA = ["Mozilla/5.0 (Linux; Android 14; Pixel 8)", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X)",
      "Mozilla/5.0 (Linux; Android 13; SM-A546E)", "Mozilla/5.0 (Linux; Android 12; Redmi Note 11)"]

# Fixed fraud-ring infrastructure (also used by demo scenario D).
RINGS = [
    {"devices": ["AND-5G-7F3A91C2", "AND-5G-7F3A91C3"], "ip": "103.88.45.17", "phones": ["9800012345"]},
    {"devices": ["IOS-17-B2C4D6E8"], "ip": "45.115.89.201", "phones": ["9811122233", "9811122234"]},
    {"devices": ["AND-4G-11AA22BB", "EMU-X86-0000FFFF"], "ip": "182.73.9.88", "phones": ["9822233344"]},
]


def pan_number(rng: random.Random, last: str) -> str:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return "".join(rng.choice(letters) for _ in range(3)) + "P" + last[0].upper() + \
        "".join(str(rng.randrange(10)) for _ in range(4)) + rng.choice(letters)


def aadhaar_number(rng: random.Random) -> str:
    from app.utils.identifiers import verhoeff_check_digit
    body = str(rng.randrange(2, 10)) + "".join(str(rng.randrange(10)) for _ in range(10))
    return body + verhoeff_check_digit(body)


def generic_number(rng: random.Random) -> str:
    return "ID" + "".join(rng.choice("0123456789ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(8))


def make_person(rng: random.Random, doc_type: str | None = None, name: str | None = None) -> dict:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    full = name or f"{first} {last}"
    dob = date(1960, 1, 1) + timedelta(days=rng.randrange(0, 365 * 44))
    doc_type = doc_type or rng.choice(["pan", "aadhaar", "generic"])
    number = {"pan": lambda: pan_number(rng, full.split()[-1]), "aadhaar": lambda: aadhaar_number(rng),
              "generic": lambda: generic_number(rng)}[doc_type]()
    handle = full.lower().replace(" ", ".").replace("'", "") + str(rng.randrange(10, 999))
    return {"full_name": full, "date_of_birth": dob.isoformat(), "dob_display": dob.strftime("%d/%m/%Y"),
            "phone": "9" + "".join(str(rng.randrange(10)) for _ in range(9)),
            "email": f"{handle}@{rng.choice(['example.com', 'mail.example', 'demo.example.org'])}",
            "document_type": doc_type, "document_number": number,
            "father_name": f"{rng.choice(FIRST)} {full.split()[-1]}", "gender": rng.choice(["F", "M"])}


def fresh_device(rng: random.Random) -> dict:
    return {"device_id": f"{rng.choice(['AND', 'IOS'])}-{rng.choice(['5G', '4G', '17'])}-{rng.randrange(16**8):08X}",
            "ip_address": f"{rng.choice([49, 106, 117, 122, 157, 223])}.{rng.randrange(256)}.{rng.randrange(256)}.{rng.randrange(1, 255)}",
            "user_agent": rng.choice(UA)}


class Builder:
    def __init__(self, seed: int, out: Path):
        self.rng = random.Random(seed)
        self.out = out
        self.faces = sl.base_faces()
        from app.services.face_service import get_face_service
        self.fs = get_face_service()
        out.mkdir(parents=True, exist_ok=True)

    def face_name(self) -> tuple[str, str]:
        a = self.rng.choice(list(self.faces))
        b = [k for k in self.faces if k != a][0]
        return a, b

    def write_doc(self, app_id: str, person: dict, doc_face, tamper: tuple[str, str] | None = None,
                  software: str | None = "Adobe Photoshop 25.0", expiry: str | None = None) -> str:
        img, layout = sl.render_document(person["document_type"], person, doc_face, self.rng, expiry=expiry)
        data = sl.capture_document(img, self.rng)
        if tamper:
            data = sl.tamper_document(data, layout, tamper[0], tamper[1], self.rng, software=software)
        name = f"{app_id}_document.jpg"
        (self.out / name).write_bytes(data)
        return name

    def write_img(self, app_id: str, kind: str, img) -> str:
        name = f"{app_id}_{kind}.jpg"
        cv2.imwrite(str(self.out / name), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        return name

    def write_vid(self, app_id: str, frames) -> str:
        name = f"{app_id}_video.mp4"
        sl.write_video(self.out / name, frames)
        return name

    def genuine_media(self, app_id: str, person: dict, face_key: str, video: bool) -> dict:
        face = self.faces[face_key]
        files = {"selfie": self.write_img(app_id, "selfie", sl.make_selfie(face, self.rng)),
                 "document": self.write_doc(app_id, person, sl.jitter_portrait(face, self.rng, (250, 312)))}
        if video:
            files["video"] = self.write_vid(app_id, sl.genuine_video(face, self.rng))
        return files


def build(seed: int, count: int) -> list[dict]:
    b = Builder(seed, OUT)
    rng = b.rng
    now = datetime.now(timezone.utc).replace(tzinfo=None).replace(microsecond=0)
    apps: list[dict] = []
    plan = (["genuine"] * 110 + ["genuine_low_quality"] * 8 + ["genuine_household"] * 6 + ["document_tampering"] * 18
            + ["replay_attack"] * 14 + ["face_swap"] * 8 + ["face_mismatch"] * 10 + ["document_reuse"] * 5)
    plan = plan[: max(0, count - 21)]
    rng.shuffle(plan)
    household_ip = None
    genuine_people: list[dict] = []

    def stamp() -> str:
        return (now - timedelta(days=rng.uniform(0.5, 29), minutes=rng.randrange(1440))).isoformat()

    reuse_of = None
    for i, kind in enumerate(plan):
        app_id = f"SYN{i + 1:03d}"
        face_key, other_key = b.face_name()
        person = make_person(rng)
        device = fresh_device(rng)
        label, ftype = "fraud", kind
        files: dict
        if kind in ("genuine", "genuine_low_quality", "genuine_household"):
            label, ftype = "genuine", kind
            files = b.genuine_media(app_id, person, face_key, video=rng.random() < 0.25)
            if kind == "genuine_low_quality":
                files["selfie"] = b.write_img(app_id, "selfie", sl.make_blurry(sl.make_selfie(b.faces[face_key], rng)))
            if kind == "genuine_household":
                if household_ip is None:
                    household_ip = device["ip_address"]
                else:
                    device["ip_address"], household_ip = household_ip, None
            person["_app_id"] = app_id
            genuine_people.append(person)
        elif kind == "document_tampering":
            face = b.faces[face_key]
            files = {"selfie": b.write_img(app_id, "selfie", sl.make_selfie(face, rng))}
            mode = rng.choice(["name_to_self", "name_mismatch", "dob"])
            software = rng.choice(["Adobe Photoshop 25.0", "GIMP 2.10", None])
            doc_person = dict(person)
            if mode == "name_to_self":  # real card of someone else, name edited to the applicant's name
                doc_person["full_name"] = make_person(rng)["full_name"]
                tamper = ("Name", person["full_name"].upper())
            elif mode == "name_mismatch":
                tamper = ("Name", make_person(rng)["full_name"].upper())
            else:
                tamper = ("Date of Birth", (date.fromisoformat(person["date_of_birth"]) - timedelta(days=365 * 3)).strftime("%d/%m/%Y"))
            files["document"] = b.write_doc(app_id, doc_person, sl.jitter_portrait(face, rng, (250, 312)),
                                            tamper=tamper, software=software)
            ftype = "document_tampering"
        elif kind == "replay_attack":
            face = b.faces[face_key]
            selfie = sl.make_selfie(face, rng)
            files = {"selfie": b.write_img(app_id, "selfie", sl.screen_replay(selfie, rng, bezel=rng.random() < 0.6)),
                     "document": b.write_doc(app_id, person, sl.jitter_portrait(face, rng, (250, 312)))}
            if rng.random() < 0.6:
                files["video"] = b.write_vid(app_id, sl.replay_video(face, rng))
        elif kind == "face_swap":
            face = b.faces[face_key]
            target = sl.make_selfie(face, rng)
            swapped = sl.face_swap(target, sl.make_selfie(b.faces[other_key], rng), b.fs, rng)
            files = {"selfie": b.write_img(app_id, "selfie", swapped),
                     "document": b.write_doc(app_id, person, sl.jitter_portrait(face, rng, (250, 312)))}
        elif kind == "face_mismatch":  # stolen genuine document, different person on camera
            files = {"selfie": b.write_img(app_id, "selfie", sl.make_selfie(b.faces[other_key], rng)),
                     "document": b.write_doc(app_id, person, sl.jitter_portrait(b.faces[face_key], rng, (250, 312)))}
        elif kind == "document_reuse":  # fabricated card carrying a real applicant's document number
            victim = rng.choice(genuine_people) if genuine_people else make_person(rng)
            reuse_of = victim.get("_app_id")
            person["document_type"] = victim["document_type"]
            person["document_number"] = victim["document_number"]
            files = b.genuine_media(app_id, person, face_key, video=False)
        entry_extra = {"reuse_of": reuse_of} if kind == "document_reuse" else {}
        reuse_of = None
        apps.append({"id": app_id, "created_at": stamp(), "label": label, "fraud_type": ftype, **entry_extra, "applicant": {
            k: person[k] for k in ("full_name", "date_of_birth", "phone", "email", "document_type", "document_number")},
            "device": device, "files": files})

    # Fraud rings: bursts of synthetic identities sharing infrastructure.
    idx = len(apps)
    remaining = max(0, count - len(apps))
    per_ring, extra = divmod(remaining, len(RINGS))
    for r_i, ring in enumerate(RINGS):
        start = now - timedelta(days=rng.uniform(2, 20))
        for j in range(per_ring + (1 if r_i < extra else 0)):
            idx += 1
            app_id = f"SYN{idx:03d}"
            face_key, _ = b.face_name()
            person = make_person(rng)
            if rng.random() < 0.5:
                person["phone"] = rng.choice(ring["phones"])
            if rng.random() < 0.3:
                person["email"] = f"kyc.batch{r_i}{rng.randrange(3)}@mail.example"
            files = b.genuine_media(app_id, person, face_key, video=False)
            device = {"device_id": rng.choice(ring["devices"]),
                      "ip_address": ring["ip"] if rng.random() < 0.8 else ring["ip"].rsplit(".", 1)[0] + f".{rng.randrange(2, 250)}",
                      "user_agent": UA[0]}
            created = start + timedelta(minutes=j * rng.uniform(2, 7))
            apps.append({"id": app_id, "created_at": created.isoformat(), "label": "fraud", "fraud_type": "fraud_ring",
                         "ring": r_i, "applicant": {k: person[k] for k in
                                                    ("full_name", "date_of_birth", "phone", "email", "document_type",
                                                     "document_number")},
                         "device": device, "files": files})
    # A stolen document number is used after its genuine owner applied.
    by_id = {a["id"]: a for a in apps}
    for a in apps:
        if a.get("reuse_of") in by_id:
            owner = datetime.fromisoformat(by_id[a["reuse_of"]]["created_at"])
            a["created_at"] = min(now - timedelta(hours=2), owner + timedelta(days=rng.uniform(0.5, 6))).isoformat()
    apps.sort(key=lambda a: a["created_at"])
    return apps


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--count", type=int, default=200)
    args = ap.parse_args()
    import logging
    logging.disable(logging.WARNING)
    apps = build(args.seed, args.count)
    manifest = {"generated_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z", "seed": args.seed, "count": len(apps),
                "note": "Synthetic applications with planted ground truth. All identities are fictional.",
                "rings": RINGS, "applications": apps}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    from collections import Counter
    print(f"Wrote {len(apps)} applications to {OUT}")
    for k, v in sorted(Counter(a["fraud_type"] for a in apps).items()):
        print(f"  {k:22s} {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
