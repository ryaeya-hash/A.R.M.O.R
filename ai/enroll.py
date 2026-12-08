"""Phase 2 Enrolment Script: compute and store ArcFace embeddings for registered passengers.

Reads every passenger with `photo_path` from the PostgreSQL database, detects
the face using InsightFace (buffalo_l), computes a 512-d L2-normalized ArcFace
embedding, and stores all embeddings outside git in:
  - ai/models/passenger_embeddings.npy
  - ai/models/passenger_embeddings.json

Bad/unreadable/multi-face/no-face photos are skipped and listed clearly.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

from face_engine import (
    BACKEND_DIR,
    EMBEDDINGS_META,
    EMBEDDINGS_NPY,
    ROOT,
    compute_blur_score,
    compute_frontal_score,
    create_face_analyzer,
)


def resolve_photo(path_str: str) -> Path:
    p = Path(path_str)
    if not p.is_absolute():
        p = BACKEND_DIR / p
    return p.resolve()


def main():
    parser = argparse.ArgumentParser(description="Enroll registered passenger photos into ArcFace embeddings.")
    parser.add_argument("--min-face-px", type=int, default=40, help="Minimum face width/height in pixels")
    parser.add_argument("--min-blur", type=float, default=15.0, help="Minimum Laplacian sharpness score")
    parser.add_argument("--det-thresh", type=float, default=0.5, help="InsightFace SCRFD detection threshold")
    args = parser.parse_args()

    print("Loading InsightFace (buffalo_l) face analyzer...", flush=True)
    analyzer = create_face_analyzer(det_size=(640, 640), det_thresh=args.det_thresh)

    orig_cwd = os.getcwd()
    try:
        if str(BACKEND_DIR) not in sys.path:
            sys.path.insert(0, str(BACKEND_DIR))
        os.chdir(BACKEND_DIR)
        from app.database import SessionLocal
        from app.models import User

        db = SessionLocal()
        try:
            passengers = db.query(User).filter(User.role == "passenger").order_by(User.id).all()
        finally:
            db.close()
    finally:
        os.chdir(orig_cwd)

    print(f"Found {len(passengers)} passenger account(s) in database.")

    embeddings: list[np.ndarray] = []
    records: list[dict] = []
    skipped: list[dict] = []

    for user in passengers:
        if not user.photo_path:
            skipped.append({
                "passenger_id": user.id,
                "name": user.name,
                "photo_path": None,
                "reason": "no photo_path in database",
            })
            continue

        photo_file = resolve_photo(user.photo_path)
        if not photo_file.is_file():
            skipped.append({
                "passenger_id": user.id,
                "name": user.name,
                "photo_path": user.photo_path,
                "reason": f"file not found on disk ({photo_file})",
            })
            continue

        img_bgr = cv2.imread(str(photo_file))
        if img_bgr is None:
            skipped.append({
                "passenger_id": user.id,
                "name": user.name,
                "photo_path": user.photo_path,
                "reason": "unreadable/corrupt image file",
            })
            continue

        # Upscale very small registration images so SCRFD can inspect them properly
        ih, iw = img_bgr.shape[:2]
        scale = 1.0
        if max(iw, ih) < 320:
            scale = 320.0 / max(1, max(iw, ih))
            detect_img = cv2.resize(img_bgr, (int(iw * scale), int(ih * scale)), interpolation=cv2.INTER_CUBIC)
        else:
            detect_img = img_bgr

        faces = analyzer.get(detect_img)
        if not faces:
            skipped.append({
                "passenger_id": user.id,
                "name": user.name,
                "photo_path": user.photo_path,
                "reason": f"no face detected (image {iw}x{ih})",
            })
            continue

        if len(faces) > 1:
            # Check if there is one dominant face and tiny background faces, or genuinely multiple people
            areas = [(f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]) for f in faces]
            biggest_idx = int(np.argmax(areas))
            biggest_area = areas[biggest_idx]
            significant_others = [a for i, a in enumerate(areas) if i != biggest_idx and a > 0.25 * biggest_area]
            if significant_others:
                skipped.append({
                    "passenger_id": user.id,
                    "name": user.name,
                    "photo_path": user.photo_path,
                    "reason": f"multiple faces detected ({len(faces)}); registration photo must show 1 person",
                })
                continue
            face = faces[biggest_idx]
        else:
            face = faces[0]

        fx1, fy1, fx2, fy2 = [int(round(v / scale)) for v in face.bbox]
        fw, fh = max(0, fx2 - fx1), max(0, fy2 - fy1)
        if min(fw, fh) < args.min_face_px:
            skipped.append({
                "passenger_id": user.id,
                "name": user.name,
                "photo_path": user.photo_path,
                "reason": f"face too small ({fw}x{fh}px < {args.min_face_px}px)",
            })
            continue

        crop = img_bgr[max(0, fy1):min(ih, fy2), max(0, fx1):min(iw, fx2)]
        blur = compute_blur_score(crop)
        if blur < args.min_blur:
            skipped.append({
                "passenger_id": user.id,
                "name": user.name,
                "photo_path": user.photo_path,
                "reason": f"photo too blurry (Laplacian={blur:.1f} < {args.min_blur})",
            })
            continue

        emb = np.asarray(face.normed_embedding, dtype=np.float32)
        norm = float(np.linalg.norm(emb))
        if norm <= 1e-6 or not np.isfinite(emb).all():
            skipped.append({
                "passenger_id": user.id,
                "name": user.name,
                "photo_path": user.photo_path,
                "reason": "invalid embedding vector",
            })
            continue
        emb = emb / norm
        frontal = compute_frontal_score(getattr(face, "kps", None))

        embeddings.append(emb)
        records.append({
            "passenger_id": int(user.id),
            "name": user.name,
            "email": user.email.lower(),
            "photo_path": user.photo_path,
            "img_size": [iw, ih],
            "face_size": [fw, fh],
            "det_score": round(float(face.det_score), 4),
            "blur_score": round(blur, 2),
            "frontal_score": round(frontal, 3),
        })

    EMBEDDINGS_NPY.parent.mkdir(parents=True, exist_ok=True)
    matrix = np.vstack(embeddings).astype(np.float32) if embeddings else np.zeros((0, 512), dtype=np.float32)
    np.save(str(EMBEDDINGS_NPY), matrix, allow_pickle=False)

    meta_payload = {
        "model": "insightface_buffalo_l_arcface",
        "embedding_dim": 512,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "enrolled_count": len(records),
        "skipped_count": len(skipped),
        "passengers": records,
        "skipped": skipped,
    }
    with EMBEDDINGS_META.open("w", encoding="utf-8") as fh:
        json.dump(meta_payload, fh, indent=2)

    print("\n" + "=" * 60)
    print("ENROLMENT SUMMARY")
    print("=" * 60)
    print(f"Enrolled: {len(records)} passenger(s)")
    for r in records:
        print(
            f"  [OK] id={r['passenger_id']} ({r['name']}) | face={r['face_size'][0]}x{r['face_size'][1]}px "
            f"| det={r['det_score']:.2f} | blur={r['blur_score']:.1f} | frontal={r['frontal_score']:.2f}"
        )
    print(f"Skipped:  {len(skipped)} photo(s)")
    for s in skipped:
        print(f"  [SKIP] id={s['passenger_id']} ({s['name']}) | {s['photo_path']} | {s['reason']}")
    print(f"\nSaved embeddings to: {EMBEDDINGS_NPY.relative_to(ROOT)}")
    print(f"Saved index to:      {EMBEDDINGS_META.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
