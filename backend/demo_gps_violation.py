"""Demo for the Module 2 GPS checks.

Usage (from the backend folder, venv active):
    python demo_gps_violation.py passenger@gmail.com

It creates 5 fake journeys for that (registered, verified) passenger. Each one has made-up
GPS points that wait at a station, ride along the line, then stop and walk about at the exit
station. The GPS check is then run on each:
  1. wrong_station   - boarded at Kalyan, rode past the destination to CSMT (Thane -> Dadar ticket)
  2. late_boarding   - boarded 80 minutes after the ticket became valid
  3. return_expired  - a return ticket for yesterday used today
  4. valid journey   - nothing should be reported
  5. early exit      - Thane -> CSMT ticket, got off at Dadar: no fine, but the ticket is used up
Violations 1-3 become real demo challans for that passenger (you will see them under Challans).
"""
import sys
from datetime import datetime, timedelta

from app.deps import get_db
from app.gps_check import check_ticket, ensure_stations, journey_state, local_to_utc
from app.models import GateLog, Ticket, Train, TrainStop, User
from app.stations_data import STATION_COORDS
from app.violations_db import get_vdb


def open_session(dep):
    g = dep()
    return next(g) if hasattr(g, "__next__") else g


def find_train(db):
    for train in db.query(Train).filter(Train.line == "Central").order_by(Train.id).limit(400):
        stops = {s.station: s for s in db.query(TrainStop).filter(
            TrainStop.train_id == train.id, TrainStop.station.in_(["Thane", "Dadar"]))}
        if len(stops) == 2 and stops["Thane"].seq < stops["Dadar"].seq:
            return train
    return None


def make_ticket(db, passenger, train, ticket_type, journey_date, valid_from, valid_until,
                destination="Dadar"):
    t = Ticket(passenger_id=passenger.id, train_id=train.id, line=train.line, source="Thane",
               destination=destination, journey_date=journey_date, travel_class="second",
               ticket_type=ticket_type, fare=15.0, payment_status="paid", payment_mode="online",
               delivery="online", dep_time="00:00", arr_time="00:00", valid_from=valid_from,
               valid_until=valid_until, consent_gps=True, status="active")
    db.add(t)
    db.flush()
    t.ticket_code = f"SR-T-{50000 + t.id}"
    return t


def add_ping(db, ticket, lat, lon, when):
    db.add(GateLog(passenger_id=ticket.passenger_id, ticket_id=ticket.id, train_id=ticket.train_id,
                   event="PING", latitude=lat, longitude=lon, logged_at=local_to_utc(when)))


def stay(db, ticket, station, start, count=3):
    """Standing or walking about at a station: a ping every 30 seconds, only a few metres apart."""
    lat, lon = STATION_COORDS[station]
    for i in range(count):
        add_ping(db, ticket, lat + 0.0002 * (i % 2), lon, start + timedelta(seconds=30 * i))
    return start + timedelta(seconds=30 * count)


def ride(db, ticket, a, b, start, minutes):
    """Riding a train from station a to b in a straight line: a ping every 30 seconds."""
    (la, oa), (lb, ob) = STATION_COORDS[a], STATION_COORDS[b]
    n = minutes * 2
    for i in range(1, n + 1):
        f = i / n
        add_ping(db, ticket, la + (lb - la) * f, oa + (ob - oa) * f, start + timedelta(seconds=30 * i))
    return start + timedelta(seconds=30 * n)


def show(name, ticket, found, db=None):
    print(f"\n=== {name}  ({ticket.ticket_code}) ===")
    if not found:
        print("  no violation reported")
    for f in found:
        print(f"  VIOLATION {f['type']}: {f['description']}")
    if db is not None:
        st = journey_state(db, ticket)
        if st["ended"]:
            print(f"  journey ended at {st['exit_station']} ({st['kind']}) - ticket is now used up")
        else:
            print("  journey not ended")
    return found


def main():
    if len(sys.argv) < 2:
        print("Usage: python demo_gps_violation.py passenger@gmail.com")
        return
    db, vdb = open_session(get_db), open_session(get_vdb)
    passenger = db.query(User).filter(User.email == sys.argv[1].lower(), User.role == "passenger").first()
    if not passenger:
        print("No passenger with that email. Register one on the website first.")
        return
    train = find_train(db)
    if not train:
        print("No Central line train found. Start the backend once so the sample trains are created.")
        return
    ensure_stations(db)
    now = datetime.now()
    base = now - timedelta(hours=4)
    end = base + timedelta(hours=3)
    today = now.date()

    t1 = make_ticket(db, passenger, train, "single", today, base, end)
    t = stay(db, t1, "Kalyan", base + timedelta(minutes=10))
    t = ride(db, t1, "Kalyan", "CSMT", t, 70)
    stay(db, t1, "CSMT", t, 6)
    db.commit()
    show("1. Boarded at Kalyan and rode past the destination", t1, check_ticket(db, vdb, t1), db)

    t2 = make_ticket(db, passenger, train, "single", today, base, end)
    t = stay(db, t2, "Thane", base + timedelta(minutes=80))
    t = ride(db, t2, "Thane", "Dadar", t, 40)
    stay(db, t2, "Dadar", t, 6)
    db.commit()
    show("2. Late boarding", t2, check_ticket(db, vdb, t2), db)

    yesterday = today - timedelta(days=1)
    y_start = datetime.combine(yesterday, datetime.min.time()) + timedelta(hours=9)
    y_end = datetime.combine(yesterday, datetime.max.time()).replace(microsecond=0)
    t3 = make_ticket(db, passenger, train, "return", yesterday, y_start, y_end)
    lat, lon = STATION_COORDS["Thane"]
    db.add(GateLog(passenger_id=passenger.id, ticket_id=t3.id, train_id=train.id, station="Thane",
                   event="ENTRY", latitude=lat, longitude=lon))
    db.commit()
    show("3. Return ticket used on the wrong day", t3, check_ticket(db, vdb, t3, final=True), db)

    t4 = make_ticket(db, passenger, train, "single", today, base, end)
    t = stay(db, t4, "Thane", base + timedelta(minutes=5))
    t = ride(db, t4, "Thane", "Dadar", t, 38)
    stay(db, t4, "Dadar", t, 6)
    db.commit()
    show("4. Valid journey", t4, check_ticket(db, vdb, t4), db)

    t5 = make_ticket(db, passenger, train, "single", today, base, end, destination="CSMT")
    t = stay(db, t5, "Thane", base + timedelta(minutes=5))
    t = ride(db, t5, "Thane", "Dadar", t, 38)
    stay(db, t5, "Dadar", t, 6)
    db.commit()
    show("5. Ticket to CSMT, got off at Dadar", t5, check_ticket(db, vdb, t5), db)
    print("\nDone. Log in as this passenger and open Challans to see the new fines.")


if __name__ == "__main__":
    main()
