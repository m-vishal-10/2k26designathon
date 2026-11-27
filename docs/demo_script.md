# Demo script (≈ 8 minutes)

Before you start, complete the README "Quick start" steps: the database is seeded, the API is running on
:8000 and the UI on :5173. Sign in with the **senior reviewer** token from `backend/.env`.

## 0. Framing (30 s)

"Fraudsters open mule accounts with replayed selfies, edited IDs and synthetic identities. SENTINEL runs
six independent agents on every onboarding session, adapts the workflow when evidence is weak, and
explains every decision to a human reviewer."

## 1. Overview dashboard (45 s)

* KPI tiles: sessions, approved, under review, high risk, detection rate, **false rejection rate 0%**,
  genuine friction, average verification time. All of it is computed from the database.
* Point to the disclaimer: "these are synthetic-data metrics, not real-world claims."

## 2. Scenario A: genuine applicant → APPROVE (1 min)

*New verification → Load demo scenario A → Continue ×3 → Start verification.*

* Watch the agents run live: document, liveness, identity, device.
* The **identity graph is skipped**, with the reason "no shared identifiers". That is the orchestrator
  deciding not to spend effort.
* Approve, score ~3. Open the results: contribution chart, "Supporting findings", face match cosine 0.8+
  (explicitly *not a probability*).

## 3. Scenario B: document tampering → HUMAN REVIEW (1.5 min)

*Load scenario B → run.*

* The document agent flags the **full_name field: error level 1.6× the other text fields**, and the
  metadata names Photoshop.
* The cross-check shows the typed name "Rahul Mehta" against the card's "RAHUL MEHRA".
* Policy rule `DOCUMENT_TAMPER_WITH_MISMATCH` lifts the score to 65, so the case goes to human review.
* Open **Investigation**: selfie next to the document photo, original document next to the ELA heatmap
  (the name field is outlined), the field table, and per-signal provenance badges (Model / Heuristic /
  Rule).
* Click **Approve** without a reason. The UI blocks it because an override needs a reason. Then
  **Reject** with a reason. The audit log updates. Download the **PDF report**.

## 4. Scenario C: replay attack → LIVE VERIFICATION + adaptive challenge (2 min)

*Load scenario C → run.*

* Liveness: moiré peaks, bezel, frozen/duplicated frames, with timestamped suspicious frames.
* The orchestrator **issues a randomised, nonce-bound challenge** (turn left/right in random order,
  plus blink or read a number) with an expiry timer.
* Option 1, live: enable the camera and perform the sequence. Head turns are validated server-side from
  landmarks, and the performer is matched against the selfie.
* Option 2, demo control: **Simulate pass**. The case still goes to **human review**, because simulated
  evidence is never trusted (`SIMULATED_CHALLENGE`). Show the score history: initial → reassessment.

## 5. Scenario D: synthetic identity ring → HIGH RISK / REVIEW (1.5 min)

*Load scenario D → run.* The documents are clean and the selfie matches.

* The device agent finds the device ID shared with 5+ other identities, a burst from the same IP and a
  reused phone number.
* The orchestrator therefore **triggers the graph agent**. The cluster has 8 identities and risk 99.
* Open **Fraud network**: three red rings. Click the cluster and inspect the hub device and IP nodes.
* Mention **retroactive escalation**: ring members approved before the ring became visible are
  automatically sent back to review.

## 6. Model performance & transparency (45 s)

* Confusion matrix, precision/recall/F1, FPR/FNR, false rejection rate, decisions by fraud type, and
  agent-level ROC AUC.
* **Agents & capabilities** page: what runs as a pretrained model, what is heuristic, and what is
  explicitly unavailable (deepfake classifier, government ID verification).

## Close (15 s)

"Independent agents, adaptive flow, human in the loop, and an honest account of what the system can and
cannot know."
