"""Demo: a passenger switches location sharing off in the middle of a journey -> Rs 10 challan.

Run (the backend does not need to be running):
    python demo_location_off.py SR-P-10001

It creates a demo ticket for that passenger (a Central train, Thane to CSMT) whose train left 45 minutes
ago, stores 3 location points from 40 minutes ago, then runs the check. You will see a Rs 10 challan
under that passenger's Challans, and an "Rs 10" notification. Run it once per demo.
Do not run it just after midnight (the demo ticket uses today's date).
"""
import sys
from datetime import datetime, timedelta

from app.database import SessionLocal
from app.gps_check import local_to_utc, run_sharing_gap_check
from app.models import GateLog, Ticket, Train, User
from app.stations_data import STATION_COORDS
from app.violations_db import ViolationSession


def main():
    if len(sys.argv) < 2:
        print("Usage: python demo_location_off.py SR-P-10001   (the passenger's ID)")
        return
    db, vdb = SessionLocal(), ViolationSession()
    try:
        user = db.query(User).filter(User.passenger_code == sys.argv[1], User.role == "passenger").first()
        if not user:
            print("No passenger with that ID.")
            return
        train = db.query(Train).filter(Train.line == "Central").first()
        if not train:
            print("No trains yet. Start the backend once so the timetable is created.")
            return
        now = datetime.now()
        dep, arr = now - timedelta(minutes=45), now + timedelta(minutes=35)
        ticket = Ticket(
            passenger_id=user.id, train_id=train.id, line="Central", source="Thane", destination="CSMT",
            journey_date=now.date(), travel_class="second", ticket_type="one-way", fare=20.0,
            payment_status="paid", payment_mode="online", delivery="online", consent_gps=True, status="active",
            dep_time=dep.strftime("%H:%M"), arr_time=arr.strftime("%H:%M"),
            valid_from=now - timedelta(minutes=105), valid_until=now + timedelta(minutes=95))
        db.add(ticket)
        db.flush()
        ticket.ticket_code = f"SR-T-{50000 + ticket.id}"
        la, lo = STATION_COORDS["Thane"]
        for i in range(3):   # location shared for one minute, then switched off
            db.add(GateLog(passenger_id=user.id, ticket_id=ticket.id, train_id=train.id, event="PING",
                           latitude=la - 0.004 * i, longitude=lo - 0.004 * i,
                           logged_at=local_to_utc(now - timedelta(minutes=40) + timedelta(seconds=30 * i))))
        db.commit()
        print(f"Created demo ticket {ticket.ticket_code} for {user.name}. Last location was 40 minutes ago.")
        found = run_sharing_gap_check(db, vdb)
        if not found:
            print("No challan was issued (check that this passenger has no other problem).")
        for f in found:
            print("Ticket", f["ticket"], "->", f["result"]["challan_code"], "(Rs 10).", f["description"])
    finally:
        db.close()
        vdb.close()


if __name__ == "__main__":
    main()
