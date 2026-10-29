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
                  booked_by: User | None, payment_mode: str, delivery: str,
                  second_train_id: int | None = None, change_station: str | None = None) -> Ticket:
    """Shared by online booking and counter booking. Validates, prices, sets validity. Caller commits."""
    train = db.get(Train, train_id)
    if not train or not train.line:
        raise HTTPException(404, "Train not found")

    stops = {s.station: s for s in db.query(TrainStop).filter(
        TrainStop.train_id == train.id, TrainStop.station.in_([source, destination])).all()}
    second_train = None
    second_src = second_dst = None
    if second_train_id is not None:
        if ticket_type == "return":
            raise HTTPException(400, "A through-ticket is currently one-way. Book a separate return ticket.")
        if not change_station:
            raise HTTPException(400, "Choose the interchange station for a through-ticket.")
        second_train = db.get(Train, second_train_id)
        if not second_train or second_train.id == train.id:
            raise HTTPException(404, "Second train not found")
        leg1 = {s.station: s for s in db.query(TrainStop).filter(
            TrainStop.train_id == train.id, TrainStop.station.in_([source, change_station])).all()}
        leg2 = {s.station: s for s in db.query(TrainStop).filter(
            TrainStop.train_id == second_train.id, TrainStop.station.in_([change_station, destination])).all()}
        if source not in leg1 or change_station not in leg1 or change_station not in leg2 or destination not in leg2:
            raise HTTPException(400, "The selected trains do not cover both legs through that interchange.")
        src, change1 = leg1[source], leg1[change_station]
        second_src, second_dst = leg2[change_station], leg2[destination]
        if src.seq >= change1.seq or second_src.seq >= second_dst.seq:
            raise HTTPException(400, "One of the selected trains runs in the opposite direction.")
        if train.line == second_train.line:
            raise HTTPException(400, "A through-ticket must change to a different line.")
        if not (5 <= second_src.minute - change1.minute <= 45):
            raise HTTPException(400, "Allow 5 to 45 minutes to change trains at the interchange.")
        dst = second_dst
    else:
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
    # AC trains have one AC fare for every class
    one_way = (fare(train.line, source, change_station, travel_class, train.service_type) +
               fare(second_train.line, change_station, destination, travel_class, second_train.service_type)
               if second_train else fare(train.line, source, destination, travel_class, train.service_type))
    if ticket_type == "return":
        valid_until = max(arr_dt + timedelta(minutes=30), datetime.combine(journey_date, time(23, 59, 59)))
        price = one_way * 2
    else:
        valid_until = arr_dt + timedelta(minutes=60)
        price = one_way

    ticket = Ticket(passenger_id=passenger.id, train_id=train.id,
                    second_train_id=second_train.id if second_train else None,
                    line=f"{train.line} + {second_train.line}" if second_train else train.line,
                    source=source, destination=destination, journey_date=journey_date,
                    dep_time=fmt(src.minute), arr_time=fmt(dst.minute),
                    change_station=change_station,
                    second_dep_time=fmt(second_src.minute) if second_src else None,
                    second_arr_time=fmt(second_dst.minute) if second_dst else None,
                    travel_class=travel_class, ticket_type=ticket_type, fare=price,
                    payment_status="paid", payment_mode=payment_mode, delivery=delivery,
                    booked_by_staff_id=booked_by.id if booked_by else None,
                    valid_from=valid_from, valid_until=valid_until, consent_gps=consent_gps)
    db.add(ticket)
    db.flush()
    ticket.ticket_code = f"SR-T-{50000 + ticket.id}"
    return ticket
