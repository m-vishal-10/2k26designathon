# SENTINEL — Agentic Deepfake & Synthetic Identity Defense

SENTINEL screens digital onboarding sessions (video KYC, selfie verification, remote account opening) with
**six independent AI agents**. An **orchestrator** adapts the workflow (it skips unnecessary agents,
triggers link analysis and issues randomised live challenges), fuses the evidence into one
**explainable identity-risk score**, and routes each case to **approve, recapture, live verification,
human review or rejection**. Every decision is traceable to the evidence behind it, and reviewers get
side-by-side evidence plus PDF/JSON audit reports.

> Hackathon prototype. All identities, documents and device data are **synthetic**. SENTINEL does not
> contact any government system and makes no compliance or real-world accuracy claims. See
> [docs/limitations.md](docs/limitations.md).

## What's inside

| Requirement | Where |
|---|---|
| Liveness, deepfake & replay detection with scores | `backend/app/agents/liveness_agent.py` (YuNet/SFace + FFT moiré, bezel, glare, splice, video motion, frozen frames, identity drift, timestamped frames) |
| Document forensics & cross-check | `document_agent.py` (ELA heatmap, per-field error ratio, metadata, font geometry, OCR, PAN/Verhoeff/expiry rules), `identity_agent.py` (RapidFuzz, hashed doc numbers, face similarity) |
| Device, network, velocity | `device_agent.py` |
| Synthetic-identity graph | `graph_agent.py` + `services/graph_service.py` (NetworkX), interactive graph page |
| Adaptive challenge (bonus) | `challenge_agent.py` + in-browser webcam flow with server-side head-turn validation |
| Orchestration, fusion, policy | `backend/app/orchestrator/{engine,fusion,policy}.py` |
| Explainability | weighted contribution chart (labelled *not SHAP*), policy rules, findings, missing evidence, execution timeline |
| Reviewer queue & investigation | sortable/filterable queue, side-by-side selfie/doc photo and doc/ELA, overrides with mandatory reasons, roles, audit log |
| Reports | `/api/reports/{id}/pdf` (ReportLab) and `/json` |
| Analytics | confusion matrix, accuracy, precision, recall, F1, FPR, FNR, false rejection rate, agent-level AUC |
| Data | 200 synthetic applications with ground truth + 4 reproducible demo scenarios |

Architecture: [docs/architecture.md](docs/architecture.md) · Demo walkthrough: [docs/demo_script.md](docs/demo_script.md)

## Quick start

Requirements: Python 3.11+, Node 20+, and the **Tesseract OCR** binary
(`sudo apt-get install tesseract-ocr` or `brew install tesseract`).

```bash
# 1. Backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # then edit the tokens and the salt
cd ..

# 2. Pretrained face models (OpenCV zoo YuNet + SFace) and public-domain sample faces
python scripts/download_models.py

# 3. Synthetic data → real pipeline (takes ~5 min; every application runs through all agents)
python scripts/generate_synthetic_data.py        # 200 applications with ground truth
python scripts/generate_demo_cases.py            # scenarios A–D
python scripts/seed_database.py --reset          # creates the DB and verifies everything
python scripts/evaluate_models.py                # writes docs/evaluation_report.{md,json}

# 4. Run the API (http://127.0.0.1:8000/docs for OpenAPI)
cd backend && uvicorn app.main:app --port 8000

# 5. Run the UI (new terminal) → http://localhost:5173
cd frontend && npm install && npm run dev
```

Sign in with a token from `SENTINEL_REVIEWERS` in `backend/.env`. Roles: `analyst` (read only),
`reviewer` (decide), `senior_reviewer` (may also approve rejection candidates).

### Tests

```bash
cd backend && python -m pytest -q     # unit, integration and end-to-end scenarios A–D (28 tests)
cd frontend && npm test               # form validation, components, navigation, reviewer queue
cd frontend && npm run build          # type-check + production build
```

## Demo scenarios

| | Scenario | What is planted | Result |
|---|---|---|---|
| A | Genuine applicant | authentic synthetic Aadhaar-style card, matching details, live video | **Approve** (graph agent skipped: nothing shared) |
| B | Document tampering | name re-typed in an image editor ("RAHUL MEHRA" vs entered "Rahul Mehta") | **Human review** (`DOCUMENT_TAMPER_WITH_MISMATCH`) |
| C | Replay attack | selfie and video re-captured from a screen | **Live verification** + randomised challenge |
| D | Fraud ring | clean documents, but a device, IP and phone shared with a ring | **Human review / high risk** (graph agent triggered, cluster risk ~99) |

Load any of them from **New verification → Load demo scenario**. The form, evidence files and device
fields are prefilled, so you only click through and run.

## Synthetic evaluation (seed 2026)

`python scripts/evaluate_models.py` regenerates the full table. On the bundled synthetic set:
accuracy ≈ 98%, recall ≈ 97.5%, false positive rate ≈ 1.6%, **false rejection rate 0%**, and 92% of
genuine applicants are auto-approved (the rest are mostly asked to recapture blurry selfies). These
numbers come from synthetic data produced by the same team that tuned the heuristics. **They are not
real-world performance.**

## API

| Method | Path | Auth |
|---|---|---|
| POST | `/api/onboarding/create` | applicant channel |
| POST | `/api/onboarding/{id}/documents` · `/selfie` · `/video` | applicant channel |
| POST | `/api/onboarding/{id}/verify` (async) · GET `/status` | applicant channel |
| GET | `/api/onboarding/{id}/results` | analyst+ |
| GET | `/api/review/queue` · `/api/review/{id}` | analyst+ |
| POST | `/api/review/{id}/decision` | reviewer+ (senior to approve a rejection candidate) |
| GET | `/api/graph` · `/api/analytics` · `/api/reports/{id}/pdf` · `/json` · `/api/files/{doc_id}` | analyst+ |
| POST | `/api/challenge/generate` · `/api/challenge/{id}/submit` | applicant channel |
| GET | `/api/system/status` · `/api/demo/scenarios` · `/api/health` | public |

Interactive docs: `http://127.0.0.1:8000/docs`.

## Configuration

All settings live in `backend/.env` (see `.env.example`): reviewer tokens and roles, hash salt, upload
limits, CORS origins, retention days, challenge TTL, **risk weights**
(`SENTINEL_RISK_WEIGHTS`) and an optional ONNX deepfake classifier (`SENTINEL_DEEPFAKE_MODEL`).

## Project layout

```
backend/app/{agents,orchestrator,api,services,models,schemas,database,reports,utils}
backend/tests            pytest: units, API integration, end-to-end scenarios
frontend/src/{pages,components,charts,layouts,hooks,services,types}
scripts/                 download_models, generate_synthetic_data, generate_demo_cases, seed_database, evaluate_models
docs/                    architecture, demo_script, limitations, evaluation_report
```

## Credits

Face models: [OpenCV Zoo](https://github.com/opencv/opencv_zoo) YuNet (face detection) and SFace (face
recognition). Sample portraits: public-domain NASA astronaut image (scikit-image) and US Navy portrait of
Grace Hopper (OpenCV test data). They are used only as faces for fictional synthetic applicants.
