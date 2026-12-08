"""Phase 1 Diagnostic Pipeline for A.R.M.O.R CCTV AI.

Processes ONE video clip and inspects every stage of the existing pipeline:
  a) Video metadata (openable, frame count, FPS, resolution)
  b) YOLO person detection (counts per frame, saves 5 annotated frames)
  c) ByteTrack tracking (track IDs, lifetimes)
  d) Face detection inside each person box (and full-frame comparison)
  e) Enrolment from database + backend/uploads (embeddings, failures, BGR/RGB)
  f) Matching (top-3 closest passengers per track, similarity scores, threshold)

Saves visual outputs to ai/debug_out/ and prints a plain diagnostic report.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
AI_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
MODEL_DIR = AI_DIR / "models"
DEBUG_OUT_DIR = AI_DIR / "debug_out"
DEFAULT_VIDEO = AI_DIR / "demo_videos" / "littering" / "detetected_thrwoing1.mp4"
SFACE_COSINE_THRESHOLD = 0.363  # Same threshold currently used in ai/cctv_demo.py


def find_yolo_weights(requested: str) -> Path:
    candidates = [
        Path(requested),
        ROOT / requested,
        BACKEND_DIR / requested,
        MODEL_DIR / requested,
    ]
    for path in candidates:
        if path.is_file():
            return path.resolve()
    return Path(requested)


def blur_score_laplacian(bgr_crop: np.ndarray) -> float:
    if bgr_crop.size == 0:
        return 0.0
    gray = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def detect_faces_yunet(detector, image_bgr: np.ndarray):
    h, w = image_bgr.shape[:2]
    if w < 10 or h < 10:
        return None
    detector.setInputSize((w, h))
    _, faces = detector.detect(image_bgr)
    if faces is None or len(faces) == 0:
        return None
    valid = [f for f in faces if np.isfinite(f).all() and f[2] > 1 and f[3] > 1]
    return np.array(valid, dtype=np.float32) if valid else None


def resolve_photo(path_str: str) -> Path:
    p = Path(path_str)
    if not p.is_absolute():
        p = BACKEND_DIR / p
    return p.resolve()


def inspect_enrolment(yunet_strict, yunet_relaxed, recognizer, train_number: str):
    """Stage (e): inspect database passenger photos, uploads folder, and embeddings."""
    print("\n" + "=" * 70)
    print("STAGE (e): ENROLMENT & REGISTRATION PHOTOS")
    print("=" * 70)

    # Check if any precomputed embeddings exist anywhere in ai/ or backend/
    npy_files = list(AI_DIR.rglob("*.npy")) + list(BACKEND_DIR.rglob("*.npy"))
    print(f"Precomputed .npy embedding files found: {len(npy_files)}")
    for f in npy_files:
        print(f"  - {f.relative_to(ROOT)}")

    uploads_photos_dir = BACKEND_DIR / "uploads" / "photos"
    disk_files = sorted(uploads_photos_dir.glob("*")) if uploads_photos_dir.is_dir() else []
    print(f"Files in backend/uploads/photos/: {len(disk_files)}")

    enrolled = []
    db_users = []
    active_ticket_ids: set[int] = set()
    db_error = None

    orig_cwd = os.getcwd()
    try:
        sys.path.insert(0, str(BACKEND_DIR))
        os.chdir(BACKEND_DIR)
        from app.database import SessionLocal
        from app.models import GateLog, Ticket, Train, User

        db = SessionLocal()
        try:
            passengers = db.query(User).filter(User.role == "passenger").all()
            with_photo = [u for u in passengers if u.photo_path]
            without_photo = [u for u in passengers if not u.photo_path]
            print(f"Database passengers total: {len(passengers)}")
            print(f"  - With photo_path set:    {len(with_photo)}")
            print(f"  - Without photo_path:     {len(without_photo)}")

            # Check ticket/gate_log candidates for the requested train
            train = db.query(Train).filter(Train.number == train_number).first()
            if train:
                active_tickets = db.query(Ticket).filter(
                    (Ticket.train_id == train.id) | (Ticket.second_train_id == train.id),
                    Ticket.status == "active",
                    Ticket.payment_status == "paid",
                ).all()
                active_ticket_ids = {t.passenger_id for t in active_tickets}
                gate_count = db.query(GateLog).filter(GateLog.train_id == train.id).count()
                print(
                    f"Train '{train_number}' found (id={train.id}): "
                    f"{len(active_tickets)} active paid ticket(s) across {len(active_ticket_ids)} passenger(s), "
                    f"{gate_count} gate_log row(s)."
                )
            else:
                print(f"Train '{train_number}' not found in trains table (matching compares against all passengers).")

            db_users = with_photo
        finally:
            db.close()
    except Exception as exc:
        db_error = str(exc)
        print(f"WARNING: Could not query database: {exc}")
    finally:
        os.chdir(orig_cwd)

    if db_error and disk_files:
        print("Falling back to inspecting files directly in backend/uploads/photos/...")
        for idx, p in enumerate(disk_files, start=1):
            db_users.append(
                type("DiskPhoto", (), {"id": idx, "name": p.stem, "photo_path": str(p)})()
            )

    referenced_paths = set()
    failures = []
    bgr_vs_rgb_diffs = []

    for user in db_users:
        path = resolve_photo(user.photo_path)
        referenced_paths.add(path)
        if not path.is_file():
            failures.append((user.id, user.name, str(path), "bad path / file missing"))
            continue

        img_bgr = cv2.imread(str(path))
        if img_bgr is None:
            failures.append((user.id, user.name, path.name, "cv2.imread returned None (corrupt/unreadable)"))
            continue

        ih, iw = img_bgr.shape[:2]
        faces_strict = detect_faces_yunet(yunet_strict, img_bgr)
        n_strict = 0 if faces_strict is None else len(faces_strict)

        if n_strict == 0:
            faces_rel = detect_faces_yunet(yunet_relaxed, img_bgr)
            n_rel = 0 if faces_rel is None else len(faces_rel)
            failures.append((
                user.id,
                user.name,
                path.name,
                f"no face found at YuNet threshold 0.8 (image {iw}x{ih}; at threshold 0.5 found {n_rel})",
            ))
            continue
        if n_strict > 1:
            failures.append((
                user.id,
                user.name,
                path.name,
                f"multiple faces ({n_strict}) found; current cctv_demo.py requires len(faces)==1",
            ))
            continue

        face = faces_strict[0]
        fx, fy, fw, fh = [int(v) for v in face[:4]]
        f_conf = float(face[-1])
        crop = img_bgr[max(0, fy):max(0, fy + fh), max(0, fx):max(0, fx + fw)]
        blur = blur_score_laplacian(crop)

        aligned_bgr = recognizer.alignCrop(img_bgr, face)
        emb_bgr = recognizer.feature(aligned_bgr)
        norm_bgr = float(np.linalg.norm(emb_bgr))

        # Check BGR vs RGB sensitivity on this same registration photo
        img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        faces_rgb = detect_faces_yunet(yunet_strict, img_rgb)
        if faces_rgb is not None and len(faces_rgb) >= 1:
            aligned_rgb = recognizer.alignCrop(img_rgb, faces_rgb[0])
            emb_rgb = recognizer.feature(aligned_rgb)
            same_person_bgr_vs_rgb = float(
                recognizer.match(emb_bgr, emb_rgb, cv2.FaceRecognizerSF_FR_COSINE)
            )
            bgr_vs_rgb_diffs.append(same_person_bgr_vs_rgb)
        else:
            same_person_bgr_vs_rgb = None

        if fw < 40 or fh < 40:
            failures.append((
                user.id,
                user.name,
                path.name,
                f"face too small ({fw}x{fh}px)",
            ))
            continue

        enrolled.append({
            "id": user.id,
            "name": user.name,
            "file": path.name,
            "img_size": (iw, ih),
            "face_size": (fw, fh),
            "yunet_conf": f_conf,
            "blur": blur,
            "embedding": emb_bgr,
            "emb_norm": norm_bgr,
            "bgr_vs_rgb_sim": same_person_bgr_vs_rgb,
            "has_active_ticket": user.id in active_ticket_ids,
        })

    unreferenced = [p.name for p in disk_files if p.resolve() not in referenced_paths]
    print(f"Loaded & produced embeddings: {len(enrolled)} / {len(db_users)} photo(s)")
    print(f"Failed photos:                {len(failures)}")
    if unreferenced:
        print(f"Orphaned files in uploads/photos/ not linked to any DB passenger: {len(unreferenced)}")
        for name in unreferenced:
            print(f"  - {name}")

    for item in enrolled:
        rgb_note = (
            f"{item['bgr_vs_rgb_sim']:.3f}" if item["bgr_vs_rgb_sim"] is not None else "RGB detect failed"
        )
        print(
            f"  [OK] id={item['id']} ({item['name']}) | img={item['img_size'][0]}x{item['img_size'][1]} "
            f"| face={item['face_size'][0]}x{item['face_size'][1]}px | yunet={item['yunet_conf']:.2f} "
            f"| blur={item['blur']:.1f} | norm={item['emb_norm']:.2f} "
            f"| bgr-vs-rgb_sim={rgb_note} | active_ticket={item['has_active_ticket']}"
        )
    for uid, name, fname, reason in failures:
        print(f"  [FAIL] id={uid} ({name}) | {fname} | reason: {reason}")

    return enrolled, failures, active_ticket_ids


def main():
    parser = argparse.ArgumentParser(description="Diagnose A.R.M.O.R CCTV pipeline on one clip.")
    parser.add_argument("--video", default=str(DEFAULT_VIDEO), help="Path to one video clip")
    parser.add_argument("--yolo", default="yolo11n.pt", help="YOLO weights file")
    parser.add_argument("--train", default="HSD0800", help="Train number to inspect ticket candidates")
    parser.add_argument("--person-conf", type=float, default=0.35, help="YOLO person confidence")
    parser.add_argument("--max-frames", type=int, default=0, help="Optional frame cap (0 = whole clip)")
    args = parser.parse_args()

    video_path = Path(args.video).expanduser().resolve()
    yolo_path = find_yolo_weights(args.yolo)
    yunet_path = MODEL_DIR / "yunet.onnx"
    sface_path = MODEL_DIR / "sface.onnx"

    if not yunet_path.is_file() or not sface_path.is_file():
        raise FileNotFoundError(f"Missing YuNet/SFace ONNX models in {MODEL_DIR}")

    frames_out = DEBUG_OUT_DIR / "frames"
    crops_out = DEBUG_OUT_DIR / "face_crops"
    frames_out.mkdir(parents=True, exist_ok=True)
    crops_out.mkdir(parents=True, exist_ok=True)
    for old_file in list(frames_out.glob("*")) + list(crops_out.glob("*")):
        if old_file.is_file():
            old_file.unlink()

    # Stage (a): Open video
    print("=" * 70)
    print("STAGE (a): VIDEO INPUT")
    print("=" * 70)
    if not video_path.is_file():
        print(f"FAIL: Video file does not exist: {video_path}")
        raise SystemExit(1)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        print(f"FAIL: OpenCV VideoCapture could not open: {video_path}")
        raise SystemExit(1)

    reported_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"OK: Opened {video_path.relative_to(ROOT) if video_path.is_relative_to(ROOT) else video_path}")
    print(f"Resolution:     {width}x{height}")
    print(f"FPS:            {fps:.2f}")
    print(f"Frame count:    {reported_frames} (~{(reported_frames / fps) if fps > 0 else 0:.2f}s)")

    # Load models
    yolo = YOLO(str(yolo_path))
    class_names = list(yolo.names.values()) if isinstance(yolo.names, dict) else list(yolo.names)
    litter_classes = [c for c in class_names if any(k in c.lower() for k in ("litter", "trash", "garbage", "waste"))]
    print(f"YOLO weights:   {yolo_path} ({len(class_names)} classes; litter classes: {litter_classes or 'NONE'})")

    yunet_strict = cv2.FaceDetectorYN_create(str(yunet_path), "", (320, 320), 0.8, 0.3, 5000)
    yunet_relaxed = cv2.FaceDetectorYN_create(str(yunet_path), "", (320, 320), 0.5, 0.3, 5000)
    sface = cv2.FaceRecognizerSF_create(str(sface_path), "")

    # Stage (b), (c), (d): Process frames
    frame_limit = args.max_frames if args.max_frames > 0 else max(1, reported_frames)
    save_indices = set(np.linspace(1, frame_limit, num=5, dtype=int).tolist())

    people_per_frame = []
    track_stats = defaultdict(lambda: {"frames": [], "boxes": []})
    full_frame_face_hits = 0
    box_faces_strict = []
    box_faces_relaxed = []
    track_face_embeddings = defaultdict(list)  # tid -> list of dict(frame, blur, w, h, conf, emb, crop)

    frame_idx = 0
    saved_frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame_idx += 1
        if args.max_frames and frame_idx > args.max_frames:
            break

        res = yolo.track(
            frame,
            persist=True,
            tracker="bytetrack.yaml",
            classes=[0],
            conf=args.person_conf,
            verbose=False,
        )[0]

        boxes = res.boxes
        num_people = 0 if boxes is None else len(boxes)
        people_per_frame.append(num_people)

        # Full-frame YuNet (what cctv_demo.py currently runs)
        ff_faces = detect_faces_yunet(yunet_strict, frame)
        if ff_faces is not None:
            full_frame_face_hits += len(ff_faces)

        annotated = frame.copy()
        if boxes is not None and len(boxes) > 0:
            xyxys = boxes.xyxy.cpu().numpy()
            tids = boxes.id.cpu().numpy().astype(int) if boxes.id is not None else [-1] * len(xyxys)
            for xyxy, tid in zip(xyxys, tids):
                x1, y1, x2, y2 = [int(v) for v in xyxy]
                x1c, y1c = max(0, x1), max(0, y1)
                x2c, y2c = min(width, x2), min(height, y2)
                bw, bh = max(0, x2c - x1c), max(0, y2c - y1c)

                if tid >= 0:
                    track_stats[tid]["frames"].append(frame_idx)
                    track_stats[tid]["boxes"].append((bw, bh))

                cv2.rectangle(annotated, (x1c, y1c), (x2c, y2c), (30, 180, 30), 2)
                cv2.putText(
                    annotated,
                    f"ID {tid}",
                    (x1c, max(20, y1c - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (30, 180, 30),
                    2,
                )

                # Stage (d): Face detection INSIDE each person box
                # Focus on upper 65% of person box where head/face resides, padded slightly
                if bw >= 20 and bh >= 20:
                    head_y2 = min(height, y1c + int(bh * 0.65))
                    person_crop = frame[y1c:head_y2, x1c:x2c]
                    faces_s = detect_faces_yunet(yunet_strict, person_crop)
                    if faces_s is not None and len(faces_s) > 0:
                        for f in faces_s:
                            fx, fy, fw, fh = [int(v) for v in f[:4]]
                            fconf = float(f[-1])
                            fcrop = person_crop[max(0, fy):max(0, fy + fh), max(0, fx):max(0, fx + fw)]
                            blur = blur_score_laplacian(fcrop)
                            box_faces_strict.append((frame_idx, tid, fw, fh, fconf, blur))
                            cv2.rectangle(
                                annotated,
                                (x1c + fx, y1c + fy),
                                (x1c + fx + fw, y1c + fy + fh),
                                (0, 220, 255),
                                2,
                            )
                            if fcrop.size > 0 and tid >= 0:
                                aligned = sface.alignCrop(person_crop, f)
                                emb = sface.feature(aligned)
                                track_face_embeddings[tid].append({
                                    "frame": frame_idx,
                                    "w": fw,
                                    "h": fh,
                                    "conf": fconf,
                                    "blur": blur,
                                    "emb": emb,
                                    "crop": fcrop.copy(),
                                    "strict": True,
                                })
                    else:
                        # Check relaxed threshold (0.5) inside person box to see near-misses
                        faces_r = detect_faces_yunet(yunet_relaxed, person_crop)
                        if faces_r is not None and len(faces_r) > 0:
                            for f in faces_r:
                                fx, fy, fw, fh = [int(v) for v in f[:4]]
                                fconf = float(f[-1])
                                fcrop = person_crop[max(0, fy):max(0, fy + fh), max(0, fx):max(0, fx + fw)]
                                blur = blur_score_laplacian(fcrop)
                                box_faces_relaxed.append((frame_idx, tid, fw, fh, fconf, blur))
                                if fcrop.size > 0 and tid >= 0:
                                    aligned = sface.alignCrop(person_crop, f)
                                    emb = sface.feature(aligned)
                                    track_face_embeddings[tid].append({
                                        "frame": frame_idx,
                                        "w": fw,
                                        "h": fh,
                                        "conf": fconf,
                                        "blur": blur,
                                        "emb": emb,
                                        "crop": fcrop.copy(),
                                        "strict": False,
                                    })

        if frame_idx in save_indices or (len(saved_frames) < 5 and frame_idx == frame_limit):
            out_img = frames_out / f"frame_{frame_idx:04d}.jpg"
            cv2.imwrite(str(out_img), annotated)
            saved_frames.append(out_img.name)

    cap.release()

    # Stage (b) report
    print("\n" + "=" * 70)
    print("STAGE (b): YOLO PERSON DETECTION")
    print("=" * 70)
    print(f"Frames processed:       {frame_idx}")
    if people_per_frame:
        print(
            f"People per frame:       min={min(people_per_frame)}, max={max(people_per_frame)}, "
            f"mean={np.mean(people_per_frame):.2f}, zero-person frames={people_per_frame.count(0)}"
        )
    print(f"Saved annotated frames ({len(saved_frames)}): ai/debug_out/frames/ -> {', '.join(saved_frames)}")

    # Stage (c) report
    print("\n" + "=" * 70)
    print("STAGE (c): BYTETRACK TRACKING")
    print("=" * 70)
    print(f"Unique track IDs:       {len(track_stats)}")
    for tid, info in sorted(track_stats.items()):
        f_list = info["frames"]
        dur_frames = len(f_list)
        dur_sec = dur_frames / fps if fps > 0 else 0.0
        avg_w = np.mean([b[0] for b in info["boxes"]])
        avg_h = np.mean([b[1] for b in info["boxes"]])
        print(
            f"  Track {tid}: frames {f_list[0]}..{f_list[-1]} "
            f"(seen in {dur_frames} frames / {dur_sec:.2f}s, avg box {avg_w:.0f}x{avg_h:.0f}px)"
        )

    # Stage (d) report
    print("\n" + "=" * 70)
    print("STAGE (d): FACE DETECTION INSIDE PERSON BOXES")
    print("=" * 70)
    print(f"Full-frame YuNet (conf>=0.8, current cctv_demo.py) detections: {full_frame_face_hits}")
    print(f"Inside-person-box YuNet (conf>=0.8) detections:               {len(box_faces_strict)}")
    print(f"Inside-person-box YuNet extra detections at conf 0.5..0.8:    {len(box_faces_relaxed)}")

    all_box_faces = box_faces_strict + box_faces_relaxed
    if all_box_faces:
        widths = [x[2] for x in all_box_faces]
        heights = [x[3] for x in all_box_faces]
        blurs = [x[5] for x in all_box_faces]
        print(
            f"Face size range (px):   {min(widths)}x{min(heights)} to {max(widths)}x{max(heights)} "
            f"(median {np.median(widths):.0f}x{np.median(heights):.0f})"
        )
        print(
            f"Blur score (Laplacian): min={min(blurs):.1f}, median={np.median(blurs):.1f}, max={max(blurs):.1f} "
            "(higher=sharper; <50 is blurry)"
        )
    else:
        print("NO faces detected inside any person box even at relaxed threshold 0.5.")

    # Save best face crops per track (ranked by area * sharpness)
    saved_crops = []
    for tid, items in sorted(track_face_embeddings.items()):
        ranked = sorted(
            items,
            key=lambda d: (d["strict"], min(d["w"], d["h"]) * min(d["blur"], 300.0)),
            reverse=True,
        )
        for rank_idx, item in enumerate(ranked[:3], start=1):
            crop_name = f"track_{tid}_top{rank_idx}_f{item['frame']}_{item['w']}x{item['h']}_blur{item['blur']:.0f}.jpg"
            cv2.imwrite(str(crops_out / crop_name), item["crop"])
            saved_crops.append(crop_name)
    print(f"Saved best face crops ({len(saved_crops)}): ai/debug_out/face_crops/")
    for cname in saved_crops[:15]:
        print(f"  - {cname}")

    # Stage (e): Enrolment
    enrolled, failures, _ = inspect_enrolment(yunet_strict, yunet_relaxed, sface, args.train)

    # Stage (f): Matching
    print("\n" + "=" * 70)
    print(f"STAGE (f): FACE MATCHING (SFace cosine threshold = {SFACE_COSINE_THRESHOLD})")
    print("=" * 70)
    if not enrolled:
        print("Cannot run matching: 0 usable enrolled passenger embeddings.")
    elif not track_face_embeddings:
        print("Cannot run matching: 0 faces detected in any person track.")
    else:
        for tid in sorted(track_stats):
            obs = track_face_embeddings.get(tid, [])
            strict_obs = [o for o in obs if o["strict"]]
            print(f"\nTrack {tid}: {len(strict_obs)} strict face(s), {len(obs) - len(strict_obs)} relaxed (0.5-0.8) face(s)")
            if not obs:
                print("  No face observations -> matching impossible for this track.")
                continue

            # Compute scores per passenger across all observations and across best-5 sharpest observations
            best5_obs = sorted(obs, key=lambda o: (o["strict"], o["w"] * o["h"], o["blur"]), reverse=True)[:5]
            passenger_scores = []
            for person in enrolled:
                all_sims = [
                    float(sface.match(o["emb"], person["embedding"], cv2.FaceRecognizerSF_FR_COSINE))
                    for o in obs
                ]
                top5_sims = [
                    float(sface.match(o["emb"], person["embedding"], cv2.FaceRecognizerSF_FR_COSINE))
                    for o in best5_obs
                ]
                hits_over_thresh = sum(s >= SFACE_COSINE_THRESHOLD for s in all_sims)
                passenger_scores.append({
                    "id": person["id"],
                    "name": person["name"],
                    "max_sim": max(all_sims),
                    "median_sim": float(np.median(all_sims)),
                    "best5_mean": float(np.mean(top5_sims)),
                    "hits": hits_over_thresh,
                    "active_ticket": person["has_active_ticket"],
                })
            passenger_scores.sort(key=lambda r: (r["max_sim"], r["best5_mean"]), reverse=True)
            print(f"  Top-3 closest passengers (threshold={SFACE_COSINE_THRESHOLD}, need >=3 hits in cctv_demo.py):")
            for rank, row in enumerate(passenger_scores[:3], start=1):
                status = "PASS" if (row["max_sim"] >= SFACE_COSINE_THRESHOLD and row["hits"] >= 3) else "BELOW_THRESHOLD"
                print(
                    f"    #{rank}: {row['name']} (id={row['id']}, ticket={row['active_ticket']}) | "
                    f"max={row['max_sim']:.4f}, median={row['median_sim']:.4f}, "
                    f"best5_avg={row['best5_mean']:.4f}, hits>={SFACE_COSINE_THRESHOLD}: {row['hits']}/{len(obs)} -> {status}"
                )


if __name__ == "__main__":
    main()
