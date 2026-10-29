import os
import shutil
import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import settings
from ..deps import get_db, get_current_user, require_roles
from ..locals_data import LINES, fare, routes_of
from ..models import AuditLog, Notification, RailPass, User

router = APIRouter(tags=["rail passes"])
PASS_DAYS = {"monthly": 30, "quarterly": 90, "half-yearly": 180}


def _route_fare(line: str, source: str, destination: str, travel_class: str) -> float:
    if line not in LINES or travel_class not in ("second", "first"):
        raise HTTPException(400, "Choose a valid line and class.")
    valid = any(source in r["stations"] and destination in r["stations"]
                and r["stations"].index(source) < r["stations"].index(destination)
                for r in routes_of(line))
    if not valid:
        raise HTTPException(400, "The pass route must follow one sample line in the correct direction.")
    return float(fare(line, source, destination, travel_class))


def _pass_out(p: RailPass) -> dict:
    return {"id": p.id, "pass_code": p.pass_code, "passenger_id": p.passenger_id,
            "source": p.source, "destination": p.destination, "line": p.line,
            "travel_class": p.travel_class, "duration": p.duration,
            "start_date": p.start_date, "end_date": p.end_date, "fare": p.fare,
            "status": p.status, "payment_status": p.payment_status,
            "concession_requested": p.concession_requested,
            "concession_verified": p.concession_verified,
            "has_concession_slip": bool(p.concession_slip_path),
            "has_identity_proof": bool(p.identity_proof_path),
            "review_note": p.review_note, "created_at": p.created_at}


def _save_doc(upload: UploadFile, pass_id: int, label: str) -> str:
    if upload.content_type not in ("image/jpeg", "image/png", "application/pdf"):
        raise HTTPException(400, "Documents must be PDF, JPEG, or PNG files.")
    folder = os.path.join(settings.upload_dir, "passes")
    os.makedirs(folder, exist_ok=True)
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "application/pdf": ".pdf"}[upload.content_type]
    path = os.path.join(folder, f"{pass_id}-{label}-{uuid.uuid4().hex}{ext}")
    with open(path, "wb") as target:
        shutil.copyfileobj(upload.file, target)
    if os.path.getsize(path) > 5 * 1024 * 1024:
        os.remove(path)
        raise HTTPException(400, "Each document must be smaller than 5 MB.")
    return path


def _create_pass(db: Session, *, passenger: User, source: str, destination: str, line: str,
                 travel_class: str, duration: str, start_date: date, concession: bool,
                 slip: UploadFile | None, identity: UploadFile | None, staff: User | None = None):
    if duration not in PASS_DAYS:
        raise HTTPException(400, "Choose monthly, quarterly, or half-yearly.")
    if start_date < date.today() or start_date > date.today() + timedelta(days=30):
        raise HTTPException(400, "Passes can start today or within the next 30 days.")
    one_way = _route_fare(line, source, destination, travel_class)
    if concession and (not slip or not identity):
        raise HTTPException(400, "A concession slip and identity proof are both required.")
    days = PASS_DAYS[duration]
    # Sample fare estimate: two one-way journeys per day for the selected pass period.
    full_fare = round(one_way * 2 * days, 2)
    p = RailPass(passenger_id=passenger.id, source=source, destination=destination,
                 line=line, travel_class=travel_class, duration=duration, start_date=start_date,
                 end_date=start_date + timedelta(days=days - 1), fare=full_fare,
                 status="pending_review" if concession else "active",
                 payment_status="pending" if concession else "paid",
                 concession_requested=concession, created_by_staff_id=staff.id if staff else None)
    db.add(p)
    db.flush()
    p.pass_code = f"SR-PA-{60000 + p.id}"
    try:
        if concession:
            p.concession_slip_path = _save_doc(slip, p.id, "slip")
            p.identity_proof_path = _save_doc(identity, p.id, "identity")
    except Exception:
        db.rollback()
        raise
    if staff:
        db.add(AuditLog(staff_id=staff.id, action="BOOK_PASS", passenger_id=passenger.id,
                         details=f"{p.pass_code} {source}-{destination} {duration}"))
    return p


@router.post("/passes")
def apply_pass(source: str = Form(...), destination: str = Form(...), line: str = Form(...),
               travel_class: str = Form(...), duration: str = Form(...), start_date: date = Form(...),
               concession: bool = Form(False), concession_slip: UploadFile | None = File(None),
               identity_proof: UploadFile | None = File(None), db: Session = Depends(get_db),
               user: User = Depends(require_roles("passenger"))):
    p = _create_pass(db, passenger=user, source=source, destination=destination, line=line,
                     travel_class=travel_class, duration=duration, start_date=start_date,
                     concession=concession, slip=concession_slip, identity=identity_proof)
    db.commit()
    db.refresh(p)
    return _pass_out(p)


@router.get("/passes/me")
def my_passes(db: Session = Depends(get_db), user: User = Depends(require_roles("passenger"))):
    return [_pass_out(p) for p in db.query(RailPass).filter(RailPass.passenger_id == user.id)
            .order_by(RailPass.id.desc()).all()]


@router.post("/staff/passes")
def counter_pass(passenger_id: int = Form(...), source: str = Form(...), destination: str = Form(...),
                 line: str = Form(...), travel_class: str = Form(...), duration: str = Form(...),
                 start_date: date = Form(...), concession: bool = Form(False),
                 concession_slip: UploadFile | None = File(None), identity_proof: UploadFile | None = File(None),
                 db: Session = Depends(get_db), staff: User = Depends(require_roles("staff"))):
    passenger = db.get(User, passenger_id)
    if not passenger or passenger.role != "passenger":
        raise HTTPException(404, "Passenger not found.")
    p = _create_pass(db, passenger=passenger, source=source, destination=destination, line=line,
                     travel_class=travel_class, duration=duration, start_date=start_date,
                     concession=concession, slip=concession_slip, identity=identity_proof, staff=staff)
    db.commit()
    db.refresh(p)
    return _pass_out(p)


@router.get("/staff/passes/pending")
def pending_passes(db: Session = Depends(get_db), staff: User = Depends(require_roles("staff"))):
    rows = db.query(RailPass).filter(RailPass.status == "pending_review").order_by(RailPass.created_at).all()
    people = {u.id: u for u in db.query(User).filter(User.id.in_({p.passenger_id for p in rows} or {0})).all()}
    return [{**_pass_out(p), "passenger_name": people[p.passenger_id].name if p.passenger_id in people else ""}
            for p in rows]


@router.get("/staff/passes/{pass_id}/documents/{kind}")
def pass_document(pass_id: int, kind: str, db: Session = Depends(get_db),
                  staff: User = Depends(require_roles("staff"))):
    p = db.get(RailPass, pass_id)
    path = (p.concession_slip_path if p and kind == "slip" else
            p.identity_proof_path if p and kind == "identity" else None)
    if not path or not os.path.exists(path):
        raise HTTPException(404, "Document not found.")
    return FileResponse(path)


class PassReview(BaseModel):
    decision: str
    note: str = ""


@router.post("/staff/passes/{pass_id}/review")
def review_pass(pass_id: int, data: PassReview, db: Session = Depends(get_db),
                staff: User = Depends(require_roles("staff"))):
    p = db.get(RailPass, pass_id)
    if not p or p.status != "pending_review":
        raise HTTPException(404, "Pending concession request not found.")
    if data.decision not in ("approve", "reject"):
        raise HTTPException(400, "Decision must be approve or reject.")
    p.reviewed_by, p.reviewed_at, p.review_note = staff.id, datetime.utcnow(), data.note[:500] or None
    if data.decision == "approve":
        if not p.concession_slip_path or not p.identity_proof_path:
            raise HTTPException(400, "Both required documents are missing.")
        p.concession_verified = True
        p.fare = round(p.fare * 0.5, 2)  # prototype concession: 50% after staff approval
        p.payment_status = "paid"
        p.status = "active"
        title, body = "Concession pass approved", f"Your concession documents were verified. Pass {p.pass_code} is active."
    else:
        p.status = "rejected"
        title, body = "Concession pass not approved", f"Pass {p.pass_code} was not approved. {data.note[:300]}"
    db.add(Notification(user_id=p.passenger_id, kind="pass_review", title=title, body=body))
    db.add(AuditLog(staff_id=staff.id, action="REVIEW_PASS", passenger_id=p.passenger_id,
                    details=f"{p.pass_code}: {data.decision}"))
    db.commit()
    db.refresh(p)
    return _pass_out(p)


def pass_expiry_reminders(db: Session) -> int:
    today = date.today()
    sent = 0
    expired = (db.query(RailPass).filter(RailPass.status == "active", RailPass.end_date < today).all())
    for p in expired:
        p.status = "expired"
    if expired:
        db.commit()
    rows = db.query(RailPass).filter(RailPass.status == "active", RailPass.end_date >= today,
                                    RailPass.end_date <= today + timedelta(days=3)).all()
    for p in rows:
        days_left = (p.end_date - today).days
        if days_left == 3 and not p.remind_3d_sent:
            db.add(Notification(user_id=p.passenger_id, kind="pass_expiry", title="Pass expires in 3 days",
                                body=f"Pass {p.pass_code} for {p.source} to {p.destination} expires on {p.end_date:%d %b %Y}."))
            p.remind_3d_sent = True
            sent += 1
        elif days_left == 1 and not p.remind_1d_sent:
            db.add(Notification(user_id=p.passenger_id, kind="pass_expiry", title="Pass expires tomorrow",
                                body=f"Pass {p.pass_code} for {p.source} to {p.destination} expires tomorrow."))
            p.remind_1d_sent = True
            sent += 1
    if sent:
        db.commit()
    return sent
