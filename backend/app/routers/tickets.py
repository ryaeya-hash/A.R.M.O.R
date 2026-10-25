from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session
from ..deps import get_db, get_current_user, require_roles
from ..models import Train, Ticket, GateLog, User
from ..pdf_ticket import build_ticket_pdf
from ..schemas import TrainOut, TicketCreate, TicketOut, GateEvent, LocationPing
from ..services import audit, create_ticket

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
        raise HTTPException(400, "You must agree to share your location until the ticket expires.")
    ticket = create_ticket(db, passenger=user, train_id=data.train_id, source=data.source,
                           destination=data.destination, journey_date=data.journey_date,
                           travel_class=data.travel_class, ticket_type=data.ticket_type,
                           consent_gps=True, booked_by=None, payment_mode="online", delivery="online")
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
    pdf = build_ticket_pdf(ticket, passenger, train.number if train else "", issued_by)
    if user.role == "staff":
        audit(db, user, "PRINT_TICKET", passenger.id, ticket.id, "PDF opened for printing")
        db.commit()
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{ticket.ticket_code}.pdf"'})


@router.post("/gps/ping")
def gps_ping(data: LocationPing, db: Session = Depends(get_db),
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
    db.add(GateLog(passenger_id=user.id, ticket_id=ticket.id, train_id=ticket.train_id,
                   event="PING", latitude=data.latitude, longitude=data.longitude))
    db.commit()
    return {"status": "logged", "valid_until": ticket.valid_until}


@router.post("/gps/log")
def log_gate_event(data: GateEvent, db: Session = Depends(get_db),
                   user: User = Depends(require_roles("passenger"))):
    """Station entry/exit events. Module 2 reads gate_logs."""
    db.add(GateLog(passenger_id=user.id, **data.model_dump()))
    db.commit()
    return {"status": "logged"}
