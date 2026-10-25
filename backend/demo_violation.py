"""Create a demo violation + challan for a passenger, with the sample CCTV clip, so you can test the challan screens.

    python demo_violation.py priya.shah77@gmail.com
    python demo_violation.py priya.shah77@gmail.com --days-old 25      (challan issued 25 days ago: shows a late fee)
    python demo_violation.py priya.shah77@gmail.com --type littering --clip my_clip.mp4

The real GPS / CCTV modules report violations through POST /internal/violations instead.
"""
import argparse
import os

from app.challan_logic import FINES, report_violation, save_clip
from app.database import SessionLocal
from app.models import User
from app.violations_db import ViolationSession

DESCRIPTIONS = {
    "ticketless": "Passenger was found travelling in the coach with no ticket on record for this journey.",
    "wrong_station": "Passenger left the train at a station that is not on the ticket.",
    "late_boarding": "Passenger boarded more than one hour after buying the ticket.",
    "return_expired": "Return ticket was used after the day it was valid.",
    "littering": "Passenger was seen throwing waste inside the coach.",
    "wrong_coach": "Passenger travelled in a coach that does not match the ticket class.",
}

ap = argparse.ArgumentParser()
ap.add_argument("email")
ap.add_argument("--type", default="ticketless", choices=list(FINES))
ap.add_argument("--days-old", type=float, default=0)
ap.add_argument("--clip", default=os.path.join(os.path.dirname(__file__), "samples", "sample_clip.mp4"))
a = ap.parse_args()

db, vdb = SessionLocal(), ViolationSession()
try:
    user = db.query(User).filter(User.email == a.email.strip().lower(), User.role == "passenger").first()
    if not user:
        raise SystemExit("No passenger with that email.")
    with open(a.clip, "rb") as f:
        clip_path = save_clip(f, a.clip)
    res = report_violation(
        db, vdb, violation_type=a.type, detected_by="cctv", passenger=user, confidence=0.93,
        train_number="CSU0612", line="Central", coach="C4", station="Thane",
        description=DESCRIPTIONS[a.type], clip_path=clip_path, backdate_days=a.days_old)
    print("Created:", res)
finally:
    db.close()
    vdb.close()
