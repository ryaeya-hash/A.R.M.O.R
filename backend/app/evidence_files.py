"""Resolve evidence paths consistently regardless of the server's working directory."""
from pathlib import Path
import re


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def display_demo_coach(coach: str | None, notes: str | None) -> str:
    """Replace placeholder coach labels in the sample clips with configured demo coaches."""
    value = (coach or "").strip()
    if value and value.lower() not in {"unknown", "unknown coach", "coach unknown", "n/a"}:
        return value
    camera = next((part.split("=", 1)[1].strip() for part in (notes or "").split(";")
                   if part.strip().lower().startswith("camera=")), "")
    match = re.search(r"demo\s+(\d+)", camera, re.IGNORECASE)
    if match:
        return "Coach 11" if int(match.group(1)) % 2 else "Coach 16"
    return "Coach 11"


def resolve_evidence_file(raw_path: str | None) -> Path | None:
    if not raw_path:
        return None
    path = Path(raw_path)
    candidates = [path] if path.is_absolute() else [Path.cwd() / path, BACKEND_ROOT / path]
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
            if resolved.is_file():
                return resolved
        except OSError:
            continue
    return None


def browser_video_file(source: Path) -> Path:
    """Return a browser-friendly WebM copy for OpenCV's mp4v evidence clips."""
    if source.suffix.lower() == ".webm":
        return source
    target = source.with_name(f"{source.stem}.browser.webm")
    try:
        if target.is_file() and target.stat().st_mtime >= source.stat().st_mtime:
            return target
    except OSError:
        pass

    try:
        import cv2
    except ImportError:
        return source

    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        capture.release()
        return source
    source_fps = capture.get(cv2.CAP_PROP_FPS)
    source_fps = source_fps if source_fps and source_fps > 0 else 25.0
    fps = min(source_fps, 8.0)
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if width <= 0 or height <= 0:
        capture.release()
        return source

    scale = min(1.0, 480.0 / width)
    output_size = (max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2))
    temporary = target.with_name(f"{target.stem}.tmp.webm")
    try:
        temporary.unlink(missing_ok=True)
    except OSError:
        pass
    writer = cv2.VideoWriter(str(temporary), cv2.VideoWriter_fourcc(*"VP80"), fps, output_size)
    if not writer.isOpened():
        capture.release()
        writer.release()
        return source
    try:
        frame_index = 0
        frame_step = max(1, round(source_fps / fps))
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if frame_index % frame_step == 0:
                if output_size != (width, height):
                    frame = cv2.resize(frame, output_size, interpolation=cv2.INTER_AREA)
                writer.write(frame)
            frame_index += 1
    finally:
        capture.release()
        writer.release()
    try:
        if temporary.is_file() and temporary.stat().st_size > 1000:
            temporary.replace(target)
            return target
    except OSError:
        pass
    try:
        temporary.unlink(missing_ok=True)
    except OSError:
        pass
    return source


def synthetic_camera_feed(camera: dict, cache_dir: Path) -> Path | None:
    """Create and cache a privacy-safe synthetic WebM loop when real CCTV files are absent."""
    cam_id = re.sub(r"[^A-Za-z0-9_-]+", "_", camera.get("id", "cam"))
    target = cache_dir / f"{cam_id}.webm"
    try:
        if target.is_file() and target.stat().st_size > 1000:
            return target
    except OSError:
        pass

    try:
        import cv2
        import numpy as np
    except ImportError:
        return None

    cache_dir.mkdir(parents=True, exist_ok=True)
    temp = cache_dir / f"{cam_id}.tmp.webm"
    w, h, fps = 480, 270, 8.0
    writer = cv2.VideoWriter(str(temp), cv2.VideoWriter_fourcc(*"VP80"), fps, (w, h))
    if not writer.isOpened():
        writer.release()
        return None

    coach_label = f"{camera.get('coach', 'Coach')} | {camera.get('type', '')}"
    pos_label = str(camera.get("position", "Camera"))
    try:
        for i in range(32):
            frame = np.full((h, w, 3), (22, 30, 46), dtype=np.uint8)
            # Coach floor & doorway grid lines
            cv2.rectangle(frame, (0, 200), (w, h), (38, 48, 66), -1)
            cv2.line(frame, (0, 200), (w, 200), (70, 90, 120), 1)
            cv2.rectangle(frame, (340, 48), (455, 200), (32, 44, 64), 2)

            # Animated synthetic passenger silhouette + tracking box
            px = 60 + ((i * 9) % 300)
            cv2.rectangle(frame, (px, 95), (px + 44, 210), (55, 130, 80), -1)
            cv2.circle(frame, (px + 22, 78), 14, (190, 170, 150), -1)
            cv2.rectangle(frame, (px - 4, 58), (px + 48, 214), (40, 220, 110), 2)
            cv2.putText(frame, "Track 1 (Demo)", (px - 4, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (40, 220, 110), 1, cv2.LINE_AA)

            # Top HUD overlay
            cv2.rectangle(frame, (0, 0), (w, 34), (10, 20, 38), -1)
            cv2.putText(frame, f"HSD0800 | {coach_label}"[:52], (10, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(frame, f"{pos_label} | SYNTHETIC PREVIEW"[:55], (10, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (180, 210, 255), 1, cv2.LINE_AA)
            cv2.circle(frame, (w - 18, 16), 5, (0, 210, 90), -1)
            writer.write(frame)
    finally:
        writer.release()

    try:
        if temp.is_file() and temp.stat().st_size > 1000:
            temp.replace(target)
            return target
        temp.unlink(missing_ok=True)
    except OSError:
        pass
    return None
