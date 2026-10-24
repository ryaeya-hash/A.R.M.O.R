from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..deps import get_db, get_current_user, require_roles
from ..models import Train, Ticket, GateLog, User
from ..schemas import TrainOut, TicketCreate, TicketOut, GateEvent

router = APIRouter(tags=["tickets"])
CLASS_MULT = {"general": 1.0, "sleeper": 1.5, "ac": 2.5}

@router.get("/trains", response_model=list[TrainOut])
def list_trains(source: str | None = None, destination: str | None = None,
                db: Session = Depends(get_db)):
    q = db.query(Train)
    if source:
        q = q.filter(Train.source.ilike(source))
    if destination:
        q = q.filter(Train.destination.ilike(destination))
    return q.all()

@router.post("/tickets", response_model=TicketOut)
def book_ticket(data: TicketCreate, db: Session = Depends(get_db),
                user: User = Depends(require_roles("passenger"))):
    train = db.get(Train, data.train_id)
    if not train:
        raise HTTPException(404, "Train not found")
    fare = train.base_fare * CLASS_MULT[data.travel_class] * (2 if data.ticket_type == "return" else 1)

    ticket = Ticket(passenger_id=user.id, train_id=train.id, source=data.source,
                    destination=data.destination, journey_date=data.journey_date,
                    travel_class=data.travel_class, ticket_type=data.ticket_type,
                    fare=round(fare, 2), payment_status="paid", payment_mode="online")
    db.add(ticket)
    db.flush()
    ticket.ticket_code = f"SR-T-{50000 + ticket.id}"
    db.add(GateLog(passenger_id=user.id, ticket_id=ticket.id, train_id=train.id,
                   station=data.source, event="BOOKING",
                   latitude=data.latitude, longitude=data.longitude))
    db.commit()
    db.refresh(ticket)
    return ticket

@router.get("/tickets/me", response_model=list[TicketOut])
def my_tickets(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.query(Ticket).filter(Ticket.passenger_id == user.id).order_by(Ticket.id.desc()).all()

@router.post("/gps/log")
def log_gate_event(data: GateEvent, db: Session = Depends(get_db),
                   user: User = Depends(require_roles("passenger"))):
    """Called by the app when the passenger enters/exits a station. Module 2 reads gate_logs."""
    db.add(GateLog(passenger_id=user.id, **data.model_dump()))
    db.commit()
    return {"status": "logged"}
