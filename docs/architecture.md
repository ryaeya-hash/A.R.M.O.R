# A.R.M.O.R Architecture & AI Pipeline

## 1. System Architecture

```mermaid
flowchart LR
    U["Passenger / Counter Staff / TC (React + Vite)"] -->|"JWT + REST API"| API["FastAPI Backend (backend/app/main.py)"]
    API --> MAINDB[("PostgreSQL: armor (users, tickets, passes, gate_logs, challans)")]
    API --> VDB[("PostgreSQL: armor_violations (violation_records)")]
    GPS["GPS Sharing Gap Job (backend/app/gps_check.py)"] -->|"Flagged gaps"| VDB
    AI["CCTV AI Pipeline (ai/cctv_demo.py)"] -->|"Read enrolled photos & tickets"| MAINDB
    AI -->|"POST /internal/violations (X-API-Key + MP4 clip)"| API
    API -->|"Unresolved cases (status = needs_review)"| TC["TC Follow-up Queue"]
```

### Database Separation
- **`armor` (Main DB)**: Users, suburban train timetables (`trains`, `train_stops`), `tickets`, `rail_passes`, `gate_logs`, `challans`, `complaints`, `notifications`, and `audit_logs`.
- **`armor_violations` (Violations DB)**: Stores `violation_records` and paths to saved evidence clips (`backend/evidence/clips/`), isolated from ticketing data via plain numeric IDs.

---

## 2. AI Pipeline Stages (`ai/`)

1. **Enrolment (`ai/enroll.py`)**:
   - Reads registered passenger photos from PostgreSQL (`users.photo_path`).
   - Detects faces with InsightFace (`buffalo_l` SCRFD), skips missing/unreadable/blurry/multi-face photos, and stores L2-normalized 512-d ArcFace embeddings locally in `ai/models/passenger_embeddings.npy` (git-ignored).
2. **Person Detection & Tracking (`ai/cctv_demo.py`)**:
   - `YOLO11n` detects people (`class=0`, `conf >= 0.35`), and `ByteTrack` assigns persistent track IDs across frames.
3. **Face Verification (`ai/face_engine.py`)**:
   - Crops the upper head/torso region of each tracked person and upscales small crops.
   - Scores every detected face by pixel size, Laplacian sharpness, detection confidence, and 5-landmark frontalness.
   - Collects the **best 3–5 sharp frontal frames** per track, averages the embeddings, and compares against active ticket/`gate_logs` holders on that train first.
   - Rejects weak (`< 0.45`), inconsistent, or ambiguous (`top1 - top2 < 0.05`) matches to `needs_review`.
4. **Littering Detection (`ai/models/litter_yolo11n.pt` + `ai/litter_rule.py`)**:
   - Fine-tuned `YOLO11n` (`0: litter`) detects litter objects per frame.
   - `LitteringDetector` tracks each litter box across a 3.0-second sliding window and triggers a `LitterEvent` only when an object starts near a tracked person's hand/body zone, separates downward, and lands in the floor zone.
5. **Violation Decision & Auto-Challan Rule (`ai/violation_rules.py` + `backend/app/challan_logic.py`)**:
   - **Auto-challan (`status = challan_issued`)**: Only when `passenger` is identified AND (`detected_by != "cctv"` OR `confidence >= 0.85`).
   - **Human review (`status = needs_review`)**: Any unmatched, occluded, moderate-confidence, or Divyangjan-eligibility case goes to a TC with an 8-second MP4 evidence clip.
   - **Coach rules**: `first`-class (`Ticket.travel_class` / `RailPass.travel_class`) and `divyangjan` (`User.divyangjan_status`) are supported when camera `--coach-type` is set. Specific coach-number rosters and Ladies-coach enforcement are future work.
