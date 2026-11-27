# SENTINEL architecture

SENTINEL is an agentic decision system for digital onboarding. Six independent agents each produce a
standardised result. An orchestrator decides which agents to run, adapts the workflow when evidence is
suspicious or inconclusive, fuses the results into one identity-risk score, applies a decision policy and
records a complete, explainable trace.

```
            ┌──────────────── React dashboard (Vite · TS · Tailwind · shadcn-style UI) ─────────────────┐
            │ Overview · New verification wizard · Results · Reviewer queue · Investigation · Graph ·  │
            │ Model performance · Agents & capabilities                                                │
            └───────────────────────────────▲──────────────────────────────────────────────────────────┘
                                            │ REST (JSON, multipart uploads, bearer reviewer tokens)
┌───────────────────────────────────────────┴───────────────────────────────────────────────────────────┐
│ FastAPI                                                                                               │
│  /api/onboarding/*  /api/challenge/*  /api/review/*  /api/graph  /api/analytics  /api/reports/*       │
│                                                                                                       │
│  Orchestrator (app/orchestrator/engine.py)                                                            │
│   1 validate inputs → 2 plan → 3 run agents (persist each result + live progress)                     │
│   4 fuse (fusion.py) → 5 policy (policy.py) → 6 adaptive triggers → 7 reassess → 8 final + trace      │
│                                                                                                       │
│  Agents (app/agents)                         Services                                                 │
│   document_agent  ─ ELA, per-field error,    face_service  (YuNet detector + SFace embeddings, ONNX)   │
│                     OCR, metadata, rules     ocr_service   (Tesseract)                                 │
│   liveness_agent  ─ replay/moiré/bezel,      graph_service (NetworkX identity graph)                   │
│                     splice, video motion     storage, audit, analytics, retention, reports (ReportLab)│
│   identity_agent  ─ RapidFuzz fields,                                                                 │
│                     hashed doc no., SFace    SQLite + SQLAlchemy (10 tables, versioned migrations)     │
│   device_agent    ─ reuse + velocity                                                                  │
│   graph_agent     ─ clusters (adaptive)                                                               │
│   challenge_agent ─ randomised live challenge (adaptive)                                              │
└───────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Agent contract

Every agent subclasses `BaseAgent` and returns `AgentResult`:

```json
{ "agent_name": "document_agent", "risk_score": 96.4, "confidence": 0.8, "status": "high_risk",
  "evidence": [{ "signal": "edited_field_region", "kind": "heuristic", "risk": 100,
                 "description": "Error level of the full_name field is 1.65x the other text fields …" }],
  "reasons": ["Possible edit of the full_name field …"], "execution_time_ms": 1180.4,
  "model_version": "document_agent@1.2.0|ocr:tesseract-5.3.4|ela-q90|ai-doc-classifier:unavailable",
  "details": { "extracted_fields": { … masked … }, "ela": { … } } }
```

* `status`: `clear | suspicious | high_risk | inconclusive | unavailable | error | skipped`.
* Every evidence item carries a **kind**: `model_prediction`, `heuristic`, `rule`, `simulated` or
  `unavailable`. The UI and reports display this provenance next to each finding.
* `BaseAgent.run()` times the agent, logs it, and isolates exceptions. A crash becomes
  `status="error", risk=0, confidence=0`. Missing input becomes `unavailable`. Neither is treated as fraud.

## Agents

| Agent | What it does | Provenance |
|---|---|---|
| Liveness & deepfake | YuNet face detection + 5 landmarks. Replay indicators: FFT moiré (radial-residual peaks), device bezel, specular glare, display colour cast. Splice indicator: face smoother than its surroundings. Video: frame sampling, landmark motion, head yaw, frozen/looped frames, blink proxy, SFace identity drift across frames, timestamped suspicious frames. Optional ONNX deepfake classifier. | model + heuristic (classifier reported *unavailable* unless configured) |
| Document forensics | Quality check, EXIF/PNG metadata (editing/generator tools), luminance ELA heatmap with holder-photo exclusion, **per-field error ratio** (re-typed text recompresses differently from the rest of the printed text), font/alignment geometry, Tesseract OCR field extraction, PAN/Aadhaar(Verhoeff)/generic format checks, date/expiry rules, document photo extraction. | model + heuristic + rule |
| Identity cross-check | RapidFuzz name similarity, DOB equality, document number compared via **salted hash with OCR-confusion candidates** (the clear number is never stored), expiry status, SFace cosine similarity of selfie vs document photo (explicitly *not* a probability). | rule + model |
| Device & velocity | Device/IP/phone/email/document reuse across *different identities*, /24 bursts, 1 h / 24 h velocity. Re-applications by the same person are not counted. Synthetic metadata only. | rule |
| Identity graph | NetworkX graph of identity nodes and identifier nodes. Connected component of the applicant, cluster size, flagged neighbours, hub identifiers, identifier diversity → cluster risk. Repeat applications by one person collapse into one identity node. | rule |
| Adaptive challenge | Nonce-bound random sequence (look centre, turn left/right in random order, plus blink or read a 4-digit number) with an expiry. Live mode validates head turns server-side from landmark yaw, checks the performer against the selfie (SFace) and requires frame-to-frame motion. Simulated mode is recorded as `simulated` and can never clear risk. | model + heuristic / simulated |

## Orchestration

1. **Plan.** Document, liveness, identity and device agents run when their inputs exist; otherwise they
   are recorded as unavailable with the reason.
2. **Adaptive graph analysis.** The graph agent runs only if the device agent found shared identifiers, or
   document/identity risk is ≥ 50. Otherwise it is *skipped* with a reason; for scoring, a skip counts as
   "no linkage" rather than as missing evidence.
3. **Retroactive escalation.** When the graph agent finds a suspicious cluster (risk ≥ 60), earlier
   members that were auto-approved, with no human decision yet, are sent back to `pending_review`. This
   is recorded in their trace and audit log. Ring members who applied before the ring was visible get
   caught this way.
4. **Initial assessment.** Fusion and policy run, producing intermediate scores in the trace.
5. **Adaptive challenge.** Issued when liveness risk ≥ 40, liveness is inconclusive (without a capture
   quality problem), the score lands in the live-verification band, or document and identity concerns
   coincide with non-clear liveness. Rejection candidates skip the challenge and go straight to a reviewer.
   The session waits in `awaiting_challenge`.
6. **Reassessment.** The challenge result adjusts the liveness contribution: a live pass multiplies it by
   0.3, a live fail raises it to at least 80. Policy then runs again and the decision is final.

The trace stores the plan, executed and skipped agents with reasons, adaptive triggers, intermediate
scores and the final decision. The frontend renders it as a timeline.

## Fusion (`fusion.py`)

`effective_weight = weight × (0.5 + 0.5 × confidence)` for every available agent.
`base = Σ effective_weight × risk / Σ effective_weight`, so missing or failed agents' weights are
redistributed. Each agent's contribution in points is shown as a **weighted risk contribution chart**,
labelled as *not SHAP*. `evidence_quality = Σ weight × confidence` (missing agents count as 0).
Weights default to 25/25/20/15/15 and are configurable via `SENTINEL_RISK_WEIGHTS`.

## Policy (`policy.py`)

Bands: 0–24 approve · 25–44 recapture · 45–64 live verification · 65–79 human review · 80–100
high-risk rejection candidate (still confirmed by a reviewer).

Hard rules, each recorded with its effect:

| Rule | Effect |
|---|---|
| MULTIPLE_INDEPENDENT_INDICATORS | ≥2 independent families (biometric, document, identity, network) with risk ≥ 70 and confidence ≥ 0.5 → ≥ 80 |
| DOCUMENT_TAMPER_WITH_MISMATCH / DOCUMENT_TAMPERING | ≥ 65 |
| IDENTITY_MISMATCH | ≥ 65 |
| LINKED_FRAUD_NETWORK / SHARED_INFRASTRUCTURE | ≥ 65 / ≥ 45 |
| BIOMETRIC_INDICATORS_UNCONFIRMED | heuristic replay/deepfake indicators → ≥ 45 (live verification) |
| LIVE_CHALLENGE_FAILED / SIMULATED_CHALLENGE | ≥ 65 |
| SINGLE_SIGNAL_CAP | one family alone can never exceed 79 (no rejection from a single signal) |
| LOW_EVIDENCE_QUALITY / CRITICAL_EVIDENCE_MISSING / LOW_CONFIDENCE | recapture instead of approve or reject |

## Data model (SQLite + SQLAlchemy)

`applicants`, `onboarding_sessions`, `documents`, `agent_results`, `risk_assessments`, `device_records`,
`identity_relationships`, `reviewer_actions`, `audit_logs`, `verification_challenges`. All tables have
UUID-style IDs, created/updated timestamps and foreign keys with cascade. Migrations are ordered and
idempotent in `app/database/session.py` and tracked in `schema_version`. They run automatically on
startup or via `scripts/seed_database.py`.

## Security & privacy

* Configuration comes from the environment (`backend/.env`). Nothing secret is hardcoded.
* Reviewer bearer tokens carry roles: `analyst` (read), `reviewer` (decide), `senior_reviewer` (may
  approve rejection candidates). Overrides require a written reason.
* Document numbers, phones and emails are stored as salted SHA-256 hashes. Document numbers are only
  stored or displayed masked. OCR text excerpts are redacted.
* Uploads are validated by content signature, decodability, dimensions and size. They are stored under
  random names with `0600` permissions, and served only to authenticated reviewers through
  `/api/files/{id}` with path-traversal checks.
* Logs contain IDs, scores and statuses only, never images or identifiers.
* Live sessions older than `SENTINEL_RETENTION_DAYS` are purged on startup.
* Errors are returned as structured JSON without stack traces.
