"""Checks that a reference photo is a clear, well-framed photo of ONE person's face.

Used live by the camera screen (POST /auth/photo-check) and again when a photo is saved
(registration, counter registration, profile), so a bad photo can never be stored.
Uses OpenCV's built-in face detector (no model download needed).

Limits (be honest about these in the report): this detects that a frontal face is present;
it does not prove the person is live, so a printed photo held to the camera could pass.
"""
import cv2
import numpy as np

MIN_SHORT_SIDE = 240          # pixels
FACE_HEIGHT_MIN = 0.30        # face height / picture height: below this -> "move closer"
FACE_HEIGHT_MAX = 0.75        # above this -> "move back"
CENTRE_X_TOLERANCE = 0.18     # how far the face centre may be from the middle (fraction of width)
CENTRE_Y_TOLERANCE = 0.20
SHARPNESS_MIN = 45.0          # variance of the Laplacian on the face (lower = blurrier)
BRIGHTNESS_MIN = 70           # average face brightness 0-255
BRIGHTNESS_MAX = 205

_face_detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")


def _result(issues, **metrics):
    return {"ok": not issues, "issues": issues, **metrics}


def analyse_image(img) -> dict:
    h, w = img.shape[:2]
    if min(h, w) < MIN_SHORT_SIDE:
        return _result(["The picture is too small. Use a better camera setting."])

    scale = 640.0 / max(h, w) if max(h, w) > 640 else 1.0
    small = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1 else img
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gh, gw = gray.shape
    faces = _face_detector.detectMultiScale(
        cv2.equalizeHist(gray), scaleFactor=1.1, minNeighbors=6,
        minSize=(int(0.15 * min(gh, gw)),) * 2)
    if len(faces) == 0:
        return _result(["No face found. Look straight at the camera, move closer if you are far away, "
                        "keep your whole face in the oval and make sure there is light on your face."])
    areas = [int(f[2]) * int(f[3]) for f in faces]
    top = areas.index(max(areas))
    biggest = faces[top]
    others = [a for i, a in enumerate(areas) if i != top and a > 0.25 * areas[top]]
    if others:
        return _result(["More than one face found. Only you should be in the picture."])

    x, y, fw, fh = [int(v) for v in biggest]
    issues = []
    ratio = fh / gh
    if ratio < FACE_HEIGHT_MIN:
        issues.append("Move closer to the camera.")
    elif ratio > FACE_HEIGHT_MAX:
        issues.append("Move back a little. Your face is too close.")
    cx, cy = (x + fw / 2) / gw, (y + fh / 2) / gh
    if abs(cx - 0.5) > CENTRE_X_TOLERANCE or abs(cy - 0.48) > CENTRE_Y_TOLERANCE:
        issues.append("Centre your face in the oval.")

    roi = cv2.resize(gray[max(0, y):y + fh, max(0, x):x + fw], (128, 128))
    sharp = float(cv2.Laplacian(roi, cv2.CV_64F).var())
    bright = float(roi.mean())
    if bright < BRIGHTNESS_MIN:
        issues.append("Too dark. Face a light or window.")
    elif bright > BRIGHTNESS_MAX:
        issues.append("Too bright. Move away from the strong light behind or on you.")
    elif sharp < SHARPNESS_MIN:      # a dark picture always looks soft, so say "dark" first
        issues.append("The picture is blurry. Hold still and clean the camera lens.")
    return _result(issues, face_ratio=round(ratio, 2), sharpness=round(sharp, 1), brightness=round(bright, 1))


def analyse_bytes(data: bytes) -> dict:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return _result(["This file is not a readable picture."])
    return analyse_image(img)


def photo_problems(path: str) -> list[str]:
    """Used when a photo has been saved to disk. Empty list = photo accepted."""
    with open(path, "rb") as f:
        return analyse_bytes(f.read())["issues"]
