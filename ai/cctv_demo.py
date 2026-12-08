"""Offline CCTV pilot for saved coach videos.

Integrates:
  - Phase 2: YOLO11n + ByteTrack person tracking & InsightFace ArcFace matching
             against pre-enrolled passenger embeddings (`python ai/enroll.py`)
             with ticket/gate_log candidate priority and best-5-frame voting.
  - Phase 3: Trained YOLO11n litter detector (`ai/models/litter_yolo11n.pt`) +
             temporal separation/floor rule (`ai/litter_rule.py`).
  - Phase 4: Ticketless, wrong-coach (where DB supports travel_class /
             divyangjan_status), and littering reporting to POST /internal/violations
             using X-API-Key from environment / backend/.env.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
import requests
from ultralytics import YOLO

from face_engine import (
    AI_DIR,
    BACKEND_DIR,
    DEFAULT_ARCFACE_THRESHOLD,
    EnrolledPassenger,
    FaceObservation,
    ROOT,
    create_face_analyzer,
    detect_faces_in_person_box,
    get_train_candidate_ids,
    load_enrolled_embeddings,
    match_track_observations,
)
from litter_rule import LitterEvent, LitteringDetector
from violation_rules import (
    HIGH_CONF_ARCFACE,
    calibrate_face_confidence,
    evaluate_track_violations,
    find_valid_tickets_and_passes,
)


OUTPUT_DIR = AI_DIR / "output"
DEFAULT_LITTER_MODEL = AI_DIR / "models" / "litter_yolo11n.pt"


def open_database():
    """Load the project's settings from backend/.env and return DB sessions/models."""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    orig_cwd = os.getcwd()
    os.chdir(BACKEND_DIR)
    try:
        from app.config import settings
        from app.database import SessionLocal
        from app.models import Train, User
    except Exception as exc:
        raise RuntimeError("Could not load the A.R.M.O.R backend. Install backend requirements first.") from exc
    finally:
        os.chdir(orig_cwd)
    return SessionLocal, User, Train, settings


def find_yolo_weights(requested: str, launch_dir: Path) -> Path:
    for p in (Path(requested), launch_dir / requested, ROOT / requested, BACKEND_DIR / requested, AI_DIR / "models" / requested):
        if p.is_file():
            return p.resolve()
    return Path(requested)


def resolve_api_key(settings) -> str:
    key = (os.environ.get("INTERNAL_API_KEY") or getattr(settings, "internal_api_key", "") or "").strip()
    if not key:
        raise RuntimeError("INTERNAL_API_KEY is missing from environment and backend/.env.")
    return key


def post_review_candidate(
    args,
    api_key: str,
    clip_path: Path,
    *,
    violation_type: str,
    track_id: int,
    first_frame: int,
    fps: float,
    match_observations: int,
    top_similarity: float | None,
    passenger_id: int | None = None,
    ticket_id: int | None = None,
    description: str = "",
    event_at: datetime | None = None,
    confidence: float | None = None,
    match_reason: str = "",
    snapshot_path: Path | None = None,
):
    notes = (
        f"camera={args.camera}; coach_type={args.coach_type}; track_id={track_id}; "
        f"first_frame={first_frame}; fps={fps:.3f}; usable_face_observations={match_observations}; "
        f"arcface_cosine={top_similarity}; match_reason={match_reason or 'n/a'}; "
        f"evidence_image={snapshot_path.name if snapshot_path else 'none'}; "
        f"demo_outcome={getattr(args, 'demo_outcome', '') or 'none'}; "
        f"recording_timestamp_embedded=no"
    )
    fields = {
        "violation_type": violation_type,
        "detected_by": "cctv",
        "train_number": (args.train or "")[:20],
        "line": (args.line or "")[:20],
        "coach": (args.coach or "")[:10],
        "station": (args.station or "")[:80],
        "description": description or f"Unidentified person in camera {args.camera}, track {track_id}; TC review required.",
        "evidence_notes": notes,
        "occurred_at": (event_at or datetime.utcnow()).isoformat(timespec="seconds"),
    }
    if passenger_id is not None:
        fields["passenger_id"] = passenger_id
    if ticket_id is not None:
        fields["ticket_id"] = ticket_id
    if confidence is not None:
        fields["confidence"] = confidence
    with clip_path.open("rb") as video_file:
        response = requests.post(
            args.api.rstrip("/") + "/internal/violations",
            headers={"X-API-Key": api_key},
            data=fields,
            files={"clip": (clip_path.name, video_file, "video/mp4")},
            timeout=120,
        )
    response.raise_for_status()
    return response.json()


def write_evidence_clip(source: Path, output: Path, start_sec: float, seconds: float) -> bool:
    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        return False
    fps = capture.get(cv2.CAP_PROP_FPS) or 15.0
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    if width <= 0 or height <= 0 or frame_count <= 0:
        capture.release()
        return False
    start_frame = max(0, int(start_sec * fps))
    end_frame = min(frame_count, start_frame + max(1, int(seconds * fps)))
    capture.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
    writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    if not writer.isOpened():
        capture.release()
        return False
    written = 0
    while start_frame + written < end_frame:
        ok, frame = capture.read()
        if not ok:
            break
        writer.write(frame)
        written += 1
    writer.release()
    capture.release()
    return written > 0


def match_with_ticket_priority(
    observations: list[FaceObservation],
    all_people: list[EnrolledPassenger],
    ticket_candidates: list[EnrolledPassenger],
    threshold: float,
) -> dict:
    """Compare against train ticket/gate_log candidates first; fall back carefully if unmatched."""
    if ticket_candidates:
        res = match_track_observations(observations, ticket_candidates, threshold=threshold)
        if res["matched"] is not None:
            return res
        ticket_ids = {p.passenger_id for p in ticket_candidates}
        others = [p for p in all_people if p.passenger_id not in ticket_ids]
        if others:
            res_other = match_track_observations(observations, others, threshold=max(threshold, 0.50))
            if res_other["matched"] is not None:
                return res_other
        return res
    return match_track_observations(observations, all_people, threshold=threshold)


def process_video(args, yolo_model_path: Path, litter_model_path: Path | None, people: list[EnrolledPassenger], analyzer, api_key: str):
    source = Path(args.video).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Video not found: {source}")
    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        raise RuntimeError(f"OpenCV could not open this video: {source}")
    fps = capture.get(cv2.CAP_PROP_FPS)
    if not np.isfinite(fps) or fps <= 0:
        fps = 15.0
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if width <= 0 or height <= 0:
        capture.release()
        raise RuntimeError("Video has invalid dimensions.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    safe = "_".join(
        re.sub(r"[^A-Za-z0-9_-]+", "-", part).strip("-_")
        for part in (args.train, args.coach, args.camera, source.stem)
        if part
    )
    output_video = OUTPUT_DIR / f"annotated_{safe}.mp4"
    writer = cv2.VideoWriter(str(output_video), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    if not writer.isOpened():
        capture.release()
        raise RuntimeError("Could not create the annotated MP4. Check that OpenCV's video codec is available.")

    candidate_ids, cand_note = get_train_candidate_ids(args.train, args.event_at)
    ticket_candidates = [p for p in people if p.passenger_id in candidate_ids]
    print(f"Processing {source.name} as {args.line} / {args.train} / {args.coach} / {args.camera} ...", flush=True)
    print(f"  Candidate filter: {cand_note} (enrolled pool={len(people)}).", flush=True)

    yolo = YOLO(str(yolo_model_path))
    litter_yolo = YOLO(str(litter_model_path)) if litter_model_path and litter_model_path.is_file() else None
    litter_detector = LitteringDetector(fps=fps) if litter_yolo is not None else None
    if litter_yolo is not None:
        print(f"  Litter detector enabled: {litter_model_path.name} (conf >= {args.litter_conf})", flush=True)

    frame_index = 0
    tracks: dict[int, dict] = {}
    usable_counts: dict[int, int] = defaultdict(int)
    litter_events_by_track: dict[int, list[LitterEvent]] = defaultdict(list)

    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            frame_index += 1
            if args.max_frames and frame_index > args.max_frames:
                break

            result = yolo.track(
                frame,
                persist=True,
                tracker="bytetrack.yaml",
                classes=[0],
                conf=args.person_conf,
                verbose=False,
            )[0]

            boxes = result.boxes
            sample_faces_this_frame = args.face_stride <= 1 or ((frame_index - 1) % args.face_stride == 0)
            persons_in_frame: dict[int, tuple[int, int, int, int]] = {}

            if boxes is not None and boxes.id is not None:
                for xyxy, tid_raw in zip(boxes.xyxy.cpu().numpy(), boxes.id.cpu().numpy().astype(int)):
                    tid = int(tid_raw)
                    x1, y1, x2, y2 = [int(v) for v in xyxy]
                    persons_in_frame[tid] = (x1, y1, x2, y2)
                    info = tracks.setdefault(tid, {"first": frame_index, "last": frame_index, "obs": [], "best_frame_img": None})
                    info["last"] = frame_index

                    if sample_faces_this_frame and usable_counts[tid] < 15 and (x2 - x1) >= 36 and (y2 - y1) >= 56:
                        obs = detect_faces_in_person_box(analyzer, frame, (x1, y1, x2, y2), frame_index)
                        if obs:
                            info["obs"].extend(obs)
                            usable_counts[tid] += sum(
                                1 for o in obs if o.frontal_score >= 0.35 and o.blur_score >= 20.0
                            )
                            for o in obs:
                                fx1, fy1, fx2, fy2 = o.bbox_in_frame
                                cv2.rectangle(frame, (fx1, fy1), (fx2, fy2), (0, 220, 255), 1)
                            if info["best_frame_img"] is None:
                                info["best_frame_img"] = frame.copy()

                    cv2.rectangle(frame, (x1, y1), (x2, y2), (30, 180, 30), 2)
                    cv2.putText(
                        frame,
                        f"Track {tid}",
                        (x1, max(20, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (30, 180, 30),
                        2,
                        cv2.LINE_AA,
                    )

            if litter_yolo is not None and litter_detector is not None:
                lres = litter_yolo.predict(frame, imgsz=416, conf=args.litter_conf, verbose=False)[0]
                lits: list[tuple[tuple[int, int, int, int], float]] = []
                if lres.boxes is not None:
                    for lxy, lcf in zip(lres.boxes.xyxy.cpu().numpy(), lres.boxes.conf.cpu().numpy()):
                        lbox = tuple(int(v) for v in lxy)
                        lits.append((lbox, float(lcf)))
                        cv2.rectangle(frame, (lbox[0], lbox[1]), (lbox[2], lbox[3]), (0, 140, 255), 2)
                for ev in litter_detector.update(frame_index, height, persons_in_frame, lits):
                    litter_events_by_track[ev.person_track_id].append(ev)
                    cv2.putText(
                        frame,
                        f"LITTER T{ev.person_track_id}",
                        (ev.litter_bbox[0], max(25, ev.litter_bbox[1] - 10)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (0, 0, 255),
                        2,
                        cv2.LINE_AA,
                    )

            overlay = f"{args.line} | Train {args.train} | Coach {args.coach} ({args.coach_type}) | Camera {args.camera}"
            cv2.rectangle(frame, (0, 0), (width, 30), (10, 37, 69), -1)
            cv2.putText(frame, overlay[:110], (10, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
            writer.write(frame)
            if frame_index % max(1, int(fps * 2)) == 0:
                print(f"  {frame_index} frames processed", flush=True)
    finally:
        capture.release()
        writer.release()

    track_matches: dict[int, dict] = {
        tid: match_with_ticket_priority(
            info["obs"], people, ticket_candidates, threshold=args.face_threshold
        )
        for tid, info in tracks.items()
    }

    SessionLocal, User, Train, _ = open_database()
    db = SessionLocal()
    try:
        target_email = (getattr(args, "target_email", "") or "").strip().lower()
        demo_target = (
            db.query(User).filter(User.role == "passenger", User.email == target_email).first()
            if target_email
            else None
        )
        matched_ids = {m["matched"].passenger_id for m in track_matches.values() if m["matched"] is not None}
        if demo_target:
            matched_ids.add(demo_target.id)
        users = {u.id: u for u in db.query(User).filter(User.id.in_(matched_ids or [0])).all()}
        train = db.query(Train).filter(Train.number == args.train).first()
        tickets_by_passenger: dict[int, list] = {}
        passes_by_passenger: dict[int, list] = {}
        for uid in users:
            t_list, p_list = find_valid_tickets_and_passes(db, uid, train, args.event_at)
            tickets_by_passenger[uid] = t_list
            passes_by_passenger[uid] = p_list
    finally:
        db.close()

    duration = frame_index / fps
    alerts = []
    demo_outcome = getattr(args, "demo_outcome", "")
    demo_selected_track = None
    demo_identity = None
    demo_match_info = None

    if demo_outcome in ("positive_labeled", "uncertain") and tracks:
        target_candidates = [
            (tid, m)
            for tid, m in track_matches.items()
            if m["matched"] is not None and m["matched"].email.lower() == target_email
        ]
        if demo_outcome == "positive_labeled" and target_email and target_candidates:
            demo_selected_track, demo_match_info = max(
                target_candidates, key=lambda item: (item[1]["votes"], item[1]["score"])
            )
            demo_identity = users.get(demo_match_info["matched"].passenger_id)
        else:
            reliable = [(tid, m) for tid, m in track_matches.items() if m["matched"] is not None]
            if len(reliable) == 1 and demo_outcome == "uncertain":
                demo_selected_track, demo_match_info = reliable[0]
                demo_identity = users.get(demo_match_info["matched"].passenger_id)
            else:
                demo_selected_track = max(
                    tracks,
                    key=lambda tid: (len(tracks[tid]["obs"]), track_matches[tid]["score"]),
                )
                demo_match_info = track_matches[demo_selected_track]
                demo_identity = None

        if demo_outcome == "positive_labeled" and target_email:
            if demo_identity:
                print(
                    f"  Face verified: {demo_identity.name} matched registration photo "
                    f"(ArcFace {demo_match_info['score']:.3f}, votes={demo_match_info['votes']}/{demo_match_info['frames_used']})."
                )
            else:
                print(
                    f"  Face not verified for {target_email} "
                    f"(reason={demo_match_info['reason']}, top={demo_match_info['score']:.3f}); routing to TC."
                )

    for track_id, info in tracks.items():
        if demo_outcome in ("positive_labeled", "uncertain") and track_id != demo_selected_track:
            continue
        mres = track_matches[track_id]
        matched_user = users.get(mres["matched"].passenger_id) if mres["matched"] is not None else None
        best_similarity = round(float(mres["score"]), 4) if mres["frames_used"] > 0 else None
        track_litter = litter_events_by_track.get(track_id, [])

        if demo_outcome in ("positive_labeled", "uncertain"):
            matched_user = demo_identity
            if demo_outcome == "positive_labeled" and matched_user:
                calibrated = calibrate_face_confidence(
                    mres["score"], base_threshold=args.face_threshold, high_conf_arcface=HIGH_CONF_ARCFACE
                )
                conf_val = max(0.85, calibrated) if mres["score"] >= args.face_threshold else calibrated
                subject = getattr(args, "demo_subject", "")
                subject_phrase = f" showing the {subject}" if subject else ""
                track_violations = [{
                    "violation_type": "littering",
                    "passenger_id": matched_user.id,
                    "ticket_id": None,
                    "confidence": conf_val,
                    "description": (
                        f"FACE-VERIFIED: Littering shown in sample clip{subject_phrase}. "
                        f"Matched {matched_user.name} (ArcFace {best_similarity}, "
                        f"votes={mres['votes']}/{mres['frames_used']}; model_litter_events={len(track_litter)})."
                    ),
                }]
            else:
                track_violations = [{
                    "violation_type": "littering",
                    "passenger_id": None,
                    "ticket_id": None,
                    "confidence": None,
                    "description": (
                        "Littering demo clip requires TC follow-up. "
                        "The recorded event or passenger identity is uncertain; no challan was issued automatically."
                    ),
                }]
        else:
            uid = matched_user.id if matched_user else None
            track_violations = evaluate_track_violations(
                track_id=track_id,
                camera=args.camera,
                coach_type=args.coach_type,
                train_number=args.train,
                train_exists=train is not None,
                matched_user=matched_user,
                match_result=mres,
                active_tickets=tickets_by_passenger.get(uid, []) if uid else [],
                active_passes=passes_by_passenger.get(uid, []) if uid else [],
                litter_events=track_litter,
                face_threshold=args.face_threshold,
            )

        if matched_user and not track_violations:
            print(
                f"  Track {track_id}: verified passenger {matched_user.name} has valid ticket/pass "
                f"(ArcFace {best_similarity}, votes={mres['votes']}/{mres['frames_used']}) -> OK"
            )
            continue

        start = max(0.0, info["first"] / fps - 2.0)
        clip_path = OUTPUT_DIR / f"evidence_{safe}_track_{track_id}.mp4"
        if not write_evidence_clip(source, clip_path, start, min(8.0, max(4.0, duration - start))):
            print(f"  Track {track_id}: could not create evidence clip; skipped alert.")
            continue
        snap_path = None
        if info["best_frame_img"] is not None:
            snap_path = OUTPUT_DIR / f"evidence_{safe}_track_{track_id}.jpg"
            cv2.imwrite(str(snap_path), info["best_frame_img"])

        for v in track_violations:
            alerts.append({
                "track_id": track_id,
                "clip_path": clip_path,
                "snapshot_path": snap_path,
                "first_frame": info["first"],
                "observations": mres["frames_used"],
                "similarity": best_similarity,
                "match_reason": mres["reason"],
                **v,
            })

    if demo_outcome in ("positive_labeled", "uncertain") and not tracks:
        clip_path = OUTPUT_DIR / f"evidence_{safe}_track_unknown.mp4"
        if write_evidence_clip(source, clip_path, 0.0, max(1.0, duration)):
            alerts.append({
                "track_id": 0,
                "clip_path": clip_path,
                "snapshot_path": None,
                "first_frame": 1,
                "observations": 0,
                "similarity": None,
                "match_reason": "no_person_track",
                "violation_type": "littering",
                "passenger_id": None,
                "ticket_id": None,
                "confidence": None,
                "description": "Littering demo clip requires TC follow-up. No reliable person track/profile match was found.",
            })

    print(f"Annotated video: {output_video}")
    print(f"Detected/tracked {len(tracks)} person track(s); {len(alerts)} violation report(s) queued.")
    if not args.no_report:
        for alert in alerts:
            try:
                data = post_review_candidate(
                    args,
                    api_key,
                    alert["clip_path"],
                    violation_type=alert["violation_type"],
                    track_id=alert["track_id"],
                    first_frame=alert["first_frame"],
                    fps=fps,
                    match_observations=alert["observations"],
                    top_similarity=alert["similarity"],
                    passenger_id=alert["passenger_id"],
                    ticket_id=alert["ticket_id"],
                    description=alert["description"],
                    event_at=args.event_at,
                    confidence=alert["confidence"],
                    match_reason=alert["match_reason"],
                    snapshot_path=alert["snapshot_path"],
                )
                if data.get("status") == "challan_issued":
                    print(f"  Passenger challan created: {data.get('challan_code')} ({data.get('violation_code')}, {alert['violation_type']})")
                elif data.get("status") == "needs_review":
                    print(f"  TC follow-up notification created: {data.get('violation_code')} ({alert['violation_type']})")
                else:
                    print(f"  CCTV report saved: {data.get('violation_code')} ({data.get('status')})")
            except Exception as exc:
                print(f"  Could not send track {alert['track_id']} to the backend: {exc}")
                print("  Keep the evidence clip and retry after the backend is running.")
    else:
        for alert in alerts:
            print(
                f"  [DRY-RUN] track={alert['track_id']} type={alert['violation_type']} "
                f"passenger_id={alert['passenger_id']} conf={alert['confidence']} clip={alert['clip_path'].name}"
            )
        print("--no-report set: no alerts were sent to the backend.")


def main():
    parser = argparse.ArgumentParser(description="Run the saved-video CCTV identity, ticketless, wrong-coach, and littering pipeline.")
    parser.add_argument("--video", help="Path to one saved coach-camera video")
    parser.add_argument("--manifest", help="JSON file with section/train/coach/camera video entries")
    parser.add_argument("--line", default="Harbour", help="Railway line or section name")
    parser.add_argument("--train", default="VASHI-DEMO", help="Train number/name for ticket lookup")
    parser.add_argument("--station", default="Vashi", help="Station or location label")
    parser.add_argument("--coach", default="C1", help="Coach code")
    parser.add_argument(
        "--coach-type",
        choices=["first", "second", "divyangjan", "unknown"],
        default="unknown",
        help="Coach class/access type, from the camera installation roster",
    )
    parser.add_argument("--camera", default="door-1", help="Camera position/code")
    parser.add_argument("--event-at", default="", help="Recording datetime in ISO format; defaults to now")
    parser.add_argument("--api", default="http://localhost:8000", help="A.R.M.O.R backend URL")
    parser.add_argument("--yolo", default="yolo11n.pt", help="YOLO person detector weights")
    parser.add_argument("--litter-model", default=str(DEFAULT_LITTER_MODEL), help="Fine-tuned YOLO litter weights (optional)")
    parser.add_argument("--litter-conf", type=float, default=0.25, help="Litter detection confidence threshold")
    parser.add_argument("--no-litter", action="store_true", help="Disable YOLO litter detector")
    parser.add_argument("--person-conf", type=float, default=0.35, help="Person detector confidence threshold")
    parser.add_argument("--face-threshold", type=float, default=DEFAULT_ARCFACE_THRESHOLD, help="ArcFace cosine threshold")
    parser.add_argument("--face-stride", type=int, default=3, help="Sample face recognition every Nth frame")
    parser.add_argument("--max-frames", type=int, default=0, help="Optional frame limit for a quick trial")
    parser.add_argument("--profile-emails", default="", help="Comma-separated demo passenger emails to match")
    parser.add_argument("--no-report", action="store_true", help="Create annotated/evidence clips without posting alerts")
    args = parser.parse_args()
    launch_dir = Path.cwd()

    if bool(args.video) == bool(args.manifest):
        parser.error("Choose exactly one of --video or --manifest.")
    if args.person_conf <= 0 or args.person_conf >= 1:
        parser.error("--person-conf must be greater than 0 and less than 1.")

    try:
        manifest_path = None
        if args.manifest:
            manifest_path = Path(args.manifest).expanduser()
            if not manifest_path.is_absolute():
                manifest_path = (launch_dir / manifest_path).resolve()
        if args.video:
            video_path = Path(args.video).expanduser()
            args.video = str(video_path if video_path.is_absolute() else (launch_dir / video_path).resolve())
        if args.event_at:
            args.event_at = datetime.fromisoformat(args.event_at)
            if args.event_at.tzinfo:
                args.event_at = args.event_at.astimezone(timezone.utc).replace(tzinfo=None)
        else:
            args.event_at = datetime.utcnow()

        yolo_path = find_yolo_weights(args.yolo, launch_dir)
        litter_path = None
        if not args.no_litter:
            cand = find_yolo_weights(args.litter_model, launch_dir)
            if cand.is_file():
                litter_path = cand

        manifest = None
        allowed_emails = [e.strip().lower() for e in args.profile_emails.split(",") if e.strip()]
        if manifest_path:
            with manifest_path.open("r", encoding="utf-8") as handle:
                manifest = json.load(handle)
            allowed_emails = [e.strip().lower() for e in manifest.get("profile_emails", allowed_emails) if e.strip()]

        try:
            people = load_enrolled_embeddings()
            if allowed_emails:
                people = [p for p in people if p.email.lower() in allowed_emails]
            print(f"Loaded {len(people)} pre-enrolled passenger embedding(s) from ai/models/passenger_embeddings.npy.")
        except FileNotFoundError:
            people = []
            print(
                "Note: ai/models/passenger_embeddings.npy not found yet (run 'python ai/enroll.py' after registering passengers). "
                "Continuing with 0 enrolled faces (all tracks route to needs_review)."
            )

        analyzer = create_face_analyzer(det_size=(320, 320), det_thresh=0.5)
        _, _, _, settings = open_database()
        api_key = resolve_api_key(settings)

        jobs = []
        if args.manifest:
            if manifest.get("events"):
                for event in manifest["events"]:
                    job = argparse.Namespace(**vars(args))
                    job.line = manifest.get("line", manifest.get("section", args.line))
                    job.station = manifest.get("station", args.station)
                    job.train = manifest.get("train_number", args.train)
                    job.coach = event.get("coach", "Unknown")[:10]
                    job.coach_type = event.get("coach_type", "unknown")
                    job.camera = event.get("camera", event.get("video", "saved clip"))
                    job.demo_outcome = event.get("outcome", "uncertain")
                    job.target_email = event.get("target_email", "").strip().lower()
                    job.demo_subject = event.get("demo_subject", "")
                    video = Path(event["video"]).expanduser()
                    job.video = str(video if video.is_absolute() else manifest_path.parent / video)
                    jobs.append(job)
            else:
                for coach in manifest.get("coaches", []):
                    for camera in coach.get("cameras", []):
                        job = argparse.Namespace(**vars(args))
                        job.line = manifest.get("section", args.line)
                        job.station = manifest.get("station", args.station)
                        job.train = manifest.get("train_number", args.train)
                        job.coach = coach.get("coach", "unknown")[:10]
                        job.coach_type = coach.get("coach_type", "unknown")
                        job.camera = camera.get("camera", camera.get("position", "camera"))
                        video = Path(camera["video"]).expanduser()
                        job.video = str(video if video.is_absolute() else manifest_path.parent / video)
                        jobs.append(job)
            if not jobs:
                raise RuntimeError("Manifest has no coach camera entries.")
        else:
            args.video = str(Path(args.video).expanduser().resolve())
            jobs = [args]

        for job in jobs:
            process_video(job, yolo_path, litter_path, people, analyzer, api_key)
    except Exception as exc:
        print(f"CCTV demo stopped: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
