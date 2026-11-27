"""Identifier normalisation, hashing, masking and format validation."""
from __future__ import annotations

import hashlib
import re

from app.config import get_settings

# Verhoeff checksum tables (used by Aadhaar-style 12 digit numbers).
_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_valid(number: str) -> bool:
    if not number.isdigit():
        return False
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(number: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
GENERIC_RE = re.compile(r"^[A-Z0-9]{6,16}$")


def normalise_document_number(doc_type: str, number: str) -> str:
    n = re.sub(r"[\s\-]", "", number or "").upper()
    return n


def validate_document_number(doc_type: str, number: str) -> tuple[bool, str]:
    """Format/checksum validation only. This is NOT proof that a document is genuine."""
    n = normalise_document_number(doc_type, number)
    if doc_type == "pan":
        ok = bool(PAN_RE.match(n))
        return ok, "PAN-style format AAAAA9999A" + (" satisfied" if ok else " not satisfied")
    if doc_type == "aadhaar":
        if not (len(n) == 12 and n.isdigit()):
            return False, "Aadhaar-style number must be 12 digits"
        if n[0] in "01":
            return False, "Aadhaar-style number must not start with 0 or 1"
        ok = verhoeff_valid(n)
        return ok, "Verhoeff checksum " + ("valid" if ok else "invalid")
    ok = bool(GENERIC_RE.match(n))
    return ok, "Generic ID format (6-16 alphanumerics)" + (" satisfied" if ok else " not satisfied")


_TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7"}
_TO_LETTER = {v: k for k, v in {"O": "0", "I": "1", "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7"}.items()}
_CONFUSABLE: dict[str, list[str]] = {}
for _a, _b in list(_TO_DIGIT.items()) + list(_TO_LETTER.items()) + [
        ("X", "K"), ("K", "X"), ("M", "N"), ("N", "M"), ("H", "N"), ("U", "V"), ("V", "U"),
        ("E", "F"), ("F", "E"), ("C", "G"), ("W", "VV"), ("P", "R"), ("R", "P")]:
    _CONFUSABLE.setdefault(_a, [])
    if _b not in _CONFUSABLE[_a]:
        _CONFUSABLE[_a].append(_b)


def ocr_candidates(doc_type: str, raw: str, max_candidates: int = 400) -> list[str]:
    """Plausible corrections of an OCR-read document number.

    Used to compare against a *hashed* submitted number without storing it in
    clear text: PAN positions are coerced to letter/digit classes, and single
    confusable-character substitutions and single-character deletions are tried.
    """
    n = normalise_document_number(doc_type, raw)
    out: list[str] = []

    def add(c: str) -> None:
        if c and c not in out:
            out.append(c)

    add(n)
    if doc_type == "pan" and len(n) == 10:
        fixed = "".join((_TO_LETTER.get(ch, ch) if i in (0, 1, 2, 3, 4, 9) else _TO_DIGIT.get(ch, ch))
                        for i, ch in enumerate(n))
        add(fixed)
    if doc_type == "aadhaar":
        add("".join(_TO_DIGIT.get(ch, ch) for ch in n))
    base = list(out)
    for b in base:
        for i, ch in enumerate(b):
            for alt in _CONFUSABLE.get(ch, []):
                add(b[:i] + alt + b[i + 1:])
        for i in range(len(b)):
            add(b[:i] + b[i + 1:])
    return out[:max_candidates]


def mask_document_number(doc_type: str, number: str) -> str:
    n = normalise_document_number(doc_type, number)
    if not n:
        return ""
    if doc_type == "aadhaar":
        return "XXXX XXXX " + n[-4:]
    keep = 4 if len(n) > 6 else 2
    return "X" * (len(n) - keep) + n[-keep:]


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return ("•" * max(0, len(digits) - 4)) + digits[-4:]


def mask_email(email: str) -> str:
    if "@" not in (email or ""):
        return "•••"
    user, domain = email.split("@", 1)
    return (user[:2] + "•••") + "@" + domain


def normalise_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:]


def hash_identifier(kind: str, value: str) -> str:
    salt = get_settings().hash_salt
    return hashlib.sha256(f"{salt}|{kind}|{value}".encode()).hexdigest()
