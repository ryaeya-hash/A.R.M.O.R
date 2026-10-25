from datetime import date, datetime, time, timedelta
from fastapi import HTTPException
from sqlalchemy.orm import Session
from .locals_data import fare, fmt
from .models import AuditLog, Ticket, Train, TrainStop, User


def audit(db: Session, staff: User, action: str, passenger_id: int | None = None,
          ticket_id: int | None = None, details: str = "") -> None:
    db.add(AuditLog(staff_id=staff.id, action=action, passenger_id=passenger_id,
                    ticket_id=ticket_id, details=details))


def create_ticket(db: Session, *, passenger: User, train_id: int, source: str, destination: str,
                  journey_date: date, travel_class: str, ticket_type: str, consent_gps: bool,
                  booked_by: User | None, payment_mode: str, delivery: str) -> Ticket:
    """Shared by online booking and counter booking. Validates, prices, sets validity. Caller commits."""
    train = db.get(Train, train_id)
    if not train or not train.line:
        raise HTTPException(404, "Train not found")

    stops = {s.station: s for s in db.query(TrainStop).filter(
        TrainStop.train_id == train.id, TrainStop.station.in_([source, destination])).all()}
    if source not in stops or destination not in stops:
        raise HTTPException(400, "This train does not stop at both stations.")
    src, dst = stops[source], stops[destination]
    if src.seq >= dst.seq:
        raise HTTPException(400, "This train runs in the opposite direction.")

    today = date.today()
    if not (today <= journey_date <= today + timedelta(days=1)):
        raise HTTPException(400, "Tickets can be booked for today or tomorrow only.")

    midnight = datetime.combine(journey_date, time(0, 0))
    dep_dt = midnight + timedelta(minutes=src.minute)
    arr_dt = midnight + timedelta(minutes=dst.minute)
    now = datetime.now()
    if dep_dt < now - timedelta(minutes=5):
        raise HTTPException(400, "This train has already departed. Please pick a later one.")

    valid_from = max(now, dep_dt - timedelta(hours=1))
    one_way = fare(train.line, source, destination, travel_class)
    if ticket_type == "return":
        valid_until = max(arr_dt + timedelta(minutes=30), datetime.combine(journey_date, time(23, 59, 59)))
        price = one_way * 2
    else:
        valid_until = arr_dt + timedelta(minutes=30)
        price = one_way

    ticket = Ticket(passenger_id=passenger.id, train_id=train.id, line=train.line,
                    source=source, destination=destination, journey_date=journey_date,
                    dep_time=fmt(src.minute), arr_time=fmt(dst.minute),
                    travel_class=travel_class, ticket_type=ticket_type, fare=price,
                    payment_status="paid", payment_mode=payment_mode, delivery=delivery,
                    booked_by_staff_id=booked_by.id if booked_by else None,
                    valid_from=valid_from, valid_until=valid_until, consent_gps=consent_gps)
    db.add(ticket)
    db.flush()
    ticket.ticket_code = f"SR-T-{50000 + ticket.id}"
    return ticket
