import os, secrets, shutil, uuid
from datetime import date, datetime, time
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import or_
from sqlalchemy.orm import Session
from ..config import settings
from ..deps import get_db, require_roles
from ..models import AuditLog, Ticket, User
from ..photo_quality import photo_problems
from ..schemas import PassengerBrief, StaffTicketCreate, TicketOut, TokenOut
from ..security import create_token, hash_password, verify_password
from ..services import audit, create_ticket
from ..validators import COUNTER_DOMAIN, clean_email, clean_phone

router = APIRouter(prefix="/staff", tags=["counter staff"])
staff_only = require_roles("staff")


def _brief(u: User) -> PassengerBrief:
    placeholder = u.email.endswith(COUNTER_DOMAIN)
    return PassengerBrief(id=u.id, passenger_code=u.passenger_code, name=u.name, phone=u.phone,
                          email=None if placeholder else u.email,
                          registered_at_counter=u.created_by_staff_id is not None,
                          has_photo=bool(u.photo_path))


def _local_day_start_utc() -> datetime:
    """Midnight today (local time) expressed in UTC, because created_at is stored in UTC."""
    offset = datetime.now() - datetime.utcnow()
    return datetime.combine(date.today(), time.min) - offset


@router.post("/login", response_model=TokenOut)
def staff_login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username.strip().lower()).first()
    if not user or user.role != "staff" or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Wrong staff email or password")
    audit(db, user, "LOGIN")
    db.commit()
    return TokenOut(access_token=create_token(user.id, user.role), user=user)


@router.get("/summary")
def summary(db: Session = Depends(get_db), staff: User = Depends(staff_only)):
    rows = db.query(Ticket).filter(Ticket.booked_by_staff_id == staff.id,
                                   Ticket.created_at >= _local_day_start_utc()).all()
    return {"tickets_today": len(rows), "cash_today": round(sum(t.fare for t in rows), 2),
            "printed_today": sum(1 for t in rows if t.delivery == "print")}


@router.get("/passengers", response_model=list[PassengerBrief])
def search_passengers(q: str, db: Session = Depends(get_db), staff: User = Depends(staff_only)):
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(400, "Type at least 2 characters to search.")
    like = f"%{q}%"
    rows = (db.query(User).filter(User.role == "passenger", User.is_verified == True,  # noqa: E712
                                  or_(User.name.ilike(like), User.email.ilike(like),
                                      User.phone.like(like), User.passenger_code.ilike(like)))
            .order_by(User.name).limit(10).all())
    return [_brief(u) for u in rows]


@router.get("/passengers/{passenger_id}", response_model=PassengerBrief)
def get_passenger(passenger_id: int, db: Session = Depends(get_db), staff: User = Depends(staff_only)):
    u = db.get(User, passenger_id)
    if not u or u.role != "passenger":
        raise HTTPException(404, "Passenger not found")
    return _brief(u)


@router.get("/passengers/{passenger_id}/photo")
def passenger_photo(passenger_id: int, db: Session = Depends(get_db), staff: User = Depends(staff_only)):
    u = db.get(User, passenger_id)
    if not u or u.role != "passenger" or not u.photo_path or not os.path.exists(u.photo_path):
        raise HTTPException(404, "No photo")
    return FileResponse(u.photo_path)


@router.post("/passengers", response_model=PassengerBrief)
def register_passenger(
    name: str = Form(...), phone: str = Form(...), email: str = Form(""),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db), staff: User = Depends(staff_only),
):
    """Walk-in registration. The staff member checks the passenger's identity in person,
    so no email code is needed. A photo is mandatory for face matching."""
    name = name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Please enter the passenger's full name.")
    try:
        phone = clean_phone(phone)
        email = clean_email(email) if email.strip() else f"{phone}{COUNTER_DOMAIN}"
    except ValueError as e:
        raise HTTPException(422, str(e))
    if photo.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(400, "Photo must be JPEG or PNG")
    if db.query(User).filter(User.phone == phone, User.is_verified == True).first():  # noqa: E712
        raise HTTPException(400, "This phone number is already registered. Search for the passenger instead.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(400, "This email is already registered. Search for the passenger instead.")

    folder = os.path.join(settings.upload_dir, "photos")
    os.makedirs(folder, exist_ok=True)
    ext = "png" if photo.content_type == "image/png" else "jpg"
    path = os.path.join(folder, f"{uuid.uuid4().hex}.{ext}")
    with open(path, "wb") as f:
        shutil.copyfileobj(photo.file, f)
    if os.path.getsize(path) > 5 * 1024 * 1024:
        os.remove(path)
        raise HTTPException(400, "Photo must be smaller than 5 MB")
    problems = photo_problems(path)
    if problems:
        os.remove(path)
        raise HTTPException(422, "Photo not accepted: " + " ".join(problems))

    user = User(name=name, email=email, phone=phone, photo_path=path, role="passenger",
                is_verified=True, created_by_staff_id=staff.id,
                password_hash=hash_password(secrets.token_urlsafe(24)))  # unusable until they reset it
    db.add(user)
    db.flush()
    user.passenger_code = f"SR-P-{10000 + user.id}"
    audit(db, staff, "REGISTER_PASSENGER", user.id, None, f"{user.passenger_code} {name}")
    db.commit()
    db.refresh(user)
    return _brief(user)


@router.post("/tickets", response_model=TicketOut)
def book_for_passenger(data: StaffTicketCreate, db: Session = Depends(get_db),
                       staff: User = Depends(staff_only)):
    if not data.cash_received:
        raise HTTPException(400, "Confirm that the cash payment has been received before issuing the ticket.")
    passenger = db.get(User, data.passenger_id)
    if not passenger or passenger.role != "passenger" or not passenger.is_verified:
        raise HTTPException(404, "Passenger not found. The passenger must be registered first.")
    if not passenger.photo_path:
        raise HTTPException(400, "This passenger has no photo on file.")
    ticket = create_ticket(db, passenger=passenger, train_id=data.train_id, source=data.source,
                           destination=data.destination, journey_date=data.journey_date,
                           travel_class=data.travel_class, ticket_type=data.ticket_type,
                           consent_gps=False,   # the passenger agrees later in the app; printed tickets never track
                           booked_by=staff, payment_mode="cash", delivery=data.delivery,
                           second_train_id=data.second_train_id, change_station=data.change_station)
    audit(db, staff, "BOOK_TICKET", passenger.id, ticket.id,
          f"{ticket.ticket_code} {ticket.source}-{ticket.destination} Rs.{ticket.fare} cash, delivery={data.delivery}")
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("/bookings")
def bookings(limit: int = 50, db: Session = Depends(get_db), staff: User = Depends(staff_only)):
    tickets = (db.query(Ticket).filter(Ticket.booked_by_staff_id == staff.id)
               .order_by(Ticket.id.desc()).limit(min(limit, 200)).all())
    people = {u.id: u for u in db.query(User).filter(User.id.in_({t.passenger_id for t in tickets} or {0})).all()}
    return [{
        "ticket_id": t.id, "ticket_code": t.ticket_code,
        "passenger_name": people[t.passenger_id].name if t.passenger_id in people else "",
        "passenger_code": people[t.passenger_id].passenger_code if t.passenger_id in people else "",
        "route": f"{t.source} to {t.destination}", "fare": t.fare,
        "payment_mode": t.payment_mode, "payment_status": t.payment_status,
        "delivery": t.delivery, "staff_name": staff.name, "created_at": t.created_at,
    } for t in tickets]


@router.get("/audit")
def audit_log(limit: int = 100, db: Session = Depends(get_db), staff: User = Depends(staff_only)):
    rows = (db.query(AuditLog).filter(AuditLog.staff_id == staff.id)
            .order_by(AuditLog.id.desc()).limit(min(limit, 300)).all())
    return [{"id": r.id, "action": r.action, "details": r.details, "passenger_id": r.passenger_id,
             "ticket_id": r.ticket_id, "created_at": r.created_at} for r in rows]
