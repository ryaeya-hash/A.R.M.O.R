# A.R.M.O.R AI Evaluation Report

All numbers below were measured directly during development on the `ai-fix` branch using real held-out test sets and recorded sample clips. No synthetic or estimated metrics are reported.

---

## 1. Phase 1 Baseline Diagnosis (`ai/debug_pipeline.py`)

Running the original OpenCV YuNet + SFace pipeline (`threshold = 0.363`, no frame quality filtering):
- **Close-up demo clip (`detetected_thrwoing1.mp4`, 93 frames, `1024x576`)**:
  - Track 1 matched registration photo at SFace `max=0.6980, median=0.6189`.
  - Generic `backend/yolo11n.pt` had `80` COCO classes and **0 litter classes**.
- **Coach CCTV clip (`Camera_door1.mp4`, 272 frames, `442x662`)**:
  - ByteTrack produced `40` tracks; median face size was `36x46 px`.
  - **0 / 40 tracks passed** (`max` single-frame score `0.4046` with only `1/69` hits `>= 0.363`, `best5_avg = 0.1185`).
- **Enrolment audit (`6` DB passenger photos)**:
  - `4` produced embeddings (`id=3, 5, 6, 10`), though `2` were soft (`blur=29.3` and `39.9`).
  - `2` failed (`id=1` `367x313` and `id=2` `375x415`: `0` faces detected even at relaxed threshold `0.5`).
  - `0` precomputed `.npy` embeddings existed; `HSD0800` had `0` active tickets/`gate_logs`.

---

## 2. Phase 2 Face Verification (`ai/enroll.py` & `ai/evaluate_faces.py`)

**Model**: Pretrained InsightFace `buffalo_l` (SCRFD detector + 512-d ArcFace ResNet50 `w600k_r50.onnx`), selecting the best 3–5 sharp frontal frames per track (`ambiguity_margin = 0.05`).

### Enrolment (`python ai/enroll.py`)
- **Enrolled**: `4 / 6` passengers (`det=0.80–0.85`, `frontal=0.82–0.96`, `blur=35.4–161.0`).
- **Skipped**: `2 / 6` (`id=1`, `id=2` — no face detected).
- **Enrolled pair check**: Two enrolled photos (`blur=35.4` and `46.9`) showed `0.692` pairwise cosine similarity (all other pairs `-0.038` to `0.151`).

### Threshold Sweep (`7` clips, `35` tracked faces total)
Clips: `3` positive teammate clips + `3` covered/uncertain clips + `1` coach CCTV clip (`Camera_door1.mp4`, unknown public passengers).

| Cosine Threshold | True Match Rate (clips) | False Match Rate (tracks) | Positive → `needs_review` |
|---:|---:|---:|---:|
| `0.20` | `2/3` (`66.7%`) | `0/35` (`0.0%`) | `1/3` (`33.3%`) |
| `0.25` | `2/3` (`66.7%`) | `0/35` (`0.0%`) | `1/3` (`33.3%`) |
| `0.30` | `2/3` (`66.7%`) | `0/35` (`0.0%`) | `1/3` (`33.3%`) |
| `0.35` | `2/3` (`66.7%`) | `0/35` (`0.0%`) | `1/3` (`33.3%`) |
| `0.40` | `2/3` (`66.7%`) | `0/35` (`0.0%`) | `1/3` (`33.3%`) |
| **`0.45` (Chosen)** | **`2/3` (`66.7%`)** | **`0/35` (`0.0%`)** | **`1/3` (`33.3%`)** |
| `0.50` | `2/3` (`66.7%`) | `0/35` (`0.0%`) | `1/3` (`33.3%`) |
| `0.55` | `2/3` (`66.7%`) | `0/35` (`0.0%`) | `1/3` (`33.3%`) |

- **Clear positive matches**: `0.710` (`5/5` votes) and `0.777` (`5/5` votes).
- **Ambiguous blurry clip**: `0.402–0.428` (`1/5` votes) — safely routed to `needs_review`.
- **All unknown/covered tracks**: `<= 0.221` across `35` tracks (`0` false positives).
- **Chosen threshold**: **`0.45`** (with `>= 0.55` mapped to `>= 0.85` calibrated confidence for high-confidence actions).

---

## 3. Phase 3 Litter Detection (`ai/prepare_litter_data.py` & `ai/train_litter.py`)

**Dataset**: TACO (Trash Annotations in Context, **CC BY 4.0**), `500` images collapsed to single class `0: litter`, clustered by 64-bit `dHash` (`<= 6` Hamming distance) into `497` clusters.
- **Train**: `350` images (`70.0%`), `1,102` boxes
- **Val**: `100` images (`20.0%`), `300` boxes
- **Test (held-out)**: `50` images (`10.0%`), `108` boxes
- **Cross-split near-duplicates (`dHash <= 6`)**: **`0`**

**Training setup**: `yolo11n.pt`, `12` epochs, `imgsz=416`, `batch=16` on Intel i5-1334U CPU (`25.3 minutes`).

### Held-Out Test Set Metrics (`split='test'`, `50` images, `108` litter objects)
- **Standard Ultralytics validation**:
  - **Precision**: `0.5981` (`59.8%`)
  - **Recall**: `0.4352` (`43.5%`)
  - **mAP@0.50**: `0.4395` (`44.0%`)
  - **mAP@0.50:95**: `0.2833` (`28.3%`)
- **At deployment threshold `conf=0.25`**:
  - **Precision**: `0.5361` | **Recall**: `0.4815` | **mAP@0.50**: `0.3941` | **mAP@0.50:95**: `0.260`
  - **Confusion Matrix**: `52` True Positives, `45` False Positives (background predicted as litter), `56` False Negatives (missed litter).

### Temporal Separation/Floor Rule Smoke Test (`ai/litter_rule.py`)
- `detetected_thrwoing1.mp4` (`93` frames): detected `70` litter boxes, fired **`1` `LitterEvent`** linked to `Track 1` (`start_frame=1`, `separation_frame=2`, `floor_frame=4`, `confidence=0.333`).
- `not_detetced_throwing1.mp4` (`165` frames): detected `146` litter boxes, fired **`0` `LitterEvent`s** (no false trigger on static/unthrown objects).

---

## 4. Phase 4 Rules & Backend Integration (`ai/test_phase4.py`)

- `8/8` rule unit tests passed (high-confidence ticketless, unmatched `needs_review`, active `Ticket` & `RailPass` clearance, `first`-class mismatch, `divyangjan` TC check, littering + unmatched safety, confidence calibration).
- `POST /internal/violations` integration verified (`401` on bad `X-API-Key`, `challan_issued` on `confidence=0.92`, `needs_review` on unmatched face).
- End-to-end dry run on `detetected_thrwoing1.mp4` (`--train HSD0800 --coach C1 --no-report`) matched `Track 1` (`conf=0.922`) and kept `Tracks 2–17` unmatched (`passenger_id=None, conf=None`).

---

## 5. Honest Limitations
1. **Small face test set**: Only `3` positive teammate clips were available locally; expanding to ~5 teammates across multiple distances and lighting conditions will tighten threshold calibration.
2. **TACO domain gap**: TACO contains outdoor/street/tabletop waste (`44.0%` test mAP50); adding 40–60 labelled frames from inside train coaches into `ai/datasets/custom_litter/` and re-running `ai/train_litter.py` will improve coach recall.
3. **Coach roster & Ladies coach**: Database has no `coaches` table or `gender` column, so coach-number rosters and Ladies-coach rules remain future work.
