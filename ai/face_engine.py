"""Shared InsightFace (ArcFace) face detection, quality scoring, and matching utilities.

Uses pretrained InsightFace `buffalo_l` models (SCRFD face detector + ArcFace
ResNet50 recognition) stored locally in `ai/models/insightface/`. No training
from scratch is needed; matching uses cosine similarity on L2-normalized 512-d
embeddings.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np
from insightface.app import FaceAnalysis


ROOT = Path(__file__).resolve().parents[1]
AI_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
MODEL_DIR = AI_DIR / "models"
INSIGHTFACE_ROOT = MODEL_DIR / "insightface"
EMBEDDINGS_NPY = MODEL_DIR / "passenger_embeddings.npy"
EMBEDDINGS_META = MODEL_DIR / "passenger_embeddings.json"

# Default cosine threshold; chosen from ai/evaluate_faces.py sweep
# (impostors <= 0.221, ambiguous blurry pair <= 0.428, genuine clear >= 0.710)
DEFAULT_ARCFACE_THRESHOLD = 0.45
AMBIGUITY_MARGIN = 0.05


@dataclass
class EnrolledPassenger:
    passenger_id: int
    name: str
    email: str
    photo_path: str
    embedding: np.ndarray  # shape (512,), L2-normalized float32
    face_size: tuple[int, int]
    blur_score: float
    frontal_score: float


@dataclass
class FaceObservation:
    frame_idx: int
    embedding: np.ndarray  # shape (512,), L2-normalized float32
    det_score: float
    width: int
    height: int
    blur_score: float
    frontal_score: float
    quality_score: float
    bbox_in_frame: tuple[int, int, int, int]
    crop_bgr: np.ndarray | None = None


def create_face_analyzer(det_size: tuple[int, int] = (640, 640), det_thresh: float = 0.5) -> FaceAnalysis:
    """Load pretrained InsightFace buffalo_l (detection + ArcFace recognition only)."""
    INSIGHTFACE_ROOT.mkdir(parents=True, exist_ok=True)
    analyzer = FaceAnalysis(
        name="buffalo_l",
        root=str(INSIGHTFACE_ROOT),
        allowed_modules=["detection", "recognition"],
        providers=["CPUExecutionProvider"],
    )
    analyzer.prepare(ctx_id=-1, det_size=det_size, det_thresh=det_thresh)
    return analyzer


def compute_blur_score(bgr_crop: np.ndarray) -> float:
    if bgr_crop is None or bgr_crop.size == 0:
        return 0.0
    gray = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def compute_frontal_score(kps: np.ndarray | None) -> float:
    """Estimate frontalness in [0, 1] from 5 facial landmarks (left eye, right eye, nose, mouth corners)."""
    if kps is None or len(kps) < 3:
        return 0.5
    left_eye, right_eye, nose = kps[0], kps[1], kps[2]
    eye_vec = right_eye - left_eye
    eye_dist = float(np.linalg.norm(eye_vec))
    if eye_dist < 1e-3:
        return 0.0
    eye_mid_x = 0.5 * (left_eye[0] + right_eye[0])
    # Horizontal nose offset relative to inter-ocular distance (0 = centered)
    nose_offset = abs(float(nose[0]) - float(eye_mid_x)) / eye_dist
    # Roll tilt of eyes
    roll_ratio = abs(float(right_eye[1] - left_eye[1])) / eye_dist
    # Penalize severe side profile (nose outside eyes) or heavy roll
    score = 1.0 - min(1.0, 1.3 * nose_offset + 0.7 * roll_ratio)
    return float(max(0.0, min(1.0, score)))


def score_face_quality(det_score: float, width: int, height: int, blur_score: float, frontal_score: float) -> float:
    """Rank face observations for picking the best 3-5 frames per tracked person."""
    min_side = min(width, height)
    size_term = min(1.0, min_side / 90.0)
    blur_term = min(1.0, blur_score / 120.0)
    return float(
        0.35 * size_term
        + 0.25 * blur_term
        + 0.25 * frontal_score
        + 0.15 * float(det_score)
    )


def detect_faces_in_person_box(
    analyzer: FaceAnalysis,
    frame_bgr: np.ndarray,
    person_xyxy: tuple[int, int, int, int],
    frame_idx: int,
    min_face_px: int = 24,
    keep_crop: bool = False,
) -> list[FaceObservation]:
    """Run InsightFace inside the upper head/torso region of a tracked person box."""
    frame_h, frame_w = frame_bgr.shape[:2]
    x1, y1, x2, y2 = person_xyxy
    x1c, y1c = max(0, x1), max(0, y1)
    x2c, y2c = min(frame_w, x2), min(frame_h, y2)
    bw, bh = x2c - x1c, y2c - y1c
    if bw < 24 or bh < 24:
        return []

    # Focus on upper 65% of person box with slight side padding
    pad_x = int(bw * 0.08)
    cx1 = max(0, x1c - pad_x)
    cx2 = min(frame_w, x2c + pad_x)
    cy2 = min(frame_h, y1c + int(bh * 0.65))
    crop = frame_bgr[y1c:cy2, cx1:cx2]
    if crop.size == 0:
        return []

    ch, cw = crop.shape[:2]
    # Upscale small CCTV person crops so SCRFD can resolve 24-45px faces cleanly
    scale = 1.0
    if max(cw, ch) < 220:
        scale = min(3.0, 240.0 / max(1, max(cw, ch)))
        detect_img = cv2.resize(crop, (int(cw * scale), int(ch * scale)), interpolation=cv2.INTER_CUBIC)
    else:
        detect_img = crop

    faces = analyzer.get(detect_img)
    results: list[FaceObservation] = []
    for face in faces:
        if face.normed_embedding is None:
            continue
        fx1, fy1, fx2, fy2 = [float(v) / scale for v in face.bbox]
        fw = int(round(fx2 - fx1))
        fh = int(round(fy2 - fy1))
        if min(fw, fh) < min_face_px:
            continue

        # Original-frame face coordinates
        gx1 = max(0, int(round(cx1 + fx1)))
        gy1 = max(0, int(round(y1c + fy1)))
        gx2 = min(frame_w, int(round(cx1 + fx2)))
        gy2 = min(frame_h, int(round(y1c + fy2)))
        if gx2 <= gx1 or gy2 <= gy1:
            continue

        face_crop = frame_bgr[gy1:gy2, gx1:gx2]
        blur = compute_blur_score(face_crop)
        frontal = compute_frontal_score(getattr(face, "kps", None))
        det_score = float(getattr(face, "det_score", 0.0))
        qual = score_face_quality(det_score, fw, fh, blur, frontal)

        emb = np.asarray(face.normed_embedding, dtype=np.float32)
        norm = float(np.linalg.norm(emb))
        if norm <= 1e-6 or not np.isfinite(emb).all():
            continue
        emb = emb / norm

        results.append(
            FaceObservation(
                frame_idx=frame_idx,
                embedding=emb,
                det_score=det_score,
                width=fw,
                height=fh,
                blur_score=blur,
                frontal_score=frontal,
                quality_score=qual,
                bbox_in_frame=(gx1, gy1, gx2, gy2),
                crop_bgr=face_crop.copy() if keep_crop else None,
            )
        )
    return results


def load_enrolled_embeddings(
    npy_path: Path = EMBEDDINGS_NPY,
    meta_path: Path = EMBEDDINGS_META,
) -> list[EnrolledPassenger]:
    """Load precomputed passenger ArcFace embeddings created by ai/enroll.py."""
    if not npy_path.is_file() or not meta_path.is_file():
        raise FileNotFoundError(
            f"Enrolled embeddings not found ({npy_path.name}). Run 'python ai/enroll.py' first."
        )
    matrix = np.load(str(npy_path), allow_pickle=False)
    with meta_path.open("r", encoding="utf-8") as fh:
        meta = json.load(fh)
    records = meta.get("passengers", [])
    if len(records) != len(matrix):
        raise RuntimeError(
            f"Embeddings count mismatch: {len(matrix)} vectors vs {len(records)} metadata entries."
        )
    enrolled: list[EnrolledPassenger] = []
    for idx, rec in enumerate(records):
        emb = np.asarray(matrix[idx], dtype=np.float32)
        norm = float(np.linalg.norm(emb))
        if norm > 1e-6:
            emb = emb / norm
        enrolled.append(
            EnrolledPassenger(
                passenger_id=int(rec["passenger_id"]),
                name=rec["name"],
                email=rec["email"],
                photo_path=rec["photo_path"],
                embedding=emb,
                face_size=tuple(rec.get("face_size", [0, 0])),
                blur_score=float(rec.get("blur_score", 0.0)),
                frontal_score=float(rec.get("frontal_score", 0.0)),
            )
        )
    return enrolled


def get_train_candidate_ids(train_number: str, event_at: datetime) -> tuple[set[int], str]:
    """Return passenger IDs with an active paid ticket or recent gate_log on this train.

    Falls back cleanly if train is absent or no tickets/gate logs exist.
    """
    orig_cwd = os.getcwd()
    try:
        if str(BACKEND_DIR) not in sys.path:
            sys.path.insert(0, str(BACKEND_DIR))
        os.chdir(BACKEND_DIR)
        from app.database import SessionLocal
        from app.models import GateLog, Ticket, Train

        db = SessionLocal()
        try:
            train = db.query(Train).filter(Train.number == train_number).first()
            if not train:
                return set(), f"train '{train_number}' not found in DB"

            candidate_ids: set[int] = set()
            tickets = db.query(Ticket).filter(
                (Ticket.train_id == train.id) | (Ticket.second_train_id == train.id),
                Ticket.status == "active",
                Ticket.payment_status == "paid",
                Ticket.journey_date == event_at.date(),
            ).all()
            for t in tickets:
                if t.valid_from and event_at < t.valid_from:
                    continue
                if t.valid_until and event_at > t.valid_until:
                    continue
                candidate_ids.add(t.passenger_id)

            win_start = event_at - timedelta(hours=6)
            win_end = event_at + timedelta(hours=6)
            gate_rows = db.query(GateLog).filter(
                GateLog.train_id == train.id,
                GateLog.logged_at >= win_start,
                GateLog.logged_at <= win_end,
            ).all()
            for g in gate_rows:
                candidate_ids.add(g.passenger_id)

            if not candidate_ids:
                return set(), f"0 active tickets or gate_logs on train '{train_number}' for {event_at.date()}"
            return candidate_ids, f"{len(candidate_ids)} candidate(s) from tickets/gate_logs for train '{train_number}'"
        finally:
            db.close()
    finally:
        os.chdir(orig_cwd)


def match_track_observations(
    observations: list[FaceObservation],
    candidates: list[EnrolledPassenger],
    *,
    threshold: float = DEFAULT_ARCFACE_THRESHOLD,
    top_k_frames: int = 5,
    min_frames: int = 3,
    min_frontal: float = 0.35,
    min_blur: float = 20.0,
    ambiguity_margin: float = AMBIGUITY_MARGIN,
) -> dict:
    """Select the best 3-5 sharp frontal frames for a track, average embeddings, and decide conservatively.

    Never guesses on hidden/low-score/ambiguous faces: returns `matched=None` and `needs_review=True`.
    """
    if not candidates:
        return {
            "matched": None,
            "score": 0.0,
            "second_score": 0.0,
            "frames_used": 0,
            "votes": 0,
            "needs_review": True,
            "reason": "no_enrolled_candidates",
            "top3": [],
        }

    # Filter to usable frontal, non-severely-blurred observations first
    usable = [
        o for o in observations
        if o.frontal_score >= min_frontal and o.blur_score >= min_blur
    ]
    if len(usable) < min_frames:
        return {
            "matched": None,
            "score": 0.0,
            "second_score": 0.0,
            "frames_used": len(usable),
            "votes": 0,
            "needs_review": True,
            "reason": f"insufficient_usable_frames ({len(usable)} < {min_frames})",
            "top3": [],
        }

    # Collect the best 3 to 5 frames (largest, sharpest, most frontal)
    best_obs = sorted(usable, key=lambda o: o.quality_score, reverse=True)[:top_k_frames]

    # Average L2-normalized embeddings and re-normalize
    mean_emb = np.mean([o.embedding for o in best_obs], axis=0)
    norm = float(np.linalg.norm(mean_emb))
    if norm <= 1e-6:
        return {
            "matched": None,
            "score": 0.0,
            "second_score": 0.0,
            "frames_used": len(best_obs),
            "votes": 0,
            "needs_review": True,
            "reason": "zero_mean_embedding",
            "top3": [],
        }
    mean_emb = (mean_emb / norm).astype(np.float32)

    # Compare mean embedding + count per-frame votes
    scored = []
    for person in candidates:
        mean_sim = float(np.dot(mean_emb, person.embedding))
        frame_sims = [float(np.dot(o.embedding, person.embedding)) for o in best_obs]
        scored.append({
            "passenger": person,
            "mean_sim": mean_sim,
            "max_sim": max(frame_sims),
            "frame_sims": frame_sims,
        })
    scored.sort(key=lambda r: r["mean_sim"], reverse=True)

    # Count how many of the best_obs voted for the top-1 passenger
    top1 = scored[0]
    top2_score = scored[1]["mean_sim"] if len(scored) > 1 else -1.0
    votes = 0
    for o in best_obs:
        best_p = max(candidates, key=lambda p: float(np.dot(o.embedding, p.embedding)))
        if best_p.passenger_id == top1["passenger"].passenger_id:
            if float(np.dot(o.embedding, best_p.embedding)) >= threshold:
                votes += 1

    top3_summary = [
        {
            "passenger_id": r["passenger"].passenger_id,
            "name": r["passenger"].name,
            "mean_sim": round(r["mean_sim"], 4),
            "max_sim": round(r["max_sim"], 4),
        }
        for r in scored[:3]
    ]

    margin = top1["mean_sim"] - top2_score
    min_votes_needed = max(2, (len(best_obs) + 1) // 2)

    if top1["mean_sim"] < threshold:
        return {
            "matched": None,
            "score": top1["mean_sim"],
            "second_score": top2_score,
            "frames_used": len(best_obs),
            "votes": votes,
            "needs_review": True,
            "reason": f"below_threshold ({top1['mean_sim']:.3f} < {threshold:.3f})",
            "top3": top3_summary,
        }
    if votes < min_votes_needed:
        return {
            "matched": None,
            "score": top1["mean_sim"],
            "second_score": top2_score,
            "frames_used": len(best_obs),
            "votes": votes,
            "needs_review": True,
            "reason": f"inconsistent_frame_votes ({votes}/{len(best_obs)} < {min_votes_needed})",
            "top3": top3_summary,
        }
    if len(scored) > 1 and margin < ambiguity_margin:
        return {
            "matched": None,
            "score": top1["mean_sim"],
            "second_score": top2_score,
            "frames_used": len(best_obs),
            "votes": votes,
            "needs_review": True,
            "reason": f"ambiguous_top2_margin ({margin:.3f} < {ambiguity_margin:.3f})",
            "top3": top3_summary,
        }

    return {
        "matched": top1["passenger"],
        "score": top1["mean_sim"],
        "second_score": top2_score,
        "frames_used": len(best_obs),
        "votes": votes,
        "needs_review": False,
        "reason": "verified_match",
        "top3": top3_summary,
    }
