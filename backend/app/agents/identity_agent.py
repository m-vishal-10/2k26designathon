"""Identity cross-check agent: applicant details vs document vs face."""
from __future__ import annotations

import re
from datetime import date

import cv2
from rapidfuzz import fuzz

from app.agents.base import AgentContext, AgentInputError, BaseAgent, clamp, ramp
from app.agents.document_agent import _parse_date
from app.schemas.agent import AgentResult, EvidenceItem, status_from_risk
from app.services.face_service import SFACE_COSINE_THRESHOLD, crop_face, get_face_service
from app.utils.images import laplacian_sharpness
from app.utils.identifiers import hash_identifier, ocr_candidates


def _norm_name(s: str) -> str:
    s = re.sub(r"[^A-Za-z ]", " ", s or "").upper()
    return re.sub(r"\s+", " ", s).strip()


class IdentityAgent(BaseAgent):
    name = "identity_agent"
    version = "1.1.0"
    description = "Cross-checks applicant details, document fields and face similarity"

    def model_version(self) -> str:
        fs = get_face_service()
        return f"{self.name}@{self.version}|rapidfuzz|{fs.recognizer_version if fs.available else 'no-face-model'}"

    def analyse(self, ctx: AgentContext) -> AgentResult:
        doc_fields = ctx.shared.get("doc_fields_raw")
        if doc_fields is None and not ctx.selfie_path:
            raise AgentInputError("Neither document fields nor selfie available for cross-checking")
        app = ctx.applicant
        evidence: list[EvidenceItem] = []
        reasons: list[str] = []
        fields: dict[str, dict] = {}
        components: list[tuple[float, float]] = []
        checks_done = 0

        if doc_fields is None:
            evidence.append(EvidenceItem(signal="document_fields", kind="unavailable",
                                         description="Document fields unavailable (document missing or OCR failed)"))
        else:
            # ---- name
            doc_name = doc_fields.get("full_name")
            if doc_name:
                checks_done += 1
                sim = float(fuzz.token_sort_ratio(_norm_name(app.full_name), _norm_name(doc_name)))
                status = "match" if sim >= 93 else "partial" if sim >= 75 else "mismatch"
                r = 0.0 if status == "match" else 50.0 if status == "partial" else clamp(60 + (75 - sim) * 0.6, 60, 85)
                fields["full_name"] = {"submitted": app.full_name, "document": doc_name, "similarity": round(sim, 1),
                                       "status": status}
                components.append((r, 0.9))
                evidence.append(EvidenceItem(signal="name_match", kind="rule", risk=r, value=round(sim, 1),
                                             description=f"Name similarity {sim:.0f}% ({status})"))
                if status != "match":
                    reasons.append(f"Name on document '{doc_name}' differs from submitted name "
                                   f"'{app.full_name}' ({sim:.0f}% similar)")
            else:
                fields["full_name"] = {"submitted": app.full_name, "document": None, "status": "not_found"}
                evidence.append(EvidenceItem(signal="name_match", kind="unavailable",
                                             description="Name could not be read from document"))

            # ---- date of birth
            doc_dob = _parse_date(doc_fields.get("date_of_birth", ""))
            if doc_dob:
                checks_done += 1
                same = doc_dob.isoformat() == app.date_of_birth
                fields["date_of_birth"] = {"submitted": app.date_of_birth, "document": doc_dob.isoformat(),
                                           "status": "match" if same else "mismatch"}
                components.append((0.0 if same else 60.0, 0.9))
                evidence.append(EvidenceItem(signal="dob_match", kind="rule", risk=0 if same else 60, value=same,
                                             description="Date of birth matches" if same else "Date of birth mismatch"))
                if not same:
                    reasons.append("Date of birth on document does not match submitted date of birth")
            else:
                fields["date_of_birth"] = {"submitted": app.date_of_birth, "document": None, "status": "not_found"}
                evidence.append(EvidenceItem(signal="dob_match", kind="unavailable",
                                             description="Date of birth could not be read from document"))

            # ---- document number (compared via salted hash; never stored in clear)
            doc_num = doc_fields.get("document_number")
            if doc_num:
                checks_done += 1
                candidates = ocr_candidates(app.document_type, doc_num)
                hit = next((i for i, c in enumerate(candidates)
                            if hash_identifier("document", c) == app.document_number_hash), None)
                same = hit is not None
                corrected = bool(hit)
                fields["document_number"] = {"submitted": app.document_number_masked,
                                             "status": "match" if same else "mismatch", "ocr_corrected": corrected}
                components.append((0.0 if same else 65.0, 0.85))
                evidence.append(EvidenceItem(
                    signal="document_number_match", kind="rule", risk=0 if same else 65, value=same,
                    description=("Document number matches submitted number"
                                 + (" after correcting a likely OCR character confusion" if corrected else ""))
                    if same else "Document number differs from submitted number (salted-hash comparison, "
                                 "OCR confusions tolerated)"))
                if not same:
                    reasons.append("Document number on the card does not match the number entered")
            else:
                fields["document_number"] = {"submitted": app.document_number_masked, "status": "not_found"}

            # ---- expiry (reported; no applicant-entered counterpart)
            exp = _parse_date(doc_fields.get("expiry_date", ""))
            if exp:
                expired = exp < date.today()
                fields["expiry_date"] = {"document": exp.isoformat(), "status": "expired" if expired else "valid"}
                if expired:
                    components.append((45.0, 0.7))
                    reasons.append(f"Document expired on {exp.isoformat()}")
            else:
                fields["expiry_date"] = {"document": None, "status": "not_present"}

        # ---- face similarity
        fs = get_face_service()
        face_result: dict = {"status": "unavailable"}
        doc_face = ctx.shared.get("doc_face")
        if not fs.available:
            evidence.append(EvidenceItem(signal="face_match", kind="unavailable", description="Face model unavailable"))
        elif not ctx.selfie_path:
            evidence.append(EvidenceItem(signal="face_match", kind="unavailable", description="No selfie submitted"))
        elif doc_face is None:
            evidence.append(EvidenceItem(signal="face_match", kind="unavailable",
                                         description="No face photo found on the document"))
            face_result = {"status": "no_document_face"}
        else:
            selfie = cv2.imread(ctx.selfie_path)
            faces = fs.detect(selfie) if selfie is not None else []
            if not faces:
                evidence.append(EvidenceItem(signal="face_match", kind="unavailable",
                                             description="No face detected in selfie"))
                face_result = {"status": "no_selfie_face"}
            elif laplacian_sharpness(cv2.cvtColor(crop_face(selfie, faces[0]), cv2.COLOR_BGR2GRAY)) < 20:
                evidence.append(EvidenceItem(signal="face_match", kind="unavailable",
                                             description="Selfie face too blurry for a reliable comparison; recapture needed"))
                face_result = {"status": "low_quality"}
            else:
                checks_done += 1
                e1 = fs.embed(selfie, faces[0])
                e2 = fs.embed(doc_face[0], doc_face[1])
                sim = fs.cosine(e1, e2)
                r = ramp(SFACE_COSINE_THRESHOLD + 0.12 - sim, 0.0, 0.3)
                matched = sim >= SFACE_COSINE_THRESHOLD
                face_result = {"status": "match" if matched else "mismatch", "cosine_similarity": round(sim, 3),
                               "threshold": SFACE_COSINE_THRESHOLD,
                               "note": "Cosine similarity of SFace embeddings; not a calibrated identity probability"}
                components.append((r, 0.85))
                evidence.append(EvidenceItem(
                    signal="face_match", kind="model_prediction", risk=r, value=round(sim, 3),
                    description=f"Selfie vs document photo cosine similarity {sim:.2f} "
                                f"({'above' if matched else 'below'} the model's {SFACE_COSINE_THRESHOLD} reference threshold)"))
                if not matched:
                    reasons.append(f"Selfie does not resemble the document photo (similarity {sim:.2f})")

        if checks_done == 0:
            return self.unavailable("No cross-checks could be performed", {"fields": fields, "face": face_result})

        p_clean = 1.0
        for r, rel in components:
            p_clean *= 1 - (r / 100) * rel
        risk = clamp((1 - p_clean) * 100)
        mismatches = [k for k, v in fields.items() if v.get("status") in ("mismatch", "partial", "expired")]
        if face_result.get("status") == "mismatch":
            mismatches.append("face")
        conf = clamp(0.35 + 0.12 * checks_done, 0.2, 0.9)
        if not reasons:
            reasons.append("Submitted details are consistent with the document" +
                           (" and the selfie matches the document photo" if face_result.get("status") == "match" else ""))
        return AgentResult(
            agent_name=self.name, risk_score=risk, confidence=conf, status=status_from_risk(risk, conf),
            evidence=evidence, reasons=reasons, model_version=self.model_version(),
            details={"fields": fields, "face": face_result, "mismatches": mismatches,
                     "identity_consistency_score": round(100 - risk, 1), "checks_performed": checks_done},
        )
