# SENTINEL user guide

This guide explains, in plain language, how to use the SENTINEL web app. It assumes the app is already
running (see the README "Quick start"): open **http://localhost:5173** in your browser.

> Everything in SENTINEL is **synthetic test data**. No real people, documents or government systems are
> involved.

---

## What the app does, in one paragraph

When someone opens an account online, they usually upload an ID card, take a selfie and sometimes
record a short video. SENTINEL checks that evidence for signs of fraud, such as an edited ID card, a
photo of a screen instead of a real face, or one phone being used by many "different" people. It gives
each application a **risk score from 0 to 100** and suggests what to do next. A human reviewer always
has the final say.

---

## 1. Sign in

1. Open http://localhost:5173. You'll land on **Reviewer sign-in**.
2. Paste an access token into the box and sign in.
   - The tokens are in `backend/.env`, on the `SENTINEL_REVIEWERS` line. Each entry looks like
     `id:role:TOKEN:Name`, and you only paste the `TOKEN` part.
3. The token you choose decides what you're allowed to do:

| Role | What you can do |
|---|---|
| **Analyst** | Look at everything, but can't make decisions |
| **Reviewer** | Everything an analyst can do, plus approve, reject or request more evidence |
| **Senior reviewer** | Everything a reviewer can do, plus approve cases the system marked for rejection |

Tip: use the **senior reviewer** token if you want to try every feature.

To sign out, click the sign-out icon at the bottom of the left sidebar.

---

## 2. Finding your way around

The left sidebar has six pages:

| Page | What it's for |
|---|---|
| **Overview** | Headline numbers: how many applications came in, how many were approved, how many are risky |
| **New verification** | Check a new applicant (or load a ready-made demo) |
| **Reviewer queue** | The to-do list of applications for humans to look at |
| **Fraud network** | A map showing which applicants share phones, devices or internet addresses |
| **Model performance** | How accurate the system is on the test data |
| **Agents & capabilities** | Which checks are running, and which are not available |

The **New verification** button at the top right is a shortcut to start a new check from any page.

---

## 3. Check a new applicant

Go to **New verification**. There are four steps along the top. Click **Continue** to move forward and
**Back** to go back.

### The easiest way: load a demo

At the top of the page there's **Load a reproducible demo scenario**. Pick one, and every field and file
is filled in for you. Then keep clicking **Continue** and press **Start verification**.

| Demo | Story | What SENTINEL should say |
|---|---|---|
| **A** | An honest applicant | **Approve** |
| **B** | Someone edited the name on their ID card | **Human review** |
| **C** | Someone held a phone screen up to the camera instead of their own face | **Live verification** (prove you're real) |
| **D** | A fraud ring: one device and one phone shared by many "people" | **Human review / high risk** |

### Or fill it in yourself

**Step 1: Applicant.** Type the person's details: full name, date of birth, phone, email, document type
(PAN-style, Aadhaar-style or generic) and document number. If something is in the wrong format, it's
underlined in red with a hint.

**Step 2: Identity evidence.** Drag in or **Browse** for:
- **Identity document**: a photo of the ID card (JPEG/PNG/WEBP, up to 8 MB)
- **Selfie**: a front-facing photo (up to 8 MB)
- **Video (optional)**: a short clip (MP4/WEBM/MOV, up to 40 MB)

You need at least one file to continue.

**Step 3: Device.** A device ID and an IP address. These are pretend values, used to spot when many
applications come from the same phone or network.

**Step 4: Verification.** Check the summary and press **Start verification**. You'll see each check
("agent") run live and tick off as it finishes. Some checks may say **skipped**. That's normal: the
system skips work it doesn't need, for example the fraud-network check when nothing is shared with
other applicants.

When it's done, click **View explainable results**.

---

## 4. Read the results

The results page answers three questions:

1. **What's the verdict?** The decision badge and the **risk score** (0 = safe, 100 = very risky).
2. **Why?** A bar chart shows how much each check added to the score. Below it are the
   **findings**: plain-language reasons such as "name on card doesn't match the name entered" or
   "screen edges visible in selfie".
3. **What's missing?** Anything that couldn't be checked, for example "no video provided".

What the decisions mean:

| Decision | Meaning |
|---|---|
| **Approve** | Looks genuine, so the account can be opened |
| **Recapture** | The photo was too blurry or dark, so ask the person to take it again |
| **Live verification** | Something looks off, so ask the person to prove they're live on camera |
| **Human review** | A person needs to look at the evidence and decide |
| **Reject** | Strong signs of fraud |

The bar chart is a simple "how much each check contributed" view. It isn't a deep statistical
explanation (it's labelled *not SHAP*).

---

## 5. The live challenge (proving you're a real person)

If the result is **Live verification**, an **Adaptive liveness challenge** panel appears. It shows a
random list of actions, such as *turn left, turn right, blink*, and a countdown timer.

- **To do it for real:** click **Enable camera**, then **Start live challenge**, and follow the
  instructions on screen. The server checks your head movements and makes sure the face matches the
  selfie.
- **For a quick demo:** click **Simulate pass** or **Simulate fail**. A simulated result is never
  trusted on its own, so the case always goes to a human reviewer afterwards.
- If the timer runs out, click **Issue a new challenge**.

---

## 6. Work through the reviewer queue

Open **Reviewer queue**. It's a table of every application.

- **Filter tabs:** All, High risk, Pending review, Recapture requested, Approved, Rejected.
- **Search:** type a name or session ID.
- **Source:** show only *Live sessions* (ones you created) or *Synthetic* (the pre-loaded test data).
- **Sort:** click the **Applicant**, **Risk score** or **Submitted** column headers.

Click any row to open the **investigation** page.

### The investigation page

Everything about one case, side by side:

- **Selfie next to the ID photo**, so you can compare the faces yourself.
- **ID card next to its "ELA heatmap"**: a picture that highlights areas of the card that may have been
  edited. Bright patches over a name or number are suspicious.
- **Applicant details**: name, date of birth, document, phone, email, device and IP.
- **Risk score breakdown** and the **audit log**: who did what, and when.

Small badges next to each signal tell you where it came from: **Model** (a trained AI model),
**Heuristic** (an image-analysis rule of thumb) or **Rule** (a fixed business rule).

### Making a decision

Use the action buttons: **Approve**, **Request recapture**, **Live verification**, **Send to review**
or **Reject**.

- A box opens for you to confirm. If you're **going against the system's suggestion** (for example
  approving something it flagged), you **must write a reason** of at least 10 characters.
- Approving a case the system wanted to **reject** needs a **senior reviewer**.
- Every decision is saved in the audit log with your name and the time.

### Download a report

Click **PDF report** for a printable summary, or **JSON** for the raw data.

---

## 7. Explore the fraud network

Open **Fraud network**. Each dot is an applicant, a phone, a device or an IP address. Lines connect
things that belong together.

- Honest applicants usually sit alone.
- **Fraud rings show up as tight clusters**: many applicants connected to the same device or phone.
  Risky clusters are shown in red.
- Click a dot to see its details, then **Open investigation** to jump to that case.

If a ring is discovered later, people in it who were already approved are **automatically sent back
for review**. Their investigation page shows a "Retroactively escalated" banner.

---

## 8. Check how well it works

- **Model performance:** accuracy, how many frauds were caught, how many honest people were wrongly
  flagged, a confusion matrix and a score for each check.
- **Agents & capabilities:** the list of checks, with what each one is (model, heuristic or rule) and
  what is **not** available, such as a real government ID lookup.

These numbers come from synthetic test data, so they don't show how the system would perform in the
real world.

---

## Quick troubleshooting

| Problem | Fix |
|---|---|
| Sign-in fails | Make sure the backend is running, and paste only the token part from `backend/.env` |
| Pages load but show errors | The backend (port 8000) isn't running. Start it with `python -m uvicorn app.main:app --port 8000` from the `backend` folder |
| No demo scenarios listed | Run `python scripts/generate_demo_cases.py` |
| "OCR unavailable" on *Agents & capabilities* | Tesseract isn't on your PATH. Open a new terminal and restart the backend |
| Camera won't start | Allow camera access in the browser, or use **Simulate pass** |
