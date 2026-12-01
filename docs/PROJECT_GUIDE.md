# SENTINEL — Complete Project Understanding & Presentation Guide

> **Purpose of this document:** to let you explain *what* we built, *why* we built it, *how* it works
> internally, and *what is real vs. simulated vs. only planned*, and to run the demo confidently.
>
> **Source of truth:** the actual repository (`backend/`, `frontend/`, `scripts/`, `docs/`), plus the build
> and deployment history of this project. Where earlier discussion (slides, pitch lines, the original
> requirements file) differs from the code, it is called out in **⚠️ Reality checks** boxes and in
> Section 6.3.

**Deployed (demo) URLs**
- Frontend (Vercel): <https://sentinel-identity-seven.vercel.app>
- Backend (Render, Docker, free plan): <https://sentinel-api-j4x8.onrender.com> (OpenAPI docs at `/docs`)
- Reviewer tokens live only in Render → `sentinel-api` → Environment → `SENTINEL_REVIEWERS` (format `id:role:token:Name`). Paste only the **token**.

---

## Table of contents
1. Project overview
2. Problem statement and proposed solution
3. Technology stack
4. Step-by-step implementation process
5. Complete system workflow
6. Additional and advanced features (with honest status)
7. Future enhancements
8. Complete demo presentation script
9. Technical architecture and system design
10. Testing and validation
11. Technical questions and viva preparation (30 Q&A)
12. Final project summary

---

# 1. Project Overview

## 1.1 What is the project about?
**SENTINEL** is an *agentic AI* platform that screens digital onboarding sessions (video KYC, selfie
verification, remote account opening) for **deepfakes, replayed recordings, tampered or AI-generated ID
documents, identity theft, synthetic identities and coordinated fraud rings**.

It is deliberately **not** a single "is this face fake?" model. It is a *decision system*:

- Six independent **agents** each analyse one kind of evidence and return a standard result
  (`risk_score 0–100`, `confidence 0–1`, `status`, `evidence[]`, `reasons[]`, `execution_time_ms`, `model_version`).
- An **orchestrator** decides which agents to run, skips unnecessary ones, adaptively triggers extra checks
  (identity-graph analysis, randomised live challenge), and re-scores.
- A **fusion + policy engine** turns everything into one explainable identity-risk score and one of five
  outcomes: **approve / recapture / live verification / human review / high-risk rejection candidate**.
- A **reviewer dashboard** gives humans side-by-side evidence, an interactive fraud-network graph, analytics,
  mandatory-reason overrides, and **audit-ready PDF/JSON reports**.

## 1.2 What is the actual problem statement?
The hackathon problem ("AI Deepfake & Synthetic Identity Defense for Digital Onboarding"):

> Video KYC, selfie verification and remote onboarding are standard for bank accounts, loans, SIM cards and
> wallets. Fraudsters use face-swap videos, replayed recordings, AI-generated documents and synthetic
> identities to open mule accounts at scale. Manual reviewers cannot reliably spot high-quality deepfakes,
> and rejecting too many genuine applicants hurts conversion and financial inclusion.
> Build an agentic AI system that screens every session in real time, combines liveness, document, device
> and behavioural signals into an identity-risk score, decides approve / re-verify / human review, explains
> the signals and confidence, and produces an audit-ready report.

**Minimum scope that "must work in the demo":** (1) deepfake/replay detection with a score; (2) document
tampering checks + cross-check against applicant-entered details; (3) combined risk score + decision +
driving signals; (4) reviewer queue with side-by-side evidence and approve/reject. **Bonus:** randomised
challenge agent; graph view of linked suspicious applications.

We also received a long, detailed internal requirements file (the "SENTINEL Project Requirements"); this
guide treats it as the detailed specification behind the problem statement.

## 1.3 Why is it important?
- **Fraud is industrial.** Mule accounts launder scam proceeds, take defaulting loans, and power SIM-swap/OTP fraud.
- **Generative AI lowers the cost of faking** a face, a video or an ID card.
- **Humans can't reliably spot good fakes**, and manual review doesn't scale.
- **False rejections are a hidden cost:** turning away honest first-time users (poor lighting, cheap phones)
  hurts revenue and financial inclusion.
- **Regulators and auditors** increasingly expect AI-assisted decisions to be **explainable and traceable**.

## 1.4 Intended users
| User | What they do in SENTINEL |
|---|---|
| **Applicant** | Submits details/evidence through a 4-step wizard; may be asked to recapture or complete a live challenge |
| **Fraud analyst (role `analyst`)** | Read-only: queue, investigations, graph, analytics, reports |
| **Reviewer (`reviewer`)** | Decides cases: approve / reject / request verification; overrides need a written reason |
| **Senior reviewer (`senior_reviewer`)** | As above, and the only role that can approve a "rejection candidate" |
| **Compliance / audit** | Downloads PDF/JSON audit reports; inspects the audit log |
| **Institution (bank, lender, wallet, telecom)** | Configures weights/policy via environment variables |

## 1.5 Challenges in the current approach (what SENTINEL responds to)
1. Single-signal detectors are brittle: a good deepfake fools one model.
2. Binary pass/fail logic either lets fraud in or rejects honest users.
3. Document checks that only validate formats miss edited fields.
4. Per-application checks miss **rings** (shared devices/phones across "different" people).
5. Black-box scores give reviewers and auditors nothing to act on.
6. Poor capture quality is confused with fraud.

---

# 2. Problem Statement and Proposed Solution

## 2.1 Problem → how SENTINEL addresses each part
| Problem | SENTINEL's answer | Where in code |
|---|---|---|
| Deepfake / replay selfies and videos | Liveness agent: face detection, replay indicators (screen moiré, bezel, glare, colour cast), splice indicator, video motion / frozen-frame / identity-drift analysis, timestamped suspicious frames | `backend/app/agents/liveness_agent.py` |
| Edited or fake ID documents | Document agent: ELA heatmap, per-field error ratio, metadata, font geometry, OCR, format/checksum/date rules | `document_agent.py` |
| Mismatch between what was typed and what the card says | Identity agent: RapidFuzz name match, DOB, document number (salted-hash comparison), face similarity selfie↔ID photo | `identity_agent.py` |
| Shared devices / IPs / phones | Device & velocity agent | `device_agent.py` |
| Synthetic-identity rings | Graph agent (NetworkX) + retroactive escalation | `graph_agent.py`, `services/graph_service.py`, `orchestrator/engine.py::_escalate_cluster` |
| Uncertain cases | Adaptive randomised live challenge | `challenge_agent.py`, `engine.py::submit_challenge` |
| One score + decision + drivers | Confidence-aware fusion + hard-rule policy | `orchestrator/fusion.py`, `policy.py` |
| Explain & audit | Explanation object, contribution chart, trace, audit log, PDF/JSON reports | `policy.py::build_explanation`, `reports/builder.py`, `services/audit.py` |
| Manual review | Reviewer queue + investigation view + role-based decisions | `api/review.py`, `frontend/src/pages/ReviewQueue.tsx`, `Investigation.tsx` |
| Don't hurt genuine users | Recapture (not reject) for poor quality/missing evidence; single-signal cap; rejection candidates still need a human | `policy.py` |

## 2.2 A real-world scenario (end to end)
*Priya applies for a wallet on her phone.* She enters details, uploads her card photo, a selfie and (optionally)
a short video. SENTINEL's document agent reads the card and finds it clean; the liveness agent sees natural
motion; the identity agent matches name, DOB and ID number and finds her face on the card matches the selfie;
the device agent sees a never-seen device. The graph agent is **skipped** (nothing shared). Score ≈ 3 →
**Approve** in about a second or two.

*Now a fraudster uses a screen replay of Priya's selfie.* The liveness agent sees screen-moiré, a device
bezel, frozen frames. Score is elevated, but heuristics are only *indicators*, so policy rule
`BIOMETRIC_INDICATORS_UNCONFIRMED` raises the score to the live-verification band and the orchestrator issues a
**randomised live challenge** (e.g. "turn left", "read 4172", "turn right"). A static replay cannot comply →
the challenge fails → case goes to a human with full evidence.

## 2.3 Problem vs. proposed vs. implemented (be precise)
| | Problem statement asks | Original requirements file proposed | **Actually implemented & deployed** |
|---|---|---|---|
| Deepfake classifier | "Detect deepfakes" | "Pretrained model where available", PyTorch + Hugging Face | **No trained deepfake classifier is bundled.** Heuristic indicators + pretrained face models (YuNet/SFace). An optional ONNX slot exists (`SENTINEL_DEEPFAKE_MODEL`) but is empty |
| OCR | Document checks | EasyOCR or Tesseract | **Tesseract** via `pytesseract` |
| Face similarity | Face match | DeepFace or suitable embedding model | **SFace** (OpenCV Zoo ONNX) |
| Device intelligence | Device/network/velocity | Synthetic metadata only | **Synthetic metadata only** (supplied in the form) |
| Graph | Link analysis | NetworkX | **NetworkX** + interactive D3-force graph |
| Challenge agent | Bonus | Randomised actions | **Implemented**, live-camera + clearly-labelled simulated mode |
| Explainability | Explain signals | "SHAP-style chart or label honestly" | **Weighted risk contributions, labelled "not SHAP values"** |
| Deployment | — | Local run | **Vercel (frontend) + Render (backend, Docker)** |

---

# 3. Technology Stack

> Format per item: **What it is → Why chosen → Where/how used → Interactions.**

## 3.1 Backend (Python)
- **Python 3.13** — *language.* Best ecosystem for CV/ML, fast to build. Hosts every agent and the API.
- **FastAPI** (0.165) — *async web framework with automatic OpenAPI docs.* Chosen for Pydantic validation,
  speed, and free API docs (`/docs`). Used in `app/main.py` and `app/api/*.py`. Exposes the REST endpoints;
  calls the orchestrator; serialises results.
- **Uvicorn** — *ASGI server.* Runs FastAPI (`uvicorn app.main:app`); in Docker bound to `$PORT`.
- **Pydantic v2** — *data validation.* Request models (`schemas/api.py`: `OnboardingCreate`, `ReviewDecision`,
  `ChallengeSubmit` …) and the **standard agent contract** (`schemas/agent.py`: `AgentResult`, `EvidenceItem`).
- **email-validator, python-multipart** — email validation and multipart file uploads for the API.
- **SQLAlchemy 2.x + SQLite** — *ORM + embedded DB.* Zero-setup, perfect for a demo, file-based. 10 tables
  in `models/entities.py`, session handling and migrations in `database/session.py`.
- **OpenCV (`opencv-python-headless`)** — *computer vision.* Used for image decode, FFT-based helpers,
  face **detection (YuNet)** and **recognition embeddings (SFace)** through `cv2.FaceDetectorYN` /
  `cv2.FaceRecognizerSF`, video frame extraction, ELA heatmap colouring. Wrapped in `services/face_service.py`.
- **YuNet (face detector) & SFace (face recogniser), ONNX, from OpenCV Zoo** — *pretrained models.* Chosen
  because they are small, CPU-only, license-friendly and download via a script. Output: face box + 5
  landmarks (YuNet), 128-D embedding (SFace). SFace cosine ≥ **0.363** is OpenCV's published same-identity
  threshold; we treat the number as a *similarity*, never a probability.
- **Tesseract OCR + `pytesseract`** — *open-source OCR.* Extracts text from the ID card
  (`services/ocr_service.py`), feeding field extraction in `document_agent.extract_fields`. Binary installed
  via `apt` in Docker.
- **Pillow** — image I/O, JPEG re-compression for ELA, EXIF/metadata reading, upload validation.
- **NumPy** — array math throughout every agent (FFT, statistics).
- **RapidFuzz** — fuzzy string matching (`token_sort_ratio`) for name comparison in `identity_agent.py`.
- **NetworkX** — graph library. Builds applicant↔identifier graphs and finds connected components
  (`services/graph_service.py`).
- **scikit-learn** — *only* for evaluation metrics (confusion matrix, ROC AUC) in `services/analytics.py`.
  It is **not** used to train a model.
- **scikit-image** — only used to export a public-domain sample portrait in `scripts/download_models.py`.
- **ReportLab** — PDF generation (`reports/builder.py`).
- **pytest + httpx (TestClient)** — backend tests.
- *Spec items **not** used:* PyTorch, Hugging Face, EasyOCR, DeepFace. `backend/requirements-ml.txt` only
  lists optional tooling (torch/transformers/onnx) for exporting a classifier; it is not installed in deployment.

## 3.2 Frontend
- **React 18 + TypeScript + Vite 6** — SPA with type safety and fast builds. Entry `src/main.tsx`, routes in `src/App.tsx` (lazy-loaded pages).
- **React Router v6** — client routing (`/`, `/verify`, `/sessions/:id`, `/review`, `/review/:id`, `/graph`, `/analytics`, `/system`, `/login`).
- **Tailwind CSS 4** (`@tailwindcss/vite`) — utility styling with a custom dark theme tokens in `src/index.css`.
- **shadcn-style UI primitives** — `src/components/ui/index.tsx` (Button, Card, Badge, Dialog, Tabs, Tooltip, Input…) built on **Radix UI** (`react-dialog`, `react-tooltip`, `react-slot`) + `class-variance-authority`, `clsx`, `tailwind-merge`. ⚠️ We did **not** run the shadcn CLI; these are hand-written in shadcn's style.
- **Lucide React** — icons.
- **Recharts** — dashboard charts (risk distribution, trend, donut, confusion matrix is custom).
- **D3-Force** (`d3-force`) — physics layout for the fraud-network graph; rendered as custom SVG in `FraudGraph.tsx`.
- **Framer Motion** — page transitions, animated gauge and bars.
- **Vitest + Testing Library + jsdom** — frontend tests. **Playwright** (not in `package.json`; used via a script) for the browser E2E smoke test `frontend/e2e/demo-flow.cjs`.

## 3.3 Tooling & deployment
- **Docker** (`backend/Dockerfile`) — reproducible backend image. Installs Tesseract + fonts, `pip install`, downloads models, **generates & seeds the demo database at build time**, runs uvicorn.
- **Render** (free web service, Docker runtime, Singapore) — hosts the API; auto-deploys from the GitHub branch.
- **Vercel** — hosts the Vite SPA (`frontend/vercel.json` = SPA rewrites + asset caching; env `VITE_API_BASE` points at Render).
- **Git/GitHub** — source and push-to-deploy. Branch used: `ccr-6a9e14fb-2yniif` (Render and Vercel both track it).
- **Railway** — attempted first, **not used** (trial expired); we switched to Render.

## 3.4 How they interact (one paragraph)
The browser (React/Vite, on Vercel) calls the FastAPI service on Render with `fetch` (`services/api.ts`, base URL
from `VITE_API_BASE`). FastAPI validates input with Pydantic, stores evidence on disk and rows in SQLite via
SQLAlchemy, then starts the orchestrator in a background thread. The orchestrator runs agents that use OpenCV
(YuNet/SFace/FFT), Tesseract, RapidFuzz and NetworkX, persists each agent result, fuses and applies policy, and
the frontend polls `/status` to show live progress. Results feed Recharts/D3 views and ReportLab reports.

---

# 4. Step-by-Step Implementation Process

## 4.1 Sequence overview
1. Environment check & model acquisition → 2. Backend foundation → 3. Services (face, OCR, storage) → 4. The
six agents → 5. **Calibration against synthetic assets** → 6. Orchestrator, fusion, policy → 7. REST API →
8. Synthetic data + seeding + evaluation → 9. Frontend → 10. Tests → 11. Documentation → 12. Deployment.

## 4.2 Initial setup and structure
- Verified toolchain (Python 3.13, Node 22). Network was restricted: Hugging Face was blocked, GitHub media
  was reachable → this decided the **model choice** (OpenCV Zoo ONNX instead of Hugging Face models).
- Installed Tesseract; downloaded YuNet + SFace; confirmed they work (two different people → cosine ≈ 0.12, below 0.363).
- Layout (matches the spec): `backend/app/{agents,orchestrator,api,services,models,schemas,database,reports,utils}`,
  `backend/tests`, `frontend/src/{pages,components,charts,layouts,hooks,services,types,lib}`, `scripts/`, `docs/`.

## 4.3 Backend foundation
- `config.py` — environment-driven `Settings` (reviewer accounts from `SENTINEL_REVIEWERS`, `SENTINEL_HASH_SALT`,
  upload limits 8 MB image / 40 MB video, `SENTINEL_RETENTION_DAYS=30`, `SENTINEL_CHALLENGE_TTL_SECONDS=180`,
  `SENTINEL_RISK_WEIGHTS`, CORS origins + regex). Tiny built-in `.env` loader. No secrets in code.
- `database/session.py` — engine, `SessionLocal`, SQLite pragmas (`foreign_keys=ON`, WAL), and an ordered
  **migration list** (v1 initial schema, v2 lookup indexes) tracked in `schema_version`.
- `models/entities.py` — **10 tables** (below).
- `schemas/` — Pydantic models (API + agent contract).
- `utils/identifiers.py` — Verhoeff checksum (Aadhaar-style), PAN regex, masking, salted SHA-256 hashing, **`ocr_candidates()`** (OCR-confusion-tolerant matching of hashed numbers).
- `utils/images.py` — sharpness, FFT peak detector, EXIF reader.

### Database design (10 tables)
| Table | Purpose |
|---|---|
| `applicants` | Identity as submitted; phone/email/doc number stored as **salted hashes**, doc number also **masked** |
| `onboarding_sessions` | One verification attempt: status, decision, risk score, review status, progress JSON, **trace JSON**, synthetic ground-truth label/type, scenario, timing |
| `documents` | Evidence files (id_document, selfie, video) and **generated artifacts** (ELA heatmap, annotated doc, face crops, evidence frames); SHA-256, size, mime |
| `agent_results` | Every agent output (phase: initial/adaptive), evidence + reasons as JSON, model version, timing |
| `risk_assessments` | Versioned assessments (initial → reassessment → final): base/final score, decision, contributions, policy overrides, explanation, weights |
| `device_records` | Device ID, IP, user agent, metadata (synthetic) |
| `identity_relationships` | Edges to other applicants (device/ip/phone/email/document) |
| `reviewer_actions` | Who did what, role, reason, previous automated decision, override flag |
| `audit_logs` | Event stream (session created, evidence uploaded, decision made, case viewed, report generated, retroactive escalation…) |
| `verification_challenges` | Nonce, random actions, spoken number, expiry, status, validation mode (`live_camera` / `simulated`), result |

## 4.4 Services
- `services/face_service.py` — loads YuNet/SFace once; `detect()` (returns box, 5 landmarks, `yaw_ratio()`), `embed()`, `cosine()`. Reports itself *unavailable* if model files are missing (agents degrade gracefully).
- `services/ocr_service.py` — Tesseract wrapper returning words with confidence/boxes; reports *unavailable* if Tesseract isn't installed.
- `services/storage.py` — validation (image: PIL decode, JPEG/PNG/WEBP only, 64–8000 px; video: container signature mp4/webm/mov/avi, decodable first frame), random file names, `0600` permissions, replaces older evidence of same kind.
- `services/audit.py`, `serializers.py`, `retention.py` (purges *live* sessions older than N days **at startup**), `analytics.py`, `graph_service.py`, `verification.py` (session creation + background thread runner).

## 4.5 The six agents (what each really does)
All subclass `agents/base.py::BaseAgent`. `run()` times the agent, logs it, and **isolates exceptions**:
missing input → `status="unavailable"`; crash → `status="error"`; both have `risk=0, confidence=0` and are
**never treated as fraud evidence**.

**① Liveness & deepfake (`liveness_agent.py`)** — *evidence kinds: model + heuristic*
- *Selfie:* YuNet face detection; **replay indicators** — (a) FFT moiré: native-resolution 256×256 centre crop,
  radial-median-subtracted spectrum, isolated peaks (risk ramp 2.0→2.6 residual); (b) device **bezel** (dark uniform border);
  (c) specular **glare** blobs; (d) display **colour cast**. **Splice indicator:** face noise vs surroundings (a face markedly
  *smoother* than its surroundings → blending/face-swap indicator). Quality guards: blur (Laplacian variance), exposure, no/multiple faces.
- *Video (≤40 sampled frames):* landmark micro-motion, head-yaw range, **duplicate/frozen-frame ratio**, low-reliability **blink proxy**
  (eye-region texture — *not* eye-aspect-ratio; YuNet has only 5 landmarks), temporal moiré, **SFace identity drift** between frames,
  and up to 3 **timestamped suspicious frames** saved as artifacts.
- Optional ONNX deepfake classifier — **absent**; evidence is explicitly emitted as `kind="unavailable"`.
- Confidence capped at **0.85** ("heuristic-led: never fully certain"). Poor capture quality → `status=inconclusive`, floor score 30 → leads to **recapture**.

**② Document forensics (`document_agent.py`)** — *model + heuristic + rule*
- Quality (sharpness, resolution); **metadata** (editing-software and generative-AI markers in EXIF/PNG text);
  **luminance ELA** (re-save at JPEG q90, error map; luminance only to avoid chroma false hot-spots on coloured print);
  holder-photo rectangle detected (`find_photo_box`) and **excluded** from ELA statistics.
- **Per-field error ratio** (the key tamper signal): for each OCR-located text field, mean of the top-20 % ELA pixels ÷ median across fields.
  Edited text was compressed fewer times → ratio ↑. In our synthetic calibration, untouched fields were ≤ 1.12× and edited fields ≥ 1.58×;
  risk ramps 1.25→1.6.
- Font/alignment geometry (height/offset deviation); Tesseract field extraction (name, DOB, document number, expiry …);
  format rules: PAN `AAAAA9999A`, Aadhaar 12 digits + **Verhoeff**, generic 6–16 alphanumerics, date validity, implied age, expiry — *format only, not authenticity*.
- Components combined with a **noisy-OR** weighted by reliability. Document numbers in output are **masked**; OCR text excerpts **redacted**.

**③ Identity cross-check (`identity_agent.py`)**
- Name: RapidFuzz `token_sort_ratio` → ≥93 *match*, ≥75 *partial*, else *mismatch*. DOB equality. Document number compared by
  **salted hash** over OCR-confusion candidates (X↔K, O↔0, …) so the clear number is never stored. Expiry status.
- Face: SFace cosine of selfie vs document photo (threshold 0.363, shown as "not a calibrated probability"); too-blurry selfie → *unavailable → recapture*, not mismatch.

**④ Device & velocity (`device_agent.py`)** — *rule; synthetic metadata*
- Counts *other identities* sharing device, IP (+ /24 subnet bursts), phone, email, document number; velocity in 1 h/24 h windows.
  **Same-person re-applications are excluded** (same document hash + name similarity ≥ 85) so honest retries aren't flagged.

**⑤ Identity graph (`graph_agent.py` + `graph_service.py`)** — *rule*
- Nodes: identity (key = document-hash prefix + name) and identifier nodes (device/ip/phone/email/document). Only identifiers shared by ≥2 identities are kept.
  Connected component of the applicant → size, flagged neighbours, hub degree, identifier diversity → **cluster risk**. Runs **adaptively**.

**⑥ Adaptive challenge (`challenge_agent.py`)**
- `generate_actions()` uses `secrets.SystemRandom`: `look_center` + `turn_left`/`turn_right` (random order) + one extra (`blink_twice` or `read_number` with a random 4-digit number) inserted at a random position → **4 steps**. Nonce-bound, 180 s expiry.
- *Live mode:* client sends 5 frames per step; server checks head-turn **direction from landmark yaw** (|Δyaw| > 0.14, opposite signs, handles mirrored cameras), same person as selfie (SFace), frame-to-frame motion, face presence ≥ 60 %. Blink is a logged heuristic (not pass/fail). Spoken number is a browser (Web Speech API) transcript — **not server-verified**.
- *Simulated mode:* operator clicks pass/fail → recorded as `kind="simulated"`, confidence 0.25, and policy forces human review.

## 4.6 Calibration against synthetic assets (important honest story)
Early runs produced **19 of 111 genuine applicants sent to human review**. Fixes, in order: (1) replaced a naive FFT moiré detector with a
radial-residual method (the first one never fired); (2) excluded the holder photo from ELA; (3) switched ELA to **luminance**;
(4) replaced region-overlap with the **per-field error ratio**; (5) added **OCR-confusion-tolerant** number matching; (6) treated
too-blurry faces as *unavailable* rather than *mismatch*; (7) required `token_sort_ratio ≥ 93` (a one-letter name edit scored 91 % and previously counted as a match).
Final: genuine → 110 approve / 1 live-verification, 0 rejection candidates. ⚠️ This tuning was done on the same synthetic generator we evaluate on (see §10.4).

## 4.7 Orchestrator, fusion, policy
(Details in §5.4–5.6.) Files: `orchestrator/engine.py` (plan, run, adaptive triggers, challenge reassessment, trace, retroactive escalation),
`fusion.py`, `policy.py`.

## 4.8 API (23 route handlers)
| Router | Endpoints |
|---|---|
| `/api/onboarding` | `POST /create`, `POST /{id}/documents`, `/selfie`, `/video`, `POST /{id}/verify` (202, async), `GET /{id}/status`, `GET /{id}/results` |
| `/api/review` | `GET /queue`, `GET /{id}`, `POST /{id}/decision` |
| `/api` | `POST /challenge/generate`, `POST /challenge/{id}/submit`, `GET /graph`, `GET /analytics`, `GET /reports/{id}/pdf`, `/json`, `GET /files/{doc_id}`, `GET /auth/me`, `GET /system/status`, `GET /demo/scenarios`, `GET /demo/files/{name}` |
| root | `GET /api/health` |

Structured JSON errors (`{error, detail}`), proper status codes (201/202/401/403/404/409/422), CORS allow-list + optional regex, OpenAPI at `/docs`.

## 4.9 Data scripts
- `scripts/download_models.py` — fetch YuNet/SFace + sample faces. `scripts/synthlib.py` — synthetic asset engine (ID cards with a "SYNTHETIC SPECIMEN" mark, selfies, screen-replay simulation, crude face swap, genuine/replay videos, tamper function).
- `generate_synthetic_data.py` — **200 labelled applications** (110 genuine, 6 household, 8 low-quality, 19 tampering, 15 replay, 8 face-swap, 10 face-mismatch, 5 document reuse, 22 ring members). `generate_demo_cases.py` — scenarios **A–D**.
- `seed_database.py` — pushes every application through the **real** agent pipeline (original timestamps) — results are *not* hard-coded. `evaluate_models.py` — metrics → `docs/evaluation_report.{md,json}`.

## 4.10 Frontend (9 pages)
`Login`, `Dashboard`, `NewVerification` (4-step wizard + demo-scenario loader + live agent progress + `ChallengePanel`), `Results`, `ReviewQueue`,
`Investigation`, `FraudGraph`, `Analytics`, `System`. Shared: `components/sentinel.tsx` (risk gauge, contribution chart, agent progress list, execution timeline,
evidence image, field comparison, explanation panel), `components/ReviewActions.tsx`, `charts/index.tsx`, `hooks/useApi.ts` (fetch/polling/authed images),
`hooks/useAuth.tsx`, `services/api.ts` (typed client, token in `localStorage`, `VITE_API_BASE`).

## 4.11 Testing, docs, deployment — see §10 and §9. Deployment steps: GitHub push → Render builds `backend/Dockerfile` (~7 min incl. seeding) → Vercel builds `frontend` (`npm ci && npm run build`).

---

# 5. Complete System Workflow

## 5.1 Request lifecycle at a glance
```
Browser ──(1) POST /api/onboarding/create ───────────────▶ creates Applicant + Session + DeviceRecord
        ──(2) POST /documents, /selfie, /video ──────────▶ validate → store file → Document rows
        ──(3) POST /verify ──────────────────────────────▶ 202; background thread starts orchestrator
        ◀─(4) GET /status every ~450 ms ─────────────────  progress JSON (per-agent state) + provisional score
                     … orchestrator runs agents, writes AgentResult / RiskAssessment rows …
        ◀─ status = awaiting_challenge ? ─────────────────  challenge payload → (5) POST /challenge/{id}/submit
        ◀─ status = completed ────────────────────────────  (6) GET /results (reviewer token) → Results page
```

## 5.2 Step 1 — user starts
Login with a reviewer token (`/login`; `GET /api/auth/me` validates it; token kept in `localStorage`). *New verification* wizard:
Step 1 applicant info (client-side validation: name, age 16–110, phone, email, document-type-specific number format), Step 2 evidence
(drag-and-drop, previews), Step 3 device (demo device ID / IP, **synthetic**), Step 4 run. "Load demo scenario A–D" downloads the scenario's
files from `/api/demo/files/*` and pre-fills everything.
> ℹ️ Today the applicant endpoints (`create`, uploads, `verify`, `status`, `challenge`) are **unauthenticated** (the session ID is the capability); only
> reviewer/analyst endpoints need a token. The wizard is shown to a logged-in operator in this prototype.

## 5.3 Step 2 — data enters the system
`POST /create` → `verification.create_session()`: normalises the document number, stores **salted hashes** of document number/phone/email and a **masked**
document number, creates `onboarding_sessions` and `device_records`, writes an audit event. Each upload → `storage.store_upload()` validation + secure
storage; a re-upload replaces the previous file of that kind. `POST /verify` checks that at least one evidence file exists, sets `status=running`, and
launches `run_verification()` in a **daemon thread** with its own DB session (so the HTTP request returns 202 immediately).

## 5.4 Step 3 — orchestrator run (`Orchestrator.run`)
1. **Plan:** document (if document), liveness (if selfie/video), identity (if document or selfie), device (if device info), graph (*adaptive*).
2. **Execute** in order *document → liveness → identity → device → graph*. Document runs first because it caches the extracted fields and the face crop for the identity agent (`ctx.shared`).
3. After each agent: persist `AgentResultRecord`, update `progress` JSON (state, status, risk, confidence, time), append to the trace.
4. **Adaptive graph trigger:** run only if the device agent found related identities **or** document/identity risk ≥ 50; otherwise record *skipped* with a reason.
   If the graph risk ≥ 60 → **retroactive escalation** (`_escalate_cluster`): earlier cluster members still `approved` with no human action are set to `pending_review`
   and the event is traced/audited.
5. **Initial assessment** (fusion + policy) → stored as `RiskAssessment` v1.
6. **Adaptive challenge trigger** (skipped if the decision is already *reject*): liveness risk ≥ 40, **or** liveness *inconclusive* (without a quality problem), **or**
   the score falls in the live-verification band, **or** document risk ≥ 55 + identity risk ≥ 45 with non-clear liveness. → `issue_challenge()`; session becomes
   `awaiting_challenge` with a *provisional* decision of live-verification.
7. Otherwise **finalise**: write decision, review status, explanation, timing, trace, audit event.

## 5.5 Fusion (`fusion.py`)
- `effective_weight = weight × (0.5 + 0.5 × confidence)`; `base = Σ(effective_weight × adjusted_risk) / Σ(effective_weight)`.
  Missing/failed agents are excluded → **weights redistribute**; *skipped-by-design* graph counts as "no linkage".
- Default weights: liveness 0.25, document 0.25, identity 0.20, device 0.15, graph 0.15 (override with `SENTINEL_RISK_WEIGHTS`, normalised).
- A completed **live** challenge adjusts liveness: pass → ×0.3, fail/expired → ≥80 (a *simulated* challenge does not adjust it).
- `evidence_quality = Σ(weight × confidence)`; `contribution` per agent sums to the base score.

## 5.6 Policy (`policy.py`) — bands and hard rules
Bands: **0–24 approve · 25–44 recapture · 45–64 live verification · 65–79 human review · 80–100 reject candidate.**

| Rule | Effect |
|---|---|
| `MULTIPLE_INDEPENDENT_INDICATORS` | ≥2 *independent families* (biometric / document / identity / network) each ≥70 with confidence ≥0.5 → floor **80** |
| `DOCUMENT_TAMPER_WITH_MISMATCH` | document ≥55 and identity ≥45 → floor 65 |
| `DOCUMENT_TAMPERING` | document ≥70 (conf ≥0.5) → floor 65 |
| `IDENTITY_MISMATCH` | identity ≥70 (conf ≥0.5) → floor 65 |
| `LINKED_FRAUD_NETWORK` / `SHARED_INFRASTRUCTURE` | device/graph ≥60 → floor 65 / ≥40 → floor 45 |
| `BIOMETRIC_INDICATORS_UNCONFIRMED` | liveness ≥50 and no challenge result → floor 45 |
| `LIVE_CHALLENGE_FAILED` / `SIMULATED_CHALLENGE` | floor 65 |
| `SINGLE_SIGNAL_CAP` | if ≤1 strong family → score capped at **79** (no single signal can reject) |
| `LOW_EVIDENCE_QUALITY` / `CRITICAL_EVIDENCE_MISSING` / `LOW_CONFIDENCE` | would-be approve/recapture → **recapture** |

Review status mapping: approve→`approved`; recapture→`recapture_requested`; live verification→`live_verification`; human review & reject→`pending_review`.
Explanation object: summary, drivers, negative/positive findings, **missing evidence**, policy rules, chart label.

## 5.7 Step 4 — challenge (if triggered)
Frontend `ChallengePanel` shows the random sequence + countdown. **Live camera:** `getUserMedia` → 5 JPEG frames/step → `POST /challenge/{id}/submit` (`mode=live_camera`).
**Simulated:** pass/fail buttons (`mode=simulated`). `Orchestrator.submit_challenge()` evaluates, stores a `phase=adaptive` agent result, creates a **reassessment**
`RiskAssessment`, then finalises. Submitting twice → 409.

## 5.8 Step 5 — results displayed
`GET /results` (analyst+) → `session_detail()` → Results page: gauge, decision, explanation, contribution chart (labelled *not SHAP*), agent scores, extracted fields
vs entered, face comparison, related applicants, execution timeline, agent evidence tables, score history (initial → reassessment). Evidence images are fetched with the
bearer token as blobs (`useAuthedImage`) because `/api/files/{id}` is protected.

## 5.9 Reviewer workflow
Queue (`/api/review/queue`: filters all / high_risk / pending_review / recapture_requested / approved / rejected; sort; search; source filter) → Investigation (`/review/:id`):
selfie vs document photo, original document vs ELA heatmap (flagged fields outlined), suspicious frames with timestamps, OCR vs entered fields, device/graph links, breakdown,
agent evidence, trace, reviewer actions + audit log → `POST /decision`.
- *Override* = approving anything that wasn't automated *approve*, or rejecting an automated approve/recapture/live-verification case → **reason ≥10 chars required** (server-enforced).
- Approving an automated *reject* candidate → **senior reviewer only**. Analysts get 403. Each action → `reviewer_actions` + `audit_logs`.

## 5.10 Reports
`GET /api/reports/{id}/json` and `/pdf` (ReportLab): session, masked applicant, decision + explanation, contributions, policy rules, agent results with evidence provenance, extracted
fields, face comparison, evidence references (hash/size), challenges, execution trace, reviewer actions, audit history, model versions; the PDF embeds selfie/doc photo/document/heatmap.
Each generation is audited.

## 5.11 Graph and analytics
- `/api/graph` → clusters (size, flagged count, hub identifiers, component scores, cluster risk) + nodes/edges; frontend lays out with d3-force, highlights clusters with risk ≥ 50, click-to-inspect.
- `/api/analytics` → dashboard KPIs (from DB) + evaluation vs synthetic ground truth (confusion matrix, accuracy, precision, recall, F1, FPR, FNR, false rejection rate, per-agent ROC AUC & precision/recall@50).

---

# 6. Additional and Advanced Features

## 6.1 Feature register (verified in code)
| # | Feature | What / why / how | Status |
|---|---|---|---|
| 1 | **Evidence provenance labels** | Every evidence item tagged `model_prediction / heuristic / rule / simulated / unavailable` (`schemas/agent.py`) so heuristics are never presented as proof; UI badges + `/system` page | ✅ Full |
| 2 | **Per-field tamper detection** | Per-text-field ELA ratio pinpoints *which* field was edited; annotated document artifact | ✅ Full (synthetic-validated) |
| 3 | **Hashed identifiers with OCR-tolerant matching** | Salted SHA-256 for doc/phone/email; compare via candidate corrections (`ocr_candidates`) so clear ID numbers are never stored | ✅ Full |
| 4 | **Adaptive orchestration + execution trace** | Plan, skip with reasons, adaptive triggers, intermediate scores, final explanation; rendered as a timeline | ✅ Full |
| 5 | **Confidence-aware fusion with missing-evidence redistribution** | Effective weights by confidence; failures excluded, never counted as fraud | ✅ Full |
| 6 | **Hard-rule policy + single-signal cap** | Listed in §5.6; every applied rule recorded and shown | ✅ Full |
| 7 | **Retroactive cluster escalation** | Earlier approved ring members auto re-queued; audited; counted in evaluation | ✅ Full |
| 8 | **Randomised live challenge** | Nonce-bound, expiring, server-validated head-turns + same-person check; honest simulated mode | ✅ Full (blink/spoken number are weak signals; camera path not exercised on a real webcam by us) |
| 9 | **Re-application awareness** | Same person re-applying isn't counted as device/IP sharing | ✅ Full |
| 10 | **Role-based reviewer access + mandatory override reasons + senior-only approvals** | Static bearer tokens → analyst/reviewer/senior | ✅ Full (basic auth) |
| 11 | **Audit log + PDF/JSON audit report** | Immutable-style event stream; masked data | ✅ Full |
| 12 | **Interactive fraud-network graph** | d3-force SVG, zoom/pan, cluster focus, node inspector, deep-link `?cluster=` | ✅ Full |
| 13 | **Analytics on synthetic ground truth** | With explicit "synthetic ≠ real-world" disclaimers | ✅ Full |
| 14 | **Capability register page** (`/system`) | Lists what is a model, heuristic, rule or unavailable | ✅ Full |
| 15 | **Reproducible demo scenarios A–D** | One-click loader in the wizard | ✅ Full |
| 16 | **Data retention purge** | Deletes *live* sessions older than N days | 🟡 Partial: runs only at API startup, not on a schedule |
| 17 | **Configurable weights** | `SENTINEL_RISK_WEIGHTS` | ✅ Full (restart required) |
| 18 | **DB migrations** | Versioned steps + `schema_version` | ✅ Basic (no Alembic) |
| 19 | **Optional ONNX deepfake classifier slot** | Loads `SENTINEL_DEEPFAKE_MODEL` if present | 🟡 Code path only; **no model supplied/tested** |
| 20 | **Browser E2E smoke script** | Scenarios A & C, investigation, PDF download | ✅ Script exists (manual run, not in CI) |

## 6.2 Proposed or claimed but **not** implemented
- Any **generative-AI model** in the running system (no LLM calls; no paid AI APIs). Gen-AI relevance is: (a) we defend against GenAI-made fakes, (b) the code was written with an AI coding assistant, (c) procedurally generated synthetic data. *Not* "GenAI-generated data".
- A trained deepfake classifier, AI-generated-document classifier, official ID/database verification, real device fingerprinting, IP reputation, SSO/MFA, rate limiting, encryption at rest, PostgreSQL, job queue, autoscaling.
- Server-side speech verification of the spoken number.

## 6.3 ⚠️ Reality checks — where earlier talk differs from the code
| Earlier statement (slides/discussion) | What the code actually does |
|---|---|
| "Stateless API, can scale out" | Verification runs in **in-process threads** and state is in a **local SQLite file + local disk**. It is *not* horizontally scalable as-is; that is an upgrade path (Postgres + queue + object storage) |
| "Verification ~1–2 s" | Measured ≈ 1.3 s average **locally** (dashboard KPI). On Render's free tier (small CPU) expect slower; video sessions took ~4.5 s locally |
| "OWASP practices" | We follow *principles* (input/file validation, role checks, no secrets in code, masked data). No formal OWASP review, no rate limiting, no CSRF/session hardening, applicant endpoints are open |
| "Compliant with KYC/AML/data-protection" | **No** compliance claim is made or assessed |
| "Spec: shadcn/ui" | shadcn-**style** hand-written components (no CLI) |
| "Spec: PyTorch/Hugging Face/EasyOCR/DeepFace" | Not used (OpenCV-Zoo ONNX + Tesseract) |
| "97.5 % recall / 0 % false rejection" | True **on our synthetic set only**, generated and tuned by us (see §10.4) |
| Deployed data | The Render free tier has an **ephemeral disk**; every restart/redeploy resets to the build-time seeded data (200 synthetic + A–D); live sessions and reviewer decisions are lost |
| Local `.env` | `backend/.env` (git-ignored) holds **local demo tokens**; the Render service uses *different*, randomly generated tokens |
| Hash salt on Render | The Dockerfile seeds the DB at **build time** using `ARG SENTINEL_HASH_SALT`, and the runtime uses the env var of the same name. We did not independently verify that Render passed the same salt to the build; if it did not, hashes of *seeded* phone/email/document numbers would not match newly submitted ones (device/IP/graph links by raw device ID and IP are unaffected). Test scenario D on the deployed site once to confirm |

---

# 7. Future Enhancements

## 7.1 Short-term (days–weeks)
- Plug in a **pretrained ONNX deepfake classifier** into the existing slot (e.g. export a face-forensics model) → turns "heuristic only" into "model + heuristic". Improves recall on high-quality fakes.
- **Applicant-channel auth + rate limiting** (signed session tokens, per-IP limits) → closes the open-endpoint gap.
- **LLM-written plain-language case summaries** from the structured evidence (optional, off by default; no raw PII sent) → faster reviewer triage.
- Scheduled retention job; encrypted evidence files; admin UI for weights/policy.
- Add CI (GitHub Actions) running backend, frontend and the E2E script.

## 7.2 Advanced technical
- Landmark-rich model (68/468 points) for true **eye-aspect-ratio blink** and lip-sync/rPPG liveness; passive depth/3D cues.
- **AI-generated-document classifier** and template matching per real issuing format; MRZ/QR/hologram checks.
- Learned fusion (calibrated gradient-boosted model) with **real SHAP** on labelled production data, while keeping the rule floors for safety.
- Graph ML (node embeddings / community detection) for subtle rings; temporal graph features.
- Adversarial robustness testing (print/replay variants, GAN-fakes), demographic **fairness evaluation**.

## 7.3 Scalability & performance
- SQLite → **PostgreSQL**; evidence → object storage (S3-compatible); **Redis/RQ or Celery** worker pool; stateless API replicas behind a load balancer.
- Batch/stream frames, GPU or quantised models for video, caching of face embeddings, async OCR.
- Observability (structured logs → metrics/traces, SLOs on p95 verification time).

## 7.4 User experience
- Mobile-first capture guidance (live quality feedback: blur/lighting/face-in-frame before upload), multi-language UI, accessibility audit.
- Reviewer: keyboard shortcuts, bulk actions, case assignment/SLA timers, comment threads, saved filters.
- Applicant-facing status page and recapture instructions with sample images.

## 7.5 Real-world deployment & integration
- Integrate with **official verification sources** (e.g. issuer APIs/DigiLocker-style services) where legally permitted; real device-intelligence/IP-reputation vendors.
- Core-banking/LOS webhooks and a decision API; SSO (OIDC/SAML) + MFA for reviewers; SIEM export of audit logs.
- Compliance work: data-protection impact assessment, retention policy, ISO 30107 PAD testing, penetration test, model-risk documentation.
- Pilot with a partner using **real (consented) data** to replace synthetic metrics with measured ones.

---

# 8. Complete Demo Presentation Script

**Before you start (5 minutes ahead)**
- Open <https://sentinel-identity-seven.vercel.app>; sign in with the **`senior1`** token (Render → Environment → `SENTINEL_REVIEWERS`). Wake the backend: the free Render plan **sleeps after ~15 min idle** and the first call can take ~a minute — click around the dashboard first.
- Have a second tab on `/docs` (API docs) and `docs/architecture` image ready. Allow camera permission if you plan the live challenge.
- Don't push to GitHub right before presenting (auto-redeploy resets data and takes ~7 min).
- Fallback if the cloud is slow: run locally (`README.md` Quick start) at `http://localhost:5173`.

Total time ≈ **8–9 minutes**. Each step: **Do → Screen → Say → Under the hood → Transition**.

---

### Step 0 — Introduction (45 s) — *no screen action, or the title slide*
- **Say:** "Fraudsters now use face swaps, replayed videos, edited IDs and synthetic identities to open mule accounts at scale. Manual reviewers can't spot good fakes — and over-rejecting hurts genuine customers. SENTINEL is an agentic AI system: six independent agents, an orchestrator that adapts, and an explainable decision that a human can audit."
- **Say (3 ideas to pre-load):** "Independent signals, not one model. Adaptive, not pass/fail. Explainable, not a black box."
- **Transition:** "Let me show you the system rather than describe it."

### Step 1 — Overview dashboard (60 s)
- **Do:** Land on **Overview** (`/`).
- **Screen:** KPI tiles (sessions, approved, under review, high-risk, fraud detection rate, false rejection rate, avg verification time), trend/decision/risk charts, "Recent suspicious applications".
- **Say:** "Everything here is computed live from the database. We seeded 200 synthetic applications — planted fraud and ground-truth labels — and ran them through the real agents. On that synthetic set: ~97.5 % of fraud flagged and **0 % of genuine applicants made rejection candidates**. That's synthetic-data performance, not real-world — the disclaimer is on the page."
- **Under the hood:** `GET /api/analytics` → `services/analytics.py` (`dashboard()`, `evaluation()`), SQL over `onboarding_sessions` + `agent_results`.
- **Transition:** "Let's onboard someone. I'll start with a genuine applicant."

### Step 2 — Scenario A: genuine applicant → Approve (90 s)
- **Do:** **New verification** → click **A · Genuine applicant** → *Continue* ×3 → **Start verification**.
- **Screen:** Prefilled wizard → *Agent execution* list animating: Document → Liveness → Identity → Device → **Identity graph: Skipped**. Gauge settles at ≈3, badge **Approve**. Click **View explainable results**.
- **Say:** "Notice the graph agent was *skipped* — nothing about this applicant is shared with anyone else, so the orchestrator didn't spend effort. The progress you see is the real backend state, polled every 450 ms."
- **On results:** "Here is *why*: weighted risk contributions — and we label it 'not SHAP' because it's a weighted contribution, not a SHAP calculation. Supporting findings, face match score — a similarity, not a probability."
- **Under the hood:** `POST /create` → uploads → `POST /verify` (202) → background thread `Orchestrator.run()`; `GET /status` polling; `fusion.fuse()` + `policy.decide()`.
- **Transition:** "Now an attacker who edits an ID."

### Step 3 — Scenario B: document tampering → Human review (2 min)
- **Do:** New verification → **B · Document tampering** → run → **View explainable results** → **Investigation view**.
- **Screen (results):** Score **65**, *Human review*, policy rule `DOCUMENT_TAMPER_WITH_MISMATCH`.
- **Say:** "The card says 'RAHUL MEHRA'; the applicant typed 'Rahul Mehta'. The document agent flags the **full_name field** — its compression error is about 1.6× the other text fields, which is what re-typed text looks like — and the metadata names an image editor. Two *independent* signals agree, so the policy raises the score to the review band. A single weak signal could never do that."
- **Screen (investigation):** selfie vs document photo, original document with the name outlined vs **ELA heatmap**, field table with ⚠ on the name, per-signal badges **Model / Heuristic / Rule**.
- **Say:** "Every signal is labelled — heuristics are never presented as proof."
- **Do:** Click **Approve** → dialog → try to confirm without a reason (blocked) → cancel. Then **Reject** with a reason → confirm. Then **PDF report**.
- **Say:** "Overriding the automated decision requires a written reason; roles are enforced — analysts are read-only, only a *senior* reviewer can approve a rejection candidate. Everything lands in the audit log and the report."
- **Under the hood:** `document_agent.extract_fields` + per-field ELA ratio; `identity_agent` name `token_sort_ratio`; `POST /review/{id}/decision` rules; `reports/builder.py`.
- **Transition:** "Documents can be perfect and the video can still be fake. Scenario C."

### Step 4 — Scenario C: replay attack → live challenge (2 min)
- **Do:** New verification → **C · Replay attack** → run.
- **Screen:** Liveness agent shows **High risk**; status **Awaiting challenge**; the *Adaptive liveness challenge* card appears with a countdown and a randomised 4-step sequence.
- **Say:** "Selfie and video are re-captures of a screen — periodic moiré, a device bezel, frozen frames. But those are *heuristics*, so SENTINEL doesn't reject. It asks the applicant to prove they're live: a random, nonce-bound sequence that a recording can't follow."
- **Do (pick one):** **Option 1 (preferred if camera works):** *Enable camera → Start live challenge* and perform the prompts. **Option 2:** click **Simulate pass**.
- **Say:** "Live mode is validated server-side from facial landmarks and checked against the selfie. The demo buttons are recorded as **simulated** and **never** clear risk — look: even a simulated *pass* sends this case to a human reviewer (`SIMULATED_CHALLENGE`)."
- **Screen:** Results show score history **initial 45 → reassessment 65** and the timeline with the *Adaptive challenge issued/executed* steps.
- **Under the hood:** `challenge_agent.generate_actions` (`secrets.SystemRandom`), `POST /challenge/{id}/submit`, `Orchestrator.submit_challenge()` → second `RiskAssessment`.
- **Transition:** "The last attack doesn't show up in any single application — it shows up in the connections."

### Step 5 — Scenario D: fraud ring (90 s)
- **Do:** New verification → **D · Synthetic identity fraud ring** → run → results.
- **Say:** "Clean documents, matching face — but this device and phone are shared with other 'different' applicants. The device agent finds it, which *adaptively triggers* the graph agent; cluster risk is very high, and the case goes to review."
- **Do:** **Related applicants** card → **Graph**, or sidebar → **Fraud network**.
- **Screen:** Three red rings of linked identities (device, IP, phone nodes); click a cluster → hub identifiers, applicants, cluster risk components; click an applicant → investigation link.
- **Say:** "And here's an advanced feature: when SENTINEL discovers a ring, members who were auto-approved *earlier* are automatically sent back to review — 6 retroactive escalations in our seeded data."
- **Under the hood:** `services/graph_service.py` (NetworkX components), `engine._escalate_cluster`, `GET /api/graph`, d3-force layout in `FraudGraph.tsx`.
- **Transition:** "Let me close with the reviewer's daily view and how we measure honestly."

### Step 6 — Reviewer queue, analytics, transparency (60 s)
- **Do:** **Reviewer queue** → switch filters (High risk, Pending, Approved) → sort by risk. Then **Model performance** → confusion matrix, per-agent AUC. Then **Agents & capabilities**.
- **Say:** "Reviewers see only the uncertain cases, ranked. The analytics page says plainly that this is synthetic performance. And the capability page lists what is a pretrained model, what is heuristic, and what is *unavailable* — for example, no trained deepfake classifier is plugged in yet. We'd rather show that than overclaim."
- **Under the hood:** `api/review.py::queue`, `services/analytics.py::evaluation`, `GET /api/system/status`.

### Step 7 — Conclusion (30 s)
- **Say:** "SENTINEL isn't a deepfake detector — it's an explainable decision system: independent agents, adaptive verification, retroactive ring detection, human-in-the-loop, and audit-ready reports. It's fast for genuine users, tough on fraud, and honest about its limits. Next step: plug in a trained deepfake model and pilot on consented real data."

**If something goes wrong:** *Backend not responding* → wait ~60 s (wake-up) or switch to local. *Camera blocked* → use **Simulate pass** and say so. *Challenge card doesn't appear for C* → open the earlier seeded Scenario C session from the Reviewer queue (filter "Pending review", search "Arjun Rao") and walk through its evidence and timeline instead.

---

# 9. Technical Architecture and System Design

## 9.1 Architecture (text diagram)
```
┌──────────────────────────── Vercel ────────────────────────────┐
│  React + TS SPA (Vite)  ─ pages: Dashboard, Wizard, Results,   │
│  Queue, Investigation, Graph, Analytics, System, Login         │
│  services/api.ts  (fetch + Bearer token, VITE_API_BASE)        │
└───────────────────────────────┬────────────────────────────────┘
                                │ HTTPS / JSON + multipart
┌───────────────────────────────▼──── Render (Docker) ───────────┐
│ FastAPI (app/main.py) — CORS, error handlers, lifespan(init_db,│
│ retention purge)                                               │
│  api/onboarding · api/review · api/misc  ── Pydantic schemas   │
│        │ create/uploads/verify                ▲ status/results │
│        ▼                                      │                │
│  verification.py ── daemon thread ──▶ Orchestrator (engine.py) │
│                                       plan → agents → fuse →   │
│                                       policy → adaptive → final│
│   ┌──────────── Agents (agents/*.py, BaseAgent contract) ─────┐│
│   │ document  liveness  identity  device  graph  challenge    ││
│   └─────┬─────────┬───────────┬──────────┬───────────────────┘│
│  Tesseract   OpenCV YuNet/SFace/FFT   RapidFuzz   NetworkX     │
│   (services: ocr, face, graph, storage, audit, analytics,      │
│    serializers, retention)   reports/builder.py (ReportLab)    │
│        │                                                       │
│  SQLite (SQLAlchemy, 10 tables, migrations)  +  evidence files │
│  on local disk (random names, 0600)                            │
└────────────────────────────────────────────────────────────────┘
 External: GitHub (push-to-deploy), OpenCV Zoo (models, at build), Tesseract (apt)
```

## 9.2 Components and responsibilities
| Component | Responsibility |
|---|---|
| `api/*` | HTTP boundary: validation, auth/roles (`api/deps.py`), serialisation, status codes |
| `orchestrator/engine.py` | Workflow brain: plan, execution order, adaptive triggers, persistence, trace, challenge reassessment, retroactive escalation |
| `orchestrator/fusion.py` | Confidence-aware weighted score + contribution breakdown |
| `orchestrator/policy.py` | Bands, hard rules, caps, safety fallbacks, explanation |
| `agents/*` | Independent evidence producers behind one contract |
| `services/*` | Reusable infrastructure: models, OCR, storage, graph, audit, analytics, retention |
| `database/*`, `models/*` | Persistence and schema evolution |
| `reports/builder.py` | PDF/JSON audit artifacts |
| `frontend/*` | Presentation, live progress, review actions, visual analytics |

## 9.3 Frontend ↔ backend communication
Plain REST. Reviewer token → `Authorization: Bearer`. Applicant flow polls `/status` (450 ms) while `status=running`; the polling pauses at `awaiting_challenge`.
Images load via authenticated blob fetch. In dev, Vite proxies `/api` to `:8000`; in production the SPA uses `VITE_API_BASE`, and the backend's CORS allow-list/regex permits the Vercel origin.

## 9.4 Important design decisions and why
1. **Agent contract + isolation** → independent testing, graceful degradation, failures never become fraud evidence.
2. **Evidence provenance labels** → honesty about heuristics vs models; supports explainability and audit.
3. **Weighted fusion + hard rules** → transparent and tunable; rules encode fairness (single-signal cap) that a black-box model wouldn't guarantee.
4. **Adaptive execution** → saves compute and friction; the challenge is a *targeted* extra signal, not a blanket requirement.
5. **Hash instead of store identifiers** → privacy; OCR-candidate matching preserves usability.
6. **Same-identity exclusion** → prevents punishing honest retries.
7. **Background thread + polling** (not websockets/queue) → simplest thing that gives *real* backend progress in a hackathon; documented as a scaling limitation.
8. **SQLite** → zero-ops demo; swap-able via `SENTINEL_DATABASE_URL`.
9. **Pretrained OpenCV-Zoo ONNX, CPU-only** → small, licensing-friendly, deployable on a free tier.
10. **Seed through the real pipeline** → evaluation reflects the code, not hard-coded labels.
11. **Build-time seeding in Docker** → the deployed demo starts with data (cost: long build, data resets on redeploy).

---

# 10. Testing and Validation

## 10.1 What exists
| Level | Files | Count | What it covers |
|---|---|---|---|
| Backend unit | `backend/tests/test_units.py` | 17 | Verhoeff/format/masking, OCR-candidate recovery, document agent (genuine vs tampered, masked fields), ELA output, identity agent (match/mismatch), liveness (selfie replay, blur → inconclusive, genuine vs replay video), **missing input ⇒ unavailable (not fraud)**, **agent failure isolation**, band boundaries, fusion/policy rules (single-signal cap, multi-signal reject, failed agent ⇒ recapture, low quality ⇒ recapture, challenge pass/fail/simulated), contributions sum to base score |
| Backend integration / E2E | `backend/tests/test_api_e2e.py` | 11 | Health/system, create-validation, upload validation (bad bytes), auth/roles (401/403), **Scenario A–D end-to-end through HTTP with the real agents**, override requires reason, senior-only approval, PDF/JSON report content (no clear document number leaks), live-camera challenge with a static image fails, analytics endpoint |
| Frontend | `frontend/src/test/app.test.tsx` | 10 | Form validation rules, override-rule parity with backend, decision/provenance badges, contribution chart labelling, login redirect/sign-in, login error state, reviewer queue render + filter request |
| Browser E2E (manual script) | `frontend/e2e/demo-flow.cjs` | script | Wizard → Scenario A (approve) → Scenario C (challenge, simulated pass → human review) → investigation → PDF download; asserts no page errors |
| Layout check | ad-hoc | — | No horizontal overflow at desktop and 390 px widths on all pages |

**Last results:** backend **28 passed**; frontend **10 passed**; `tsc` and `vite build` clean; the E2E script reported *approve* for A, *human_review* for C-after-simulated-pass, a ~660 KB PDF, and no page errors.
Run: `cd backend && python -m pytest -q`; `cd frontend && npm test`; E2E needs API + UI running.

## 10.2 Scenarios tested (inputs → outputs)
| Scenario | Input | Expected | Observed |
|---|---|---|---|
| A genuine | clean synthetic Aadhaar-style card, matching details, selfie+video, fresh device | Approve | **Approve, score ≈2.7**, graph skipped |
| B tampering | PAN-style card, name re-typed "RAHUL MEHRA" vs entered "Rahul Mehta" | Human review | **Human review, 65** (`DOCUMENT_TAMPER_WITH_MISMATCH`) |
| C replay | screen-replay selfie + video | Recapture/live verification | **Live verification, 45** + challenge; after *simulated* pass → **65 human review** |
| D ring | clean docs; device + phone shared with ring | High risk/review | **Human review, 65**; cluster risk ≈99 |

## 10.3 Errors and edge cases handled
- **Validation:** bad email/DOB/IP → 422 with field messages; non-image or spoofed extension → 422; oversize → 422; empty verify → 422; unknown session → 404; duplicate challenge → 409; wrong role → 403; no token → 401.
- **Evidence problems:** blurry/dark/no-face selfie → inconclusive → **recapture**; missing OCR/face model → agent *unavailable*; crashed agent → `error`, excluded; heavy blur on selfie face → face match *unavailable*, not mismatch.
- **Fairness guards:** single-signal cap; poor quality ≠ suspicion; re-applications not penalised; rejection candidates need humans.
- **Security hygiene:** hashed/masked identifiers, `0600` random filenames, path-traversal check in `/api/files`, structured errors without stack traces, no secrets in repo.
- **Challenge:** expiry (180 s), reuse blocked, wrong frame count rejected, mirrored camera handled.

## 10.4 Evidence it works — and why to stay humble
Synthetic evaluation (204 labelled sessions: 125 genuine / 79 fraud): TP 77, FP 2, TN 123, FN 2 → accuracy **98.0 %**, precision **97.5 %**, recall **97.5 %**, F1 **0.975**,
FPR **1.6 %**, FNR **2.5 %**, **false rejection 0 %**, genuine auto-approval **92 %**. Per-agent ROC AUC: document **1.000**, liveness **0.953**, device **0.926**, identity **0.833**, graph **0.812**.
Weakest areas: **face swap 75 % (6/8)**, graph recall ≈48 % on its target types (it is adaptive and has only one view of the ring at a time).
> ⚠️ **These numbers are optimistic.** The generator and the heuristics were built by the same team; a perfect document AUC mostly proves the synthetic tamper is detectable.
> They say nothing about real fraud, new attack styles, or demographic fairness.

## 10.5 Current limitations
No trained deepfake model; weak blink/spoken-number signals; synthetic device data; open applicant endpoints, no rate limiting; static-token reviewer auth; evidence unencrypted at rest;
in-process threading + SQLite (not horizontally scalable); data reset on free-tier redeploys; frontend tests don't automatically cover graph interactions or file-upload handling (covered only by manual/E2E script);
the live-camera challenge was validated with synthetic frames and the server logic, not extensively on real webcams; Docker build was only exercised on Render's builder (no local Docker daemon was available).

---

# 11. Technical Questions and Viva Preparation

**Problem & solution**

1. **Q: In one sentence, what does SENTINEL do?** A: It screens every onboarding session with six independent agents and an adaptive orchestrator, fuses their evidence into an explainable risk score, and routes the case to approve / recapture / live verification / human review / rejection candidate.
2. **Q: Why not just train one deepfake classifier?** A: One model is brittle and unexplainable, and the problem is broader than deepfakes (documents, rings, devices). Independent signals are harder to beat together, and each can be explained to a reviewer.
3. **Q: How do you avoid rejecting genuine users?** A: Poor quality → recapture; missing/failed evidence lowers confidence, never raises risk; no single signal can reject (`SINGLE_SIGNAL_CAP`); rejection candidates still need a human (and a senior to approve them). On our synthetic set 0 % of genuine users were rejection candidates.
4. **Q: What's "agentic" here?** A: Agents are independent modules; the orchestrator plans, skips agents with reasons, triggers the graph agent or a live challenge when evidence warrants, re-scores, and records a trace. It is rule-driven orchestration, not an LLM agent.
5. **Q: Do you use generative AI?** A: Not in the running system. We defend against GenAI fakes; we built it with an AI coding assistant; the test data is procedurally generated. An LLM case summariser is on the roadmap.

**Technology selection**

6. **Q: Why FastAPI?** A: Pydantic validation, async, automatic OpenAPI docs, and a clean fit for typed agent schemas.
7. **Q: Why OpenCV YuNet/SFace instead of Hugging Face models or DeepFace?** A: They're small CPU-only ONNX models available through an allowed download host (Hugging Face was blocked in our build environment) and deployable on a free tier.
8. **Q: Why Tesseract over EasyOCR?** A: Lightweight, no PyTorch dependency, installable with `apt`, good enough on clean printed cards; EasyOCR was allowed by the spec but heavier.
9. **Q: Why SQLite?** A: Zero-ops for a demo and enough for the data volume; configurable via `SENTINEL_DATABASE_URL`, with Postgres as the production step.
10. **Q: Why NetworkX?** A: Simple connected-component and degree analysis for rings; the spec named it; fine at this scale.
11. **Q: Why Vercel + Render?** A: Vercel serves the static SPA with a CDN; Render runs the Docker backend (Tesseract needs a system package). Railway was attempted but the trial expired.

**Architecture & implementation**

12. **Q: Walk me through one verification.** A: create → upload → verify (202) → background orchestrator: document, liveness, identity, device, then graph if triggered → fusion → policy → maybe challenge → final decision; the UI polls `/status` and then loads `/results`.
13. **Q: How is the score computed?** A: `effective_weight = w × (0.5+0.5×confidence)`; weighted average of adjusted risks; missing agents drop out and weights redistribute; then policy floors/caps are applied and the result is mapped to a band.
14. **Q: How does the document agent find which field was edited?** A: Luminance ELA at q90; for each OCR-located field it takes the mean of the top-20 % error pixels and divides by the median across fields. Re-typed text compresses differently; ratio ≥1.25–1.6 raises risk. In our calibration untouched ≤1.12×, edited ≥1.58×.
15. **Q: How do you detect replay attacks?** A: Indicators: FFT periodic peaks (moiré), dark bezel, glare, colour cast, frozen/duplicated frames, low motion. They are heuristics — they trigger a live challenge instead of a rejection.
16. **Q: How does the face match work, and what does the score mean?** A: SFace embeddings; cosine similarity of selfie vs card photo; ≥0.363 is OpenCV's published threshold. It is a similarity, not a probability of identity.
17. **Q: How do you compare document numbers without storing them?** A: Store salted SHA-256 at submission; at verification generate OCR-confusion variants of the read number (O/0, X/K …) and compare hashes.
18. **Q: How does the live challenge resist replay?** A: Random, nonce-bound sequence with expiry; server checks left/right head turns from landmark yaw, same person via SFace, and motion. A static or pre-recorded clip can't follow an unpredictable sequence.
19. **Q: What is retroactive escalation?** A: If the graph agent finds a suspicious cluster (risk ≥60), earlier members who were auto-approved with no human action go back to `pending_review`; it is traced and audited.
20. **Q: How do you stop the same honest person from being flagged for re-applying?** A: The device and graph logic treat records with the same document hash and a similar name as the same identity.

**Database & APIs**

21. **Q: What tables do you have and why?** A: Ten: applicants, sessions, documents (evidence + artifacts), agent_results, risk_assessments (versioned), device_records, identity_relationships, reviewer_actions, audit_logs, verification_challenges — to give full traceability from decision to evidence.
22. **Q: How are schema changes handled?** A: An ordered migration list with a `schema_version` table, applied at startup (no Alembic yet).
23. **Q: Which endpoints need authentication?** A: Reviewer endpoints (results, queue, investigation, graph, analytics, reports, files) need a bearer token with a role; applicant-channel endpoints (create, uploads, verify, status, challenge) are open in this prototype.

**Security & reliability**

24. **Q: How do you protect sensitive data?** A: Hashing and masking of identifiers, no clear numbers in logs/reports, randomised `0600` file names, role-based access, retention purge, env-based secrets. We don't have encryption at rest or MFA yet.
25. **Q: What if an agent fails or a model file is missing?** A: `BaseAgent.run` catches it; the agent returns `error/unavailable` with zero risk and zero confidence; fusion excludes it; policy may route to recapture but never treats the failure as fraud.
26. **Q: Is the system compliant with KYC/AML/data-protection laws?** A: We make no compliance claim. We follow principles (explainability, human oversight, minimisation, audit trail) but have not assessed formal compliance.

**Testing & limitations**

27. **Q: How do you know it works?** A: 28 backend tests including end-to-end scenarios A–D over HTTP, 10 frontend tests, a browser E2E script, and a labelled synthetic evaluation (98 % accuracy, 0 % false rejection).
28. **Q: What are the biggest weaknesses?** A: No trained deepfake classifier; synthetic-only validation (optimistic); weak blink/speech signals; open applicant endpoints; not horizontally scalable; ephemeral free-tier data.
29. **Q: Face-swap recall is only 75 % — why?** A: Our face-swap indicator (noise smoothness around the face) is a crude heuristic and our synthetic swaps vary in strength; a trained model is the real fix, which is why the classifier slot exists.

**Future scope**

30. **Q: What would you do next?** A: Plug in a trained deepfake classifier, add applicant auth/rate limiting, move to Postgres + queue + object storage, LLM-based reviewer summaries, fairness evaluation, and a pilot on consented real data.

---

# 12. Final Project Summary

## 12.1 One-minute explanation
"Onboarding fraud has changed: attackers use deepfakes, replayed videos, edited IDs and synthetic identities, and manual review can't keep up — while over-rejecting hurts real customers. SENTINEL
is an agentic AI system with six independent agents — liveness, document forensics, identity cross-check, device and velocity, a fraud-ring graph, and a randomised live challenge. An orchestrator
runs them adaptively, fuses their evidence into one explainable risk score, and routes the case to approve, recapture, live verification, human review or a rejection candidate. Reviewers get
side-by-side evidence, a fraud-network graph, mandatory-reason overrides and audit-ready PDF reports. On our synthetic test set it flags about 97 % of planted fraud with no genuine applicant
becoming a rejection candidate — and we're upfront that those are synthetic numbers."

## 12.2 Three-minute explanation (outline to speak from)
1. **Problem (30 s):** fraud at scale via GenAI fakes and rings; human review doesn't scale; false rejections hurt inclusion; auditors need explanations.
2. **Idea (30 s):** not one detector — independent agents with a common contract, an orchestrator that adapts, and a policy that encodes fairness.
3. **How it works (60 s):** walk the flow — upload → document/liveness/identity/device agents → adaptive graph + live challenge → confidence-weighted fusion → policy rules → decision with reasons → reviewer + audit. Mention the key innovations: per-field tamper detection, provenance labels, retroactive ring escalation, single-signal cap, hashed identifiers.
4. **Demo highlights (30 s):** four scenarios — genuine approved, tampered ID to review, replay triggers a challenge, ring found in the graph.
5. **Honesty & next steps (30 s):** synthetic data and heuristics; no trained deepfake model yet; roadmap — classifier, Postgres/queue, applicant auth, pilot with real consented data.

## 12.3 Strong concluding statement
"SENTINEL doesn't just ask *is this face fake?* — it asks *can we trust this onboarding, and can we prove why?* Fast for genuine customers, tough on fraud, and transparent about what it knows and what it doesn't."

## 12.4 Key differentiators
- Multi-agent, **adaptive** workflow (agents skipped or triggered with recorded reasons).
- **Explainability by construction**: provenance labels, weighted contributions, policy rules, full trace.
- **Field-level** document tamper localisation.
- **Fairness-first policy**: recapture over rejection, single-signal cap, humans for rejections.
- **Retroactive** fraud-ring escalation.
- **Privacy-minded**: hashed/masked identifiers, synthetic data only.
- **Honest scope**: capability register, synthetic-metrics disclaimers, simulated-vs-live challenge distinction.

## 12.5 Main value delivered
Lower mule-account and synthetic-identity exposure, faster approval for genuine applicants, smaller and better-evidenced reviewer queues, and decisions that auditors can trace — in a modular architecture where
better models (a trained deepfake classifier, real device intelligence, official ID checks) can be added as new agents without redesigning the system.

---

### Appendix A — Handy facts to remember
- **Scale of code:** ~4.7k lines backend app, ~4.2k lines frontend, ~0.9k lines scripts, ~0.45k lines backend tests; 10 DB tables; 23 route handlers; 9 UI pages; 6 agents.
- **Seed data:** 204 labelled sessions (200 synthetic + demo A–D) — 125 genuine, 79 fraud.
- **Key thresholds:** SFace same-identity 0.363; name match 93 / partial 75; ELA field ratio 1.25→1.6; challenge yaw 0.14; challenge TTL 180 s; graph trigger: device-related or doc/identity ≥50; retro-escalation cluster ≥60; challenge trigger liveness ≥40.
- **Environment variables:** `SENTINEL_REVIEWERS`, `SENTINEL_HASH_SALT`, `SENTINEL_CORS_ORIGINS`, `SENTINEL_CORS_ORIGIN_REGEX`, `SENTINEL_RISK_WEIGHTS`, `SENTINEL_MAX_IMAGE_MB`, `SENTINEL_MAX_VIDEO_MB`, `SENTINEL_RETENTION_DAYS`, `SENTINEL_CHALLENGE_TTL_SECONDS`, `SENTINEL_DEEPFAKE_MODEL`, `SENTINEL_DATABASE_URL`, `SENTINEL_LOG_LEVEL`; frontend `VITE_API_BASE`.
- **Git:** two commits on branch `ccr-6a9e14fb-2yniif` (feature build, deployment config); both Render and Vercel track this branch.

### Appendix B — Where to find things
| Need | File |
|---|---|
| Decision logic | `backend/app/orchestrator/{engine,fusion,policy}.py` |
| Each agent | `backend/app/agents/*.py` |
| API | `backend/app/api/{onboarding,review,misc}.py` |
| Schema | `backend/app/models/entities.py`, `database/session.py` |
| Reports | `backend/app/reports/builder.py` |
| UI | `frontend/src/pages/*`, `components/sentinel.tsx` |
| Data scripts | `scripts/*.py` |
| Docs | `docs/{architecture,demo_script,limitations,evaluation_report}.md`, `README.md` |
