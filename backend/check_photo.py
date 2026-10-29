"""Try the photo quality check on any picture file.
Usage (backend folder, venv active):   python check_photo.py path/to/photo.jpg
Prints what the camera screen would say, plus the measured numbers
(handy if you want to adjust the limits at the top of app/photo_quality.py)."""
import sys
from app.photo_quality import analyse_bytes

if len(sys.argv) < 2:
    print("Usage: python check_photo.py path/to/photo.jpg")
    sys.exit(1)
with open(sys.argv[1], "rb") as f:
    r = analyse_bytes(f.read())
print("ACCEPTED" if r["ok"] else "REJECTED")
for m in r["issues"]:
    print(" -", m)
print({k: v for k, v in r.items() if k not in ("ok", "issues")})
