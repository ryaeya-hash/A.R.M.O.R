"""Phase 2 Face Identification Evaluation Script.

Runs the InsightFace ArcFace + best-5-frame matching pipeline on a labelled
manifest of video clips and sweeps cosine similarity thresholds to measure:
  - True Match Rate (genuine person correctly matched at clip level)
  - False Match Rate (wrong passenger matched on positive or negative clips)
  - Needs-Review Rate (low-confidence / hidden faces safely sent to review)

Usage:
  python ai/evaluate_faces.py
  python ai/evaluate_faces.py --manifest ai/eval_faces_manifest.json
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

from face_engine import (
    AI_DIR,
    BACKEND_DIR,
    ROOT,
    create_face_analyzer,
    detect_faces_in_person_box,
    load_enrolled_embeddings,
    match_track_observations,
)


DEFAULT_MANIFEST = AI_DIR / "eval_faces_manifest.example.json"


def find_yolo_weights(requested: str) -> Path:
    for p in (Path(requested), ROOT / requested, BACKEND_DIR / requested, AI_DIR / "models" / requested):
        if p.is_file():
            return p.resolve()
    return Path(requested)


def extract_track_observations(
    video_path: Path,
    yolo: YOLO,
    analyzer,
    person_conf: float = 0.35,
    max_frames: int = 0,
    frame_stride: int = 5,
    max_usable_per_track: int = 12,
):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {video_path}")
    track_obs = defaultdict(list)
    usable_counts = defaultdict(int)
    frame_idx = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame_idx += 1
            if max_frames and frame_idx > max_frames:
                break
            res = yolo.track(
                frame,
                persist=True,
                tracker="bytetrack.yaml",
                classes=[0],
                conf=person_conf,
                verbose=False,
            )[0]
            if frame_stride > 1 and (frame_idx - 1) % frame_stride != 0:
                continue
            boxes = res.boxes
            if boxes is None or boxes.id is None:
                continue
            for xyxy, tid in zip(boxes.xyxy.cpu().numpy(), boxes.id.cpu().numpy().astype(int)):
                tid = int(tid)
                if usable_counts[tid] >= max_usable_per_track:
                    continue
                x1, y1, x2, y2 = [int(v) for v in xyxy]
                if (x2 - x1) < 36 or (y2 - y1) < 56:
                    continue
                obs = detect_faces_in_person_box(analyzer, frame, (x1, y1, x2, y2), frame_idx)
                if obs:
                    track_obs[tid].extend(obs)
                    usable_counts[tid] += sum(
                        1 for o in obs if o.frontal_score >= 0.35 and o.blur_score >= 20.0
                    )
    finally:
        cap.release()
    return track_obs, frame_idx


def main():
    parser = argparse.ArgumentParser(description="Evaluate ArcFace face matching across thresholds.")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST), help="Labelled evaluation manifest JSON")
    parser.add_argument("--yolo", default="yolo11n.pt", help="YOLO person detector weights")
    parser.add_argument("--max-frames", type=int, default=0, help="Optional frame cap per clip")
    parser.add_argument("--stride", type=int, default=5, help="Run face recognition every Nth frame (tracking runs on every frame)")
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.is_absolute():
        manifest_path = (ROOT / manifest_path).resolve()
    with manifest_path.open("r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    enrolled = load_enrolled_embeddings()
    enrolled_by_email = {p.email.lower(): p for p in enrolled}
    print(f"Loaded {len(enrolled)} enrolled passenger embeddings.", flush=True)

    yolo = YOLO(str(find_yolo_weights(args.yolo)))
    analyzer = create_face_analyzer(det_size=(320, 320), det_thresh=0.5)

    clip_tracks = []
    for entry in manifest.get("clips", []):
        vpath = Path(entry["video"])
        if not vpath.is_absolute():
            vpath = (ROOT / vpath).resolve()
        expected = (entry.get("expected_email") or "").strip().lower()
        label = entry.get("label") or vpath.name
        if not vpath.is_file():
            print(f"[SKIP] Missing video: {vpath}", flush=True)
            continue
        # Reset ByteTrack state between videos by resetting predictor trackers
        if hasattr(yolo, "predictor") and yolo.predictor is not None:
            yolo.predictor.trackers = []
        track_obs, n_frames = extract_track_observations(
            vpath, yolo, analyzer, max_frames=args.max_frames, frame_stride=args.stride
        )
        clip_tracks.append({
            "label": label,
            "video": vpath.name,
            "expected_email": expected,
            "frames": n_frames,
            "track_obs": track_obs,
        })
        print(f"Processed {vpath.name} ({n_frames} frames, {len(track_obs)} track(s) with faces) | expected={expected or 'NONE'}", flush=True)

    thresholds = [0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55]
    print("\n" + "=" * 80)
    print("THRESHOLD SWEEP (Best 3-5 sharp frontal frames per track, ArcFace cosine)")
    print("=" * 80)
    print(f"{'Thresh':>6} | {'True Match Rate':>16} | {'False Match Rate (tracks)':>26} | {'Positive->Review':>16}")
    print("-" * 80)

    best_summary = None
    for thresh in thresholds:
        pos_clips = 0
        true_matches = 0
        pos_to_review = 0
        total_impostor_tracks = 0
        false_matches = 0

        for clip in clip_tracks:
            expected_email = clip["expected_email"]
            expected_user = enrolled_by_email.get(expected_email) if expected_email else None
            track_results = []
            for tid, obs in clip["track_obs"].items():
                res = match_track_observations(obs, enrolled, threshold=thresh)
                track_results.append((tid, res))

            if expected_email:
                pos_clips += 1
                matched_emails = [r["matched"].email.lower() for _, r in track_results if r["matched"] is not None]
                if expected_user and expected_email in matched_emails:
                    true_matches += 1
                elif not matched_emails:
                    pos_to_review += 1
                # Any track in a positive clip matching someone ELSE is a false match
                for _, r in track_results:
                    if r["matched"] is not None:
                        if not expected_user or r["matched"].email.lower() != expected_email:
                            false_matches += 1
                    total_impostor_tracks += 1
            else:
                # Negative / covered / unknown clip: any match is a false match
                for _, r in track_results:
                    total_impostor_tracks += 1
                    if r["matched"] is not None:
                        false_matches += 1

        tmr = (true_matches / pos_clips) if pos_clips else 0.0
        fmr = (false_matches / total_impostor_tracks) if total_impostor_tracks else 0.0
        rev_rate = (pos_to_review / pos_clips) if pos_clips else 0.0
        print(
            f"{thresh:6.2f} | {true_matches}/{pos_clips} ({tmr*100:5.1f}%)    | "
            f"{false_matches:2d}/{total_impostor_tracks:<3d} ({fmr*100:5.1f}%)            | "
            f"{pos_to_review}/{pos_clips} ({rev_rate*100:5.1f}%)"
        )
        # Prefer highest TMR with 0 false matches (and highest threshold among ties for safety)
        score_key = (tmr, -fmr, thresh)
        if best_summary is None or score_key > best_summary[0]:
            best_summary = (score_key, thresh, tmr, fmr)

    chosen = best_summary[1] if best_summary else 0.35
    print("\n" + "=" * 80)
    print(f"PER-CLIP DETAILS AT CHOSEN THRESHOLD = {chosen:.2f}")
    print("=" * 80)
    for clip in clip_tracks:
        print(f"\n[{clip['label']}] ({clip['video']}) | expected={clip['expected_email'] or 'NONE'}")
        if not clip["track_obs"]:
            print("  No tracks had detectable faces -> needs_review")
            continue
        for tid, obs in sorted(clip["track_obs"].items()):
            res = match_track_observations(obs, enrolled, threshold=chosen)
            m = res["matched"]
            who = f"{m.name} ({m.email})" if m else "NEEDS_REVIEW"
            top1 = res["top3"][0] if res["top3"] else None
            top1_txt = f"top1={top1['name']} ({top1['mean_sim']:.3f})" if top1 else "no usable frames"
            print(
                f"  Track {tid}: {who} | score={res['score']:.3f} | "
                f"frames_used={res['frames_used']}, votes={res['votes']} | reason={res['reason']} | {top1_txt}"
            )


if __name__ == "__main__":
    main()
