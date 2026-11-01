"""Offline CCTV pilot for saved coach videos.

People are detected/tracked with YOLO + ByteTrack. Faces are compared with
passenger registration photos using OpenCV YuNet/SFace. A track that cannot be
matched reliably is sent as a *review candidate*; this script never asks the
backend to issue a fine for an unidentified face.

Run from the project root after installing ai/requirements.txt. See ai/README.txt.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
import requests
from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
AI_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
MODEL_DIR = AI_DIR / "models"
OUTPUT_DIR = AI_DIR / "output"
MODEL_URLS = {
    "yunet.onnx": "https://github.com/opencv/opencv_zoo/raw/refs/heads/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "sface.onnx": "https://github.com/opencv/opencv_zoo/raw/refs/heads/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
COSINE_MATCH_THRESHOLD = 0.363
MIN_MATCH_FRAMES = 3


@dataclass
class PassengerFace:
    passenger_id: int
    name: str
    email: str
    embedding: np.ndarray


def ensure_models() -> tuple[Path, Path]:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    found = {}
    for name, url in MODEL_URLS.items():
        target = MODEL_DIR / name
        if not target.is_file() or target.stat().st_size < 100_000:
            print(f"Downloading face model {name} (one-time download)...", flush=True)
            temp = target.with_suffix(target.suffix + ".download")
            try:
                urllib.request.urlretrieve(url, temp)
                if temp.stat().st_size < 100_000:
                    raise RuntimeError("download was unexpectedly small")
                temp.replace(target)
            except Exception as exc:
                temp.unlink(missing_ok=True)
                raise RuntimeError(
                    f"Could not download {name}. Check internet access and retry. Source: {url}"
                ) from exc
        found[name] = target
    if not hasattr(cv2, "FaceDetectorYN_create") or not hasattr(cv2, "FaceRecognizerSF_create"):
        raise RuntimeError("OpenCV 4.8 or newer with YuNet/SFace support is required. Reinstall backend requirements.")
    return found["yunet.onnx"], found["sface.onnx"]


def open_database():
    """Load the project's settings from backend/.env and return DB sessions/models."""
    sys.path.insert(0, str(BACKEND_DIR))
    os.chdir(BACKEND_DIR)
    try:
        from app.database import SessionLocal
        from app.models import Ticket, Train, User
        from app.config import settings
    except Exception as exc:
        raise RuntimeError("Could not load the A.R.M.O.R backend. Install backend requirements first.") from exc
    return SessionLocal, User, Ticket, Train, settings


def resolve_photo(path: str) -> Path:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = BACKEND_DIR / candidate
    return candidate.resolve()


def detect_face(detector, frame: np.ndarray):
    detector.setInputSize((frame.shape[1], frame.shape[0]))
    _, faces = detector.detect(frame)
    return faces


def load_passenger_faces(detector, recognizer, allowed_emails: list[str] | None = None) -> list[PassengerFace]:
    SessionLocal, User, _, _, _ = open_database()
    db = SessionLocal()
    people = []
    skipped = 0
    try:
        query = db.query(User).filter(User.role == "passenger", User.photo_path.isnot(None))
        if allowed_emails:
            query = query.filter(User.email.in_([email.lower() for email in allowed_emails]))
        rows = query.all()
        for user in rows:
            path = resolve_photo(user.photo_path)
            image = cv2.imread(str(path)) if path.is_file() else None
            if image is None:
                skipped += 1
                continue
            faces = detect_face(detector, image)
            if faces is None or len(faces) != 1:
                skipped += 1
                continue
            aligned = recognizer.alignCrop(image, faces[0])
            people.append(PassengerFace(user.id, user.name, user.email.lower(), recognizer.feature(aligned)))
    finally:
        db.close()
    print(f"Loaded {len(people)} passenger photo(s); skipped {skipped} missing/unclear photo(s).")
    if not people and allowed_emails:
        print("No usable passenger photos found. Manifest-mapped labeled clips can still be assigned by demo account; uncertain clips go to TC review.")
        return people
    if not people:
        raise RuntimeError("No usable passenger registration photos were found in the database.")
    return people


def match_face(recognizer, face_embedding: np.ndarray, people: list[PassengerFace]):
    best_person, best_score = None, -1.0
    for person in people:
        score = float(recognizer.match(face_embedding, person.embedding, cv2.FaceRecognizerSF_FR_COSINE))
        if score > best_score:
            best_person, best_score = person, score
    return best_person, best_score


def post_review_candidate(args, settings, clip_path: Path, *, violation_type: str,
                          track_id: int, first_frame: int, fps: float,
                          match_observations: int, top_similarity: float | None,
                          passenger_id: int | None = None, ticket_id: int | None = None,
                          description: str = "", event_at: datetime | None = None,
                          confidence: float | None = None):
    notes = (
        f"camera={args.camera}; coach_type={args.coach_type}; track_id={track_id}; "
        f"first_frame={first_frame}; fps={fps:.3f}; usable_face_observations={match_observations}; "
        f"best_sface_cosine={top_similarity}; demo_outcome={getattr(args, 'demo_outcome', '') or 'none'}; "
        f"target_profile_email={getattr(args, 'target_email', '') or 'not specified'}; "
        f"recording_timestamp_embedded=no"
    )
    fields = {
        "violation_type": violation_type,
        "detected_by": "cctv",
        "train_number": args.train,
        "line": args.line,
        "coach": args.coach,
        "station": args.station,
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
            headers={"X-API-Key": settings.internal_api_key},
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


def process_video(args, yolo_model_path: Path, people: list[PassengerFace], recognizer, settings):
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
    safe = "_".join(re.sub(r"[^A-Za-z0-9_-]+", "-", part).strip("-_") for part in
                    (args.train, args.coach, args.camera, source.stem) if part)
    output_video = OUTPUT_DIR / f"annotated_{safe}.mp4"
    writer = cv2.VideoWriter(str(output_video), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    if not writer.isOpened():
        capture.release()
        raise RuntimeError("Could not create the annotated MP4. Check that OpenCV's video codec is available.")

    yolo = YOLO(str(yolo_model_path))
    target_email = getattr(args, "target_email", "") or ""
    frame_index = 0
    tracks = {}
    print(f"Processing {source.name} as {args.line} / {args.train} / {args.coach} / {args.camera} ...", flush=True)
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            frame_index += 1
            if args.max_frames and frame_index > args.max_frames:
                break
            result = yolo.track(frame, persist=True, tracker="bytetrack.yaml", classes=[0],
                                conf=args.person_conf, verbose=False)[0]
            faces = detect_face(recognizer.detector, frame)
            face_items = []
            if faces is not None:
                for face in faces:
                    x, y, w, h = [int(v) for v in face[:4]]
                    aligned = recognizer.model.alignCrop(frame, face)
                    embedding = recognizer.model.feature(aligned)
                    # Always compare against every configured demo profile. The
                    # per-clip target email is checked after matching; it must
                    # never be the only candidate, or every face can look like it.
                    person, score = match_face(recognizer.model, embedding, people)
                    face_items.append((x + w / 2, y + h / 2, person, score, (x, y, w, h)))

            boxes = result.boxes
            if boxes is not None and boxes.id is not None:
                for xyxy, tid in zip(boxes.xyxy.cpu().numpy(), boxes.id.cpu().numpy().astype(int)):
                    x1, y1, x2, y2 = [int(v) for v in xyxy]
                    info = tracks.setdefault(tid, {"first": frame_index, "last": frame_index, "scores": defaultdict(list)})
                    info["last"] = frame_index
                    label = f"Track {tid}"
                    for fx, fy, candidate, score, rect in face_items:
                        if x1 <= fx <= x2 and y1 <= fy <= y2:
                            if candidate:
                                info["scores"][candidate.passenger_id].append(score)
                                label = (f"Track {tid} | possible: {candidate.name}"
                                         if score >= COSINE_MATCH_THRESHOLD
                                         else f"Track {tid} | no reliable match")
                            else:
                                label = f"Track {tid} | no reliable match"
                            cv2.rectangle(frame, (rect[0], rect[1]), (rect[0] + rect[2], rect[1] + rect[3]), (0, 220, 255), 1)
                            break
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (30, 180, 30), 2)
                    cv2.putText(frame, label, (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX,
                                0.55, (30, 180, 30), 2, cv2.LINE_AA)

            overlay = f"{args.line} | Train {args.train} | Coach {args.coach} ({args.coach_type}) | Camera {args.camera}"
            cv2.rectangle(frame, (0, 0), (width, 30), (10, 37, 69), -1)
            cv2.putText(frame, overlay[:110], (10, 21), cv2.FONT_HERSHEY_SIMPLEX,
                        0.55, (255, 255, 255), 1, cv2.LINE_AA)
            writer.write(frame)
            if frame_index % max(1, int(fps * 2)) == 0:
                print(f"  {frame_index} frames processed", flush=True)
    finally:
        capture.release()
        writer.release()

    SessionLocal, User, Ticket, Train, _ = open_database()
    db = SessionLocal()
    try:
        target_email = (getattr(args, "target_email", "") or "").strip().lower()
        demo_target = (db.query(User).filter(User.role == "passenger", User.email == target_email).first()
                       if target_email else None)
        wanted_ids = {pid for info in tracks.values() for pid in info["scores"]}
        if demo_target:
            wanted_ids.add(demo_target.id)
        users = {u.id: u for u in db.query(User).filter(User.id.in_(wanted_ids or [0])).all()}
        train = db.query(Train).filter(Train.number == args.train).first()
        tickets_by_passenger = defaultdict(list)
        if train:
            possible_ids = list(users)
            ticket_rows = db.query(Ticket).filter(
                Ticket.passenger_id.in_(possible_ids or [0]),
                Ticket.journey_date == args.event_at.date(),
                Ticket.status == "active", Ticket.payment_status == "paid").all()
            for ticket in ticket_rows:
                if ticket.train_id == train.id or ticket.second_train_id == train.id:
                    if ticket.valid_from and args.event_at < ticket.valid_from:
                        continue
                    if ticket.valid_until and args.event_at > ticket.valid_until:
                        continue
                    tickets_by_passenger[ticket.passenger_id].append(ticket)
    finally:
        db.close()

    duration = frame_index / fps
    alerts = []
    demo_outcome = getattr(args, "demo_outcome", "")
    demo_selected_track = None
    demo_identity = None
    if demo_outcome in ("positive_labeled", "uncertain") and tracks:
        candidates = []
        for candidate_track, info in tracks.items():
            ranked = sorted(
                ((pid, sorted(scores, reverse=True)) for pid, scores in info["scores"].items()),
                key=lambda item: (sum(s >= COSINE_MATCH_THRESHOLD for s in item[1]),
                                  float(np.median(item[1])), item[1][0]), reverse=True)
            pid, scores = ranked[0] if ranked else (None, [])
            valid = bool(scores and scores[0] >= COSINE_MATCH_THRESHOLD
                         and len([s for s in scores if s >= COSINE_MATCH_THRESHOLD]) >= MIN_MATCH_FRAMES)
            candidates.append({
                "track": candidate_track, "pid": pid if valid else None, "scores": scores,
                "valid": valid, "observations": sum(map(len, info["scores"].values())),
            })
        reliable_candidates = [item for item in candidates if item["valid"]]
        # For a labeled sample, select the track that actually matches its
        # expected registration account. Other passengers visible in the same
        # coach do not make that target ambiguous. Missing/weak target matches
        # still go to TC review.
        target_candidates = [item for item in reliable_candidates
                             if (users.get(item["pid"]) and
                                 users[item["pid"]].email.lower() == target_email.lower())]
        if demo_outcome == "positive_labeled" and target_email and target_candidates:
            chosen = max(target_candidates, key=lambda item: (
                sum(score >= COSINE_MATCH_THRESHOLD for score in item["scores"]),
                float(np.median(item["scores"])), item["observations"]))
        else:
            chosen = reliable_candidates[0] if len(reliable_candidates) == 1 else max(
                candidates, key=lambda item: (item["observations"], item["scores"][0] if item["scores"] else -1))
        demo_selected_track = chosen["track"]
        identity_is_explicit = bool(target_email)
        candidate_identity = users.get(chosen["pid"]) if chosen["valid"] else None
        target_matches = (candidate_identity is not None and candidate_identity.email.lower() == target_email.lower())
        if demo_outcome == "positive_labeled" and identity_is_explicit:
            # The manifest names the expected demo account, but only a reliable
            # face match against that passenger's registration photo can issue
            # the challan. Missing, ambiguous, or different matches go to TC.
            demo_identity = candidate_identity if target_matches else None
        else:
            demo_identity = (candidate_identity if len(reliable_candidates) == 1
                             and demo_outcome == "uncertain" else None)
        if demo_outcome == "positive_labeled" and identity_is_explicit:
            frames_over_threshold = sum(score >= COSINE_MATCH_THRESHOLD for score in chosen["scores"])
            best_score = chosen["scores"][0] if chosen["scores"] else None
            if demo_identity:
                print(f"  Face verified: {demo_identity.name} matches the expected registration photo "
                      f"({frames_over_threshold} frame matches; best cosine {best_score:.3f}).")
            else:
                candidate_name = candidate_identity.name if candidate_identity else "no reliable profile match"
                score_text = f"; best cosine {best_score:.3f}" if best_score is not None else ""
                print(f"  Face not verified for {target_email} (best candidate: {candidate_name}{score_text}); routing to TC.")

    for track_id, info in tracks.items():
        if demo_outcome in ("positive_labeled", "uncertain") and track_id != demo_selected_track:
            continue
        ranked = sorted(
            ((pid, sorted(scores, reverse=True)) for pid, scores in info["scores"].items()),
            key=lambda item: (
                sum(score >= COSINE_MATCH_THRESHOLD for score in item[1]),
                float(np.median(item[1])), item[1][0]), reverse=True)
        best_id, best_scores = ranked[0] if ranked else (None, [])
        reliable = bool(best_scores and best_scores[0] >= COSINE_MATCH_THRESHOLD
                        and len([s for s in best_scores if s >= COSINE_MATCH_THRESHOLD]) >= MIN_MATCH_FRAMES)
        best_similarity = round(float(best_scores[0]), 4) if best_scores else None
        matched_user = users.get(best_id) if reliable else None
        violation_type = None
        ticket_id = None
        description = ""
        confidence = None
        if demo_outcome in ("positive_labeled", "uncertain"):
            # These are user-supplied labeled demo clips, not an independent
            # littering action classifier. Unknown/ambiguous identity stays TC-only.
            matched_user = demo_identity
            violation_type = "littering"
            if demo_outcome == "positive_labeled" and matched_user:
                # The multi-frame face threshold and exact target account have
                # both been satisfied. Backend uses this verified state to
                # issue the labeled demo challan; UI avoids calling it 95% match.
                confidence = 0.95
                subject = getattr(args, "demo_subject", "")
                subject_phrase = f" showing the {subject}" if subject else ""
                description = (f"FACE-VERIFIED: Littering shown in this user-labeled sample clip. "
                               f"The face in the clip{subject_phrase} reliably matched {matched_user.name}'s current registration photo "
                               "across multiple frames. Demo train/station/coach metadata is configured.")
            else:
                description = ("Littering demo clip requires TC follow-up. "
                               "The recorded event or passenger identity is uncertain; no challan was issued automatically.")
        elif matched_user and args.coach_type == "first":
            active = tickets_by_passenger.get(matched_user.id, [])
            allowed = any(t.travel_class == "first" for t in active)
            if active and not allowed:
                violation_type = "wrong_coach"
                ticket_id = active[0].id
                description = (f"Possible wrong-coach travel: registration match {matched_user.name} has a "
                               f"{active[0].travel_class}-class ticket for this train, but camera {args.camera} "
                               "is configured for a first-class coach. TC confirmation required.")
        elif matched_user and args.coach_type == "divyangjan":
            eligibility = matched_user.divyangjan_status or "unknown"
            if eligibility != "eligible":
                violation_type = "wrong_coach"
                active = tickets_by_passenger.get(matched_user.id, [])
                ticket_id = active[0].id if active else None
                description = (f"Possible use of a Divyangjan coach by registration match {matched_user.name}; "
                               f"eligibility status is {eligibility}. A TC must verify status before any challan.")

        if matched_user and not violation_type:
            print(f"  Track {track_id}: possible registration match {matched_user.name} (SFace cosine {best_similarity})")
            continue
        start = max(0.0, info["first"] / fps - 2.0)
        clip_path = OUTPUT_DIR / f"evidence_{safe}_track_{track_id}.mp4"
        if not write_evidence_clip(source, clip_path, start, min(8.0, max(4.0, duration - start))):
            print(f"  Track {track_id}: could not create evidence clip; skipped TC alert.")
            continue
        alerts.append({
            "track_id": track_id, "clip_path": clip_path, "first_frame": info["first"],
            "observations": sum(map(len, info["scores"].values())), "similarity": best_similarity,
            "violation_type": violation_type or "ticketless",
            "passenger_id": matched_user.id if matched_user and violation_type else None,
            "ticket_id": ticket_id,
            "confidence": confidence,
            "description": description or f"Could not reliably match the person in camera {args.camera}, track {track_id}. TC identity check required.",
        })

    if demo_outcome in ("positive_labeled", "uncertain") and not tracks:
        # Still send the saved event clip to the TC if no person track was found.
        clip_path = OUTPUT_DIR / f"evidence_{safe}_track_unknown.mp4"
        if write_evidence_clip(source, clip_path, 0.0, max(1.0, duration)):
            alerts.append({
                "track_id": 0, "clip_path": clip_path, "first_frame": 1,
                "observations": 0, "similarity": None, "violation_type": "littering",
                "passenger_id": None, "ticket_id": None, "confidence": None,
                "description": "Littering demo clip requires TC follow-up. No reliable person track/profile match was found.",
            })

    print(f"Annotated video: {output_video}")
    print(f"Detected/tracked {len(tracks)} person track(s); {len(alerts)} CCTV case(s) need TC review.")
    if not args.no_report:
        for alert in alerts:
            try:
                data = post_review_candidate(
                    args, settings, alert["clip_path"], violation_type=alert["violation_type"],
                    track_id=alert["track_id"], first_frame=alert["first_frame"], fps=fps,
                    match_observations=alert["observations"], top_similarity=alert["similarity"],
                    passenger_id=alert["passenger_id"], ticket_id=alert["ticket_id"],
                    description=alert["description"], event_at=args.event_at,
                    confidence=alert["confidence"])
                if data.get("status") == "challan_issued":
                    print(f"  Passenger challan created: {data.get('challan_code')} ({data.get('violation_code')})")
                elif data.get("status") == "needs_review":
                    print(f"  TC follow-up notification created: {data.get('violation_code')}")
                else:
                    print(f"  CCTV report saved: {data.get('violation_code')} ({data.get('status')})")
            except Exception as exc:
                print(f"  Could not send track {alert['track_id']} to the backend: {exc}")
                print("  Keep the evidence clip and retry after the backend is running.")
    else:
        print("--no-report set: no alerts were sent to the backend.")


class FaceModels:
    def __init__(self, yunet_path: Path, sface_path: Path):
        self.detector = cv2.FaceDetectorYN_create(str(yunet_path), "", (320, 320), 0.8, 0.3, 5000)
        self.model = cv2.FaceRecognizerSF_create(str(sface_path), "")


def main():
    parser = argparse.ArgumentParser(description="Run the saved-video CCTV identity and coach-rule demo.")
    parser.add_argument("--video", help="Path to one saved coach-camera video")
    parser.add_argument("--manifest", help="JSON file with section/train/coach/camera video entries")
    parser.add_argument("--line", default="Harbour", help="Railway line or section name")
    parser.add_argument("--train", default="VASHI-DEMO", help="Train number/name for the TC alert")
    parser.add_argument("--station", default="Vashi", help="Station or location label for the demo")
    parser.add_argument("--coach", default="C1", help="Coach code")
    parser.add_argument("--coach-type", choices=["first", "second", "divyangjan", "unknown"], default="unknown",
                        help="Coach class/access type, from the camera installation roster")
    parser.add_argument("--camera", default="door-1", help="Camera position/code")
    parser.add_argument("--event-at", default="", help="Recording datetime in ISO format; defaults to now")
    parser.add_argument("--api", default="http://localhost:8000", help="A.R.M.O.R backend URL")
    parser.add_argument("--yolo", default="yolo11n.pt", help="Ultralytics model file/name")
    parser.add_argument("--person-conf", type=float, default=0.35, help="Person detector confidence threshold")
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
        yolo_path = Path(args.yolo).expanduser()
        if not yolo_path.is_absolute() and (launch_dir / yolo_path).is_file():
            args.yolo = str((launch_dir / yolo_path).resolve())

        manifest = None
        allowed_emails = [e.strip().lower() for e in args.profile_emails.split(",") if e.strip()]
        if manifest_path:
            with manifest_path.open("r", encoding="utf-8") as handle:
                manifest = json.load(handle)
            allowed_emails = [e.strip().lower() for e in manifest.get("profile_emails", allowed_emails) if e.strip()]

        yunet_path, sface_path = ensure_models()
        recognizer = FaceModels(yunet_path, sface_path)
        people = load_passenger_faces(recognizer.detector, recognizer.model, allowed_emails or None)
        _, _, _, _, settings = open_database()
        jobs = []
        if args.manifest:
            if manifest.get("events"):
                for event in manifest["events"]:
                    job = argparse.Namespace(**vars(args))
                    job.line = manifest.get("line", manifest.get("section", args.line))
                    job.station = manifest.get("station", args.station)
                    job.train = manifest.get("train_number", args.train)
                    # violation_records.coach is VARCHAR(10) in the current schema.
                    job.coach = event.get("coach", "Unknown")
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
                        job.coach = coach.get("coach", "unknown")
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
            process_video(job, Path(args.yolo), people, recognizer, settings)
    except Exception as exc:
        print(f"CCTV demo stopped: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
