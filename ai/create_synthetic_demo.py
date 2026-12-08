"""Create a synthetic, privacy-safe demo dataset (no real faces or private CCTV).

Generates:
  - ai/demo_synthetic/synthetic_passenger.png (simple drawn placeholder portrait)
  - ai/demo_synthetic/synthetic_clip.mp4 (short 3-second synthetic video)
  - ai/demo_synthetic/synthetic_manifest.json (uses fake @example.com account)

All generated media stays git-ignored (*.png/*.mp4 in demo_synthetic/ or *.mp4).
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np


AI_DIR = Path(__file__).resolve().parent
OUT_DIR = AI_DIR / "demo_synthetic"


def make_placeholder_portrait(path: Path):
    img = np.full((360, 360, 3), (235, 240, 245), dtype=np.uint8)
    cv2.circle(img, (180, 145), 70, (195, 165, 145), -1)
    cv2.ellipse(img, (180, 310), (110, 85), 0, 180, 360, (60, 95, 145), -1)
    cv2.circle(img, (155, 132), 7, (40, 40, 40), -1)
    cv2.circle(img, (205, 132), 7, (40, 40, 40), -1)
    cv2.ellipse(img, (180, 168), (22, 10), 0, 10, 170, (90, 60, 60), 2)
    cv2.putText(img, "SYNTHETIC DEMO", (75, 340), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.imwrite(str(path), img)


def make_synthetic_video(path: Path):
    w, h, fps = 640, 360, 15.0
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for i in range(45):
        frame = np.full((h, w, 3), (215, 222, 228), dtype=np.uint8)
        cv2.rectangle(frame, (0, 270), (w, h), (160, 165, 170), -1)
        x = 120 + i * 6
        # Moving synthetic person silhouette + dropped small orange litter square
        cv2.rectangle(frame, (x, 100), (x + 70, 280), (50, 110, 60), -1)
        cv2.circle(frame, (x + 35, 80), 22, (190, 160, 140), -1)
        if i >= 12:
            ly = min(285, 180 + (i - 12) * 10)
            cv2.rectangle(frame, (x + 55, ly), (x + 72, ly + 16), (0, 120, 240), -1)
        cv2.putText(frame, f"A.R.M.O.R Synthetic Demo f={i+1}", (15, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (20, 30, 50), 2)
        writer.write(frame)
    writer.release()


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    img_path = OUT_DIR / "synthetic_passenger.png"
    vid_path = OUT_DIR / "synthetic_clip.mp4"
    manifest_path = OUT_DIR / "synthetic_manifest.json"

    make_placeholder_portrait(img_path)
    make_synthetic_video(vid_path)
    manifest = {
        "section": "Harbour",
        "line": "Harbour",
        "station": "Vashi",
        "train_number": "HSD0800",
        "metadata_note": "Synthetic demo clip with fake passenger metadata for offline smoke testing.",
        "profile_emails": ["demo.passenger@example.com"],
        "events": [
            {
                "video": "synthetic_clip.mp4",
                "camera": "Synthetic Door 1",
                "coach": "C1",
                "coach_type": "unknown",
                "outcome": "uncertain",
                "target_email": "",
            }
        ],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Created synthetic demo assets in {OUT_DIR}")


if __name__ == "__main__":
    main()
