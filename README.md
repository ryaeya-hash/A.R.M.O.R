# A.R.M.O.R — AI Railway Monitoring and Offence Recognition

**Smart suburban rail ticketing, live GPS journey compliance, and privacy-first CCTV AI monitoring with human-in-the-loop review.**

---

## Problem Statement

Suburban railway networks face chronic fare evasion, unauthorised coach entry (first-class and Divyangjan coaches), and littering inside coaches and stations. Manual ticket checking cannot scale to crowded peak-hour trains, while naive automated cameras risk false accusations on blurry or crowded CCTV footage.

**A.R.M.O.R** combines digital passenger identity, active ticket & GPS verification, and conservative CCTV computer vision so clear offences are documented with video evidence and **uncertain cases always go to a human Ticket Collector (TC) for review**.

---

## Features

- **Passenger Portal (`web/`)**:
  - Registration with live face-photo quality check (blur, brightness, centring, single face) and email OTP verification.
  - Suburban line search (Harbour, Central, Western, Trans-Harbour), single-leg and one-interchange through-ticket booking, and monthly/quarterly/half-yearly rail passes (with concession document upload).
  - Downloadable PDF tickets with QR codes and optional GPS-assisted live trip tracking (`gate_logs`).
  - Challan dashboard with evidence clip playback, demo payment, late-fee tracking, and 30-day complaint/dispute submission.
- **Staff Counter Desk**:
  - Register passengers at station counters, issue printed/online tickets and passes, review concession documents, and record staff audit logs.
- **Automated Challan & GPS Engine**:
  - Background check flags GPS sharing gaps during active consented journeys.
  - Separate `armor_violations` database isolates sensitive CCTV clips and violation records from the main ticketing database.
  - **Auto-challan rule**: A challan is issued automatically only when the passenger is identified AND (`detected_by != "cctv"` OR `confidence >= 0.85`). Anything uncertain goes to `needs_review`.
- **CCTV AI Pipeline (`ai/`)**:
  - **Person Detection & Tracking**: YOLO11n + ByteTrack assigns persistent track IDs across frames.
  - **Face Verification**: InsightFace (`buffalo_l` ArcFace) embeds registered passenger photos (`ai/enroll.py`), narrows candidates via active `tickets` and `gate_logs` when available, and scores the **best 3–5 sharp, frontal frames** per track. Unknown or low-confidence faces are never guessed—they go to TC review.
  - **Littering Detection**: Fine-tuned YOLO11n litter detector paired with a sliding-window spatial rule (`ai/litter_rule.py`) that detects a litter object separating from a tracked person's hand/body area and landing on the floor.
- **Admin & TC Review Desk**:
  - **Admin**: Camera wall, private evidence archive, and complaint resolution.
  - **TC**: Unresolved CCTV follow-up queue (sees only individual incident clips needing verification).

---

## Architecture

```mermaid
flowchart LR
    P["Passenger / Staff Web App (React + Vite)"] -->|REST API + JWT| API["FastAPI Backend (backend/)"]
    API --> DB[("PostgreSQL: armor")]
    API --> VDB[("PostgreSQL: armor_violations")]
    AI["CCTV AI Pipeline (ai/: YOLO11n + ByteTrack + ArcFace)"] -->|"POST /internal/violations (X-API-Key + MP4 clip)"| API
    AI -->|Reads enrolled photos / tickets| DB
    API -->|Unresolved clip alerts| TC["TC / Admin Review Desk"]
```

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.11, FastAPI, SQLAlchemy, PostgreSQL, Pydantic Settings, Argon2, Python-JOSE (JWT), ReportLab |
| **Web Frontend** | React 18, Vite 6, Tailwind CSS 4, React Router, Leaflet (`react-leaflet`), `qrcode.react` |
| **AI / Computer Vision** | Ultralytics YOLO11n, ByteTrack, InsightFace (`buffalo_l` ArcFace), ONNX Runtime, OpenCV |
| **Mobile** | Placeholder folder (`mobile/`) — planned for future work |

---

## Screenshots

*UI screenshots (Passenger Live Trip map, Challan & Evidence Clip view, TC CCTV Follow-up queue, and Staff Counter desk) will be added soon.*

---

## Windows Setup (Step-by-Step)

> Run these commands in **Git Bash** (or VS Code's Git Bash terminal).

### 1. Prerequisites
- Python 3.11
- Node.js (18+) & npm
- PostgreSQL (15+ / 16+)

### 2. Create PostgreSQL Databases
Open **SQL Shell (`psql`)** and run:
```sql
CREATE USER armor WITH PASSWORD 'armor';
CREATE DATABASE armor OWNER armor;
CREATE DATABASE armor_violations OWNER armor;
```

### 3. Configure Environment Variables
Copy `backend/.env.example` to `backend/.env` and replace every placeholder with your own local values (never commit `.env`!):
```bash
cp backend/.env.example backend/.env
```
Ensure `web/.env` points to your local backend:
```env
VITE_API_URL=http://localhost:8000
```

### 4. Start the Backend (`http://127.0.0.1:8000`)
```bash
cd ~/armor/backend
python -m venv venv
source venv/Scripts/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```
On startup, the backend automatically creates tables, runs PostgreSQL column migrations, and seeds sample suburban trains and stops.

Create an Admin, Counter Staff, and TC account (staff cannot self-register):
```bash
cd ~/armor/backend
source venv/Scripts/activate
python seed_demo_accounts.py
```
*(Or create individual accounts with `python create_staff.py create "Name" email@example.com 9876543211 admin`.)*

### 5. Start the Web Frontend (`http://localhost:5173`)
Open a second Git Bash tab:
```bash
cd ~/armor/web
npm install
npm run dev
```
Open **http://localhost:5173** in your browser.

### 6. Set Up the AI Pipeline
In Git Bash (using the backend virtual environment):
```bash
cd ~/armor
source backend/venv/Scripts/activate
pip uninstall -y opencv-python-headless
pip install -r ai/requirements.txt
```

#### Model Weights (Not Stored in Git)
Large model weights are kept out of git in `ai/models/`:
- **Face recognition (`buffalo_l`)**: Automatically downloaded into `ai/models/insightface/` on first run of `ai/enroll.py`.
- **Person detector (`yolo11n.pt`)**: Provided by Ultralytics (`backend/yolo11n.pt`).
- **Litter detector (`ai/models/litter_yolo11n.pt`)**: Teammates can either download the trained weights from the team's shared Drive/Release link *(add link here)* or rebuild locally in ~25 minutes on CPU:
  ```bash
  python ai/prepare_litter_data.py --max-images 500
  python ai/train_litter.py --epochs 12 --imgsz 416 --batch 16
  ```

---

## Environment Variables Explained (`backend/.env`)

| Variable | Purpose | Example Placeholder |
|---|---|---|
| `DATABASE_URL` | Main PostgreSQL connection string | `postgresql+psycopg2://armor:your-db-password@localhost:5432/armor` |
| `VIOLATIONS_DATABASE_URL` | Separate DB for clips & violation records (optional; falls back to main DB if empty) | `postgresql+psycopg2://armor:your-db-password@localhost:5432/armor_violations` |
| `SECRET_KEY` | Secret key used to sign JWT login tokens | `replace-with-a-long-random-secret` |
| `INTERNAL_API_KEY` | Shared secret header (`X-API-Key`) for AI & GPS modules calling `POST /internal/violations` | `replace-with-a-long-random-key` |
| `SMTP_HOST` / `SMTP_PORT` | SMTP server for OTP & notification emails | `smtp.gmail.com` / `465` |
| `SMTP_USER` / `SMTP_PASSWORD` | Email login & app password (leave empty for dev mode: prints OTP in backend terminal) | `""` |

---

## Running the Demo

1. **Enroll registered passenger photos into ArcFace embeddings**:
   ```bash
   cd ~/armor
   source backend/venv/Scripts/activate
   python ai/enroll.py
   ```
2. **Run a dry-run CCTV scan (no database alerts sent)**:
   ```bash
   python ai/cctv_demo.py --video path/to/clip.mp4 --train HSD0800 --no-report
   ```
3. **Run the Phase 1 pipeline diagnostic on one clip**:
   ```bash
   python ai/debug_pipeline.py --video path/to/clip.mp4
   ```
4. **Generate a privacy-safe synthetic demo clip & portrait (no real faces/clips needed)**:
   ```bash
   python ai/create_synthetic_demo.py
   python ai/cctv_demo.py --manifest ai/demo_synthetic/synthetic_manifest.json --no-report
   ```
5. **Create a sample challan / late-fee demo via CLI**:
   ```bash
   cd ~/armor/backend
   python demo_violation.py passenger@example.com --days-old 25
   ```

> More details: [Architecture & AI Pipeline](docs/architecture.md) · [AI Evaluation Report](docs/ai-evaluation.md) · [Security Policy](SECURITY.md)

---

## API Overview

| Group | Key Endpoints |
|---|---|
| **Auth & Profile** | `POST /auth/photo-check`, `POST /auth/register`, `POST /auth/verify-otp`, `POST /auth/login`, `GET /auth/me`, `GET/PATCH /profile`, `POST /profile/photo` |
| **Trains & Tickets** | `GET /local/lines`, `GET /local/stations`, `GET /local/search`, `GET /local/through-search`, `POST /tickets`, `GET /tickets/me`, `GET /tickets/{id}/pdf`, `POST /gps/ping` |
| **Rail Passes** | `POST /passes`, `GET /passes/me`, `POST /staff/passes`, `GET /staff/passes/pending`, `POST /staff/passes/{id}/review` |
| **Challans & Alerts** | `GET /challans`, `GET /challans/{id}/clip`, `POST /challans/{id}/pay`, `POST /challans/{id}/dispute`, `GET /notifications` |
| **Staff & Review** | `POST /staff/passengers`, `POST /staff/tickets`, `GET /review/cctv-alerts`, `GET /review/tc-cctv-followups`, `POST /review/tc-cctv-followups/{id}/resolve`, `POST /review/challans/{id}/decision` |
| **Internal AI/GPS** | `POST /internal/violations` (requires `X-API-Key`), `POST /internal/gps-check` |

---

## How the AI Pipeline Works (In Simple Terms)

1. **Find & Track People**: `YOLO11n` finds people in each video frame and `ByteTrack` gives each person a consistent ID (`Track 1`, `Track 2`, ...).
2. **Verify Faces Safely**: Inside each person's upper body box, `InsightFace (buffalo_l)` detects the face and scores sharpness, pixel size, and how straight-on the face is looking. Only the **best 3–5 sharp frontal frames** are averaged into a 512-number ArcFace embedding and compared—first against passengers holding active `tickets`/`gate_logs` on that train, then against the enrolled pool. If the face is covered, blurry, or below threshold (`0.45`), the AI **does not guess** and sends the clip to TC review.
3. **Detect Littering**: Our fine-tuned YOLO11n litter model spots trash objects, and `ai/litter_rule.py` checks across a 3-second sliding window whether an object started near a person's hand/body, separated from them, and landed on the floor.

---

## Measured Accuracy (Honest Held-Out Evaluation)

### Face Verification (`ai/evaluate_faces.py` — InsightFace ArcFace, threshold `0.45`)
Evaluated on `7` local demo clips (`3` positive teammate clips + `4` covered/public CCTV clips, `35` tracked faces total):
- **True Match Rate**: **`2/3` (`66.7%`)** — clear clips matched at `0.710` and `0.777` cosine similarity (`5/5` frame votes); `1/3` (`33.3%`) with blurry/similar registration photos (`0.402–0.428`) safely routed to `needs_review` instead of misidentifying.
- **False Match Rate**: **`0/35` (`0.0%`)** across all covered clips and unknown public passengers (`max` unknown score in coach CCTV: `0.221`).
- *Note*: Current positive sample size is small (`3` clips from `3` people); expanding the teammate test set across more lighting and distances is recommended.

### Litter Detection (`ai/train_litter.py` — YOLO11n fine-tuned on TACO `CC BY 4.0`)
Dataset: `500` TACO images split `70/20/10` (`350` train / `100` val / `50` test) with **0 cross-split near-duplicates** (`dHash <= 6`). Trained `12` epochs at `imgsz=416` (`25.3 min` on Intel i5 CPU).
Evaluated **only on the held-out `test` split (`50` images, `108` litter instances)**:
- **Precision**: `0.5981` (`59.8%`) | **Recall**: `0.4352` (`43.5%`) | **mAP@0.50**: `0.4395` | **mAP@0.50:95**: `0.2833`
- **Confusion Matrix at `conf=0.25`** (`P=0.5361`, `R=0.4815`, `mAP@0.50=0.3941`): `52` True Positives, `45` False Positives, `56` False Negatives.
- **Temporal Rule Smoke Test (`ai/litter_rule.py`)**: Fired `1` confirmed `LitterEvent` on positive clip `detetected_thrwoing1.mp4` (`Track 1`) and `0` events on covered negative clip `not_detetced_throwing1.mp4`.

---

## Privacy & Safety Design

- **Consent & Quality Control**: GPS tracking (`consent_gps`) is opt-in per ticket; face photos are enrolled locally (`ai/models/passenger_embeddings.npy`) and never sent to external cloud APIs.
- **No Automated Fines for Unknowns**: Low-confidence, occluded, or unmatched faces never trigger automatic challans—they go to `needs_review` with a short evidence clip for a human TC.
- **Right to Appeal & Retention**: Passengers can view their evidence clip and file a complaint within 30 days (pausing late fees while disputed). Expired tickets and GPS logs are automatically purged after `ticket_retention_days`.
- **Data Hygiene**: Passenger photos (`uploads/`), evidence clips (`evidence/`), sample videos (`*.mp4`), embeddings (`*.npy`), and `.env` secrets are kept out of git.

---

## Known Limitations

- **Sample Timetable & Fares**: Train schedules and fares are prototype sample data (`backend/app/locals_data.py`), not official Indian Railways / CR / WR rosters.
- **Demo Payments & Alerts**: Ticket/challan payments are simulated; TCs receive in-app notifications (no live SMS/voice-call gateway configured).
- **Browser GPS Scope**: Live GPS pings run only while the passenger web tab is open with location permission granted.
- **Offline Video Prototype**: CCTV analysis runs on saved MP4 clips rather than live RTSP camera streams.
- **Litter Domain Gap**: The litter detector was trained on TACO outdoor/general waste (`CC BY 4.0`); adding labelled frames from coach interiors will improve in-coach recall.
- **Mobile App**: `mobile/` is currently empty (placeholder for future React Native/Flutter client).
- **Coach Roster & Ladies Coach Rules**: The database has no `coaches` table or passenger `gender` field, so coach-number rosters and Ladies-coach enforcement are marked as **future work** (`first`-class and `divyangjan` checks work via `--coach-type` + `Ticket.travel_class` / `User.divyangjan_status`).

---

## Team & Dataset Attribution

- **Team**: Alreya Fernandes, Abigail Soj, Lena Sojan, Angela Fernandes, Akshaya Gullipilli
- **Dataset Attribution**: Litter detection uses the **TACO (Trash Annotations in Context)** dataset (Proença & Simões, 2020, `arXiv:2003.06975`), licensed under **CC BY 4.0**.

---

## Licence

Released under the [MIT License](LICENSE).
