from datetime import datetime, time, timedelta
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session
from ..deps import get_db, get_current_user, require_roles
from ..gps_check import (check_ticket, journey_state, load_stations, record_exit_if_any,
                         scheduled_position, should_stop_sharing, utc_to_local)
from ..models import Train, TrainStop, Ticket, GateLog, User
from ..pdf_ticket import build_ticket_pdf
from ..schemas import TrainOut, TicketCreate, TicketOut, GateEvent, LocationPing
from ..services import audit, create_ticket
from ..violations_db import get_vdb

router = APIRouter(tags=["tickets"])


@router.get("/trains", response_model=list[TrainOut])
def list_trains(source: str | None = None, destination: str | None = None,
                db: Session = Depends(get_db)):
    q = db.query(Train).filter(Train.line.isnot(None))
    if source:
        q = q.filter(Train.source.ilike(source))
    if destination:
        q = q.filter(Train.destination.ilike(destination))
    return q.order_by(Train.id).limit(100).all()


@router.post("/tickets", response_model=TicketOut)
def book_ticket(data: TicketCreate, db: Session = Depends(get_db),
                user: User = Depends(require_roles("passenger"))):
    if not data.consent_gps:
        raise HTTPException(400, "You must agree to share your location while you travel.")
    ticket = create_ticket(db, passenger=user, train_id=data.train_id, source=data.source,
                           destination=data.destination, journey_date=data.journey_date,
                           travel_class=data.travel_class, ticket_type=data.ticket_type,
                           consent_gps=True, booked_by=None, payment_mode="online", delivery="online",
                           second_train_id=data.second_train_id, change_station=data.change_station)
    db.add(GateLog(passenger_id=user.id, ticket_id=ticket.id, train_id=ticket.train_id,
                   station=data.source, event="BOOKING",
                   latitude=data.latitude, longitude=data.longitude))
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("/tickets/me", response_model=list[TicketOut])
def my_tickets(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.query(Ticket).filter(Ticket.passenger_id == user.id).order_by(Ticket.id.desc()).all()


@router.get("/tickets/active", response_model=list[TicketOut])
def active_tickets(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Tickets valid now or later. The app shares GPS only while one is valid and the passenger agreed."""
    now = datetime.now()
    return (db.query(Ticket)
            .filter(Ticket.passenger_id == user.id, Ticket.status == "active",
                    Ticket.valid_until.isnot(None), Ticket.valid_until >= now)
            .order_by(Ticket.valid_from).all())


@router.post("/tickets/{ticket_id}/consent", response_model=TicketOut)
def give_consent(ticket_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("passenger"))):
    """Passenger agrees to location sharing for a ticket that a counter booked for them."""
    ticket = db.get(Ticket, ticket_id)
    if not ticket or ticket.passenger_id != user.id:
        raise HTTPException(404, "Ticket not found")
    if ticket.delivery == "print":
        raise HTTPException(400, "Printed tickets do not use location sharing.")
    ticket.consent_gps = True
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("/tickets/{ticket_id}/pdf")
def ticket_pdf(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ticket = db.get(Ticket, ticket_id)
    if not ticket or (user.role == "passenger" and ticket.passenger_id != user.id):
        raise HTTPException(404, "Ticket not found")
    passenger = db.get(User, ticket.passenger_id)
    train = db.get(Train, ticket.train_id)
    issued_by = None
    if ticket.booked_by_staff_id:
        staff = db.get(User, ticket.booked_by_staff_id)
        issued_by = staff.name if staff else None
    second_train = db.get(Train, ticket.second_train_id) if ticket.second_train_id else None
    pdf = build_ticket_pdf(ticket, passenger, train.number if train else "", issued_by,
                           second_train.number if second_train else "")
    if user.role == "staff":
        audit(db, user, "PRINT_TICKET", passenger.id, ticket.id, "PDF opened for printing")
        db.commit()
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{ticket.ticket_code}.pdf"'})


@router.get("/tickets/{ticket_id}/live")
def live_trip(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Data for the live map: the route, where the train should be by the timetable,
    the passenger's own latest GPS point, where sharing started and ended, and whether the journey has ended."""
    ticket = db.get(Ticket, ticket_id)
    if not ticket or (user.role == "passenger" and ticket.passenger_id != user.id):
        raise HTTPException(404, "Ticket not found")
    stops1 = db.query(TrainStop).filter(TrainStop.train_id == ticket.train_id).order_by(TrainStop.seq).all()
    by_name1 = {s.station: s for s in stops1}
    src = by_name1.get(ticket.source)
    if not src:
        raise HTTPException(404, "Route not found for this ticket.")
    if ticket.second_train_id:
        change1, second_src, dst = by_name1.get(ticket.change_station), None, None
        stops2 = db.query(TrainStop).filter(TrainStop.train_id == ticket.second_train_id).order_by(TrainStop.seq).all()
        by_name2 = {s.station: s for s in stops2}
        second_src, dst = by_name2.get(ticket.change_station), by_name2.get(ticket.destination)
        if not change1 or not second_src or not dst:
            raise HTTPException(404, "Through-ticket route not found.")
        selected_stops = [s for s in stops1 if src.seq <= s.seq <= change1.seq]
        selected_stops += [s for s in stops2 if second_src.seq < s.seq <= dst.seq]
    else:
        dst = by_name1.get(ticket.destination)
        if not dst:
            raise HTTPException(404, "Route not found for this ticket.")
        selected_stops = [s for s in stops1 if src.seq <= s.seq <= dst.seq]
    coords = load_stations(db)
    midnight = datetime.combine(ticket.journey_date, time(0, 0))
    now = datetime.now()
    route = []
    for s in selected_stops:
        if s.station in coords:
            la, lo = coords[s.station]
            route.append({"name": s.station, "lat": la, "lon": lo, "t": midnight + timedelta(minutes=s.minute)})
    pos, status, next_station = scheduled_position(route, now)
    last = (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "PING")
            .order_by(GateLog.logged_at.desc(), GateLog.id.desc()).first())
    me = None
    if last:
        at = utc_to_local(last.logged_at)
        me = {"lat": last.latitude, "lon": last.longitude, "at": at.isoformat(),
              "seconds_ago": int((now - at).total_seconds())}

    # Where location sharing started: the place the passenger booked from
    # (or, for counter bookings, their first shared point).
    started = None
    booking = (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "BOOKING")
               .order_by(GateLog.id).first())
    if booking and booking.latitude is not None and booking.longitude is not None:
        started = {"lat": booking.latitude, "lon": booking.longitude,
                   "at": utc_to_local(booking.logged_at).isoformat()}
    else:
        first_ping = (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "PING")
                      .order_by(GateLog.logged_at, GateLog.id).first())
        if first_ping:
            started = {"lat": first_ping.latitude, "lon": first_ping.longitude,
                       "at": utc_to_local(first_ping.logged_at).isoformat()}

    # Where location sharing ended: where the passenger got off.
    ended = None
    exit_row = (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "EXIT")
                .order_by(GateLog.id.desc()).first())
    if exit_row and exit_row.latitude is not None and exit_row.longitude is not None:
        ended = {"lat": exit_row.latitude, "lon": exit_row.longitude, "station": exit_row.station,
                 "at": utc_to_local(exit_row.logged_at).isoformat()}

    return {
        "ticket_code": ticket.ticket_code, "source": ticket.source, "destination": ticket.destination,
        "line": ticket.line, "journey_date": ticket.journey_date,
        "route": [{"name": r["name"], "lat": r["lat"], "lon": r["lon"], "time": r["t"].strftime("%H:%M"),
                   "passed": r["t"] <= now} for r in route],
        "train": pos, "schedule_status": status, "next_station": next_station,
        "me": me, "started": started, "ended": ended, "journey": journey_state(db, ticket),
    }


def _run_checks(db: Session, vdb: Session, ticket: Ticket) -> None:
    """The automatic GPS check. Runs on every location point, so a violation is reported as soon as
    it can be seen (boarding at a wrong station about a minute after reaching it, travelling past the
    destination, getting off). Nothing is reported twice. A failure here must never break location sharing."""
    try:
        check_ticket(db, vdb, ticket)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        print("GPS check failed:", exc)


@router.post("/gps/ping")
def gps_ping(data: LocationPing, db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
             user: User = Depends(require_roles("passenger"))):
    """Live location while a ticket is valid. Module 2 reads these from gate_logs."""
    ticket = db.get(Ticket, data.ticket_id)
    if not ticket or ticket.passenger_id != user.id:
        raise HTTPException(404, "Ticket not found")
    if not ticket.consent_gps:
        raise HTTPException(403, "Location sharing was not agreed for this ticket.")
    now = datetime.now()
    if not ticket.valid_until or now > ticket.valid_until:
        raise HTTPException(410, "Ticket validity ended. Location sharing has stopped.")
    if ticket.valid_from and now < ticket.valid_from:
        return {"status": "not_started"}
    # Once the passenger has got off and is about 100 m from the station, sharing stops: the point is NOT stored.
    if should_stop_sharing(db, ticket, data.latitude, data.longitude):
        raise HTTPException(410, "Your journey has ended. Location sharing has stopped.")
    db.add(GateLog(passenger_id=user.id, ticket_id=ticket.id, train_id=ticket.train_id,
                   event="PING", latitude=data.latitude, longitude=data.longitude))
    db.commit()
    record_exit_if_any(db, ticket)
    _run_checks(db, vdb, ticket)
    return {"status": "logged", "valid_until": ticket.valid_until}


@router.post("/gps/log")
def log_gate_event(data: GateEvent, db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
                   user: User = Depends(require_roles("passenger"))):
    """Station entry/exit events. Module 2 reads gate_logs."""
    db.add(GateLog(passenger_id=user.id, **data.model_dump()))
    db.commit()
    ticket_id = getattr(data, "ticket_id", None)
    ticket = db.get(Ticket, ticket_id) if ticket_id else None
    if ticket and ticket.passenger_id == user.id:
        _run_checks(db, vdb, ticket)
    return {"status": "logged"}
