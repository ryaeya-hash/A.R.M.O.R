from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..challan_logic import amounts, challan_code, challan_out, clip_flags, notify
from ..deps import get_db, require_roles
from ..models import Challan, Complaint, User
from ..security import create_token, verify_password
from ..schemas import TokenOut
from ..violation_models import ViolationRecord
from ..violations_db import get_vdb
import os

router = APIRouter(prefix="/review", tags=["admin and TC review"])
reviewer_only = require_roles("admin", "tc")


class DecisionIn(BaseModel):
    decision: Literal["accept", "reject"]
    note: str = Field(default="", max_length=1000)


def _detail(db: Session, vdb: Session, c: Challan) -> dict:
    comp = db.query(Complaint).filter(Complaint.challan_id == c.id).order_by(Complaint.id.desc()).first()
    p = db.get(User, c.passenger_id)
    v = vdb.get(ViolationRecord, c.violation_id)
    out = challan_out(c, clip_flags(vdb, [c]).get(c.violation_id, False), comp)
    out["passenger"] = {"id": p.id, "name": p.name, "passenger_code": p.passenger_code, "phone": p.phone}
    out["evidence"] = None if not v else {
        "train_number": v.train_number, "line": v.line, "coach": v.coach, "station": v.station,
        "description": v.description, "detected_by": v.detected_by, "confidence": v.confidence,
        "occurred_at": v.occurred_at, "ticket_code": v.ticket_code}
    return out


@router.post("/login", response_model=TokenOut)
def review_login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username.strip().lower()).first()
    if not user or user.role not in ("admin", "tc") or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return TokenOut(access_token=create_token(user.id, user.role), user=user)


@router.get("/complaints")
def complaints(status: str = "open", db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
               who: User = Depends(reviewer_only)):
    rows = db.query(Complaint).filter(Complaint.status == status).order_by(Complaint.id).limit(100).all()
    return [_detail(db, vdb, db.get(Challan, r.challan_id)) for r in rows]


@router.get("/challans/lookup")
def lookup(code: str, db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
           who: User = Depends(reviewer_only)):
    """A TC on the train types or scans the code from the passenger's note."""
    digits = "".join(ch for ch in code.split("-")[-1] if ch.isdigit())
    if not digits:
        raise HTTPException(400, "Enter a challan code like SR-C-80001")
    c = db.get(Challan, int(digits) - 80000)
    if not c:
        raise HTTPException(404, "No challan with this code")
    return _detail(db, vdb, c)


@router.get("/passengers/{pid}/photo")
def passenger_photo(pid: int, db: Session = Depends(get_db), who: User = Depends(reviewer_only)):
    u = db.get(User, pid)
    if not u or not u.photo_path or not os.path.exists(u.photo_path):
        raise HTTPException(404, "No photo")
    return FileResponse(u.photo_path)


@router.post("/challans/{cid}/decision")
def decide(cid: int, data: DecisionIn, db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
           who: User = Depends(reviewer_only)):
    c = db.get(Challan, cid)
    if not c:
        raise HTTPException(404, "Challan not found")
    if c.status not in ("unpaid", "disputed"):
        raise HTTPException(400, f"This challan is already {c.status}, so it cannot be decided.")
    note = data.note.strip()
    if data.decision == "reject" and len(note) < 5:
        raise HTTPException(422, "Please write a short reason for rejecting, so the passenger understands.")

    now = datetime.utcnow()
    comp = db.query(Complaint).filter(Complaint.challan_id == c.id, Complaint.status == "open").first()
    if not comp:   # a TC settling it face to face with no complaint on file
        comp = Complaint(challan_id=c.id, passenger_id=c.passenger_id, channel="tc", reason="other",
                         message="Reviewed in person by a ticket checker.")
        db.add(comp)
        c.disputed_at = c.disputed_at or now
    comp.decided_by, comp.decision_note, comp.decided_at = who.id, note or None, now

    if data.decision == "accept":
        comp.status, c.status = "accepted", "waived"
        v = vdb.get(ViolationRecord, c.violation_id)
        if v:
            v.status = "dismissed"
            vdb.commit()
        notify(db, c.passenger_id, "complaint", "Complaint accepted",
               f"Challan {challan_code(c)} was cancelled. You do not need to pay.{(' Note: ' + note) if note else ''}", c.id)
    else:
        comp.status = "rejected"
        if c.disputed_at:
            c.paused_days = (c.paused_days or 0) + (now - c.disputed_at).total_seconds() / 86400
        c.disputed_at, c.status = None, "unpaid"
        a = amounts(c, now)
        notify(db, c.passenger_id, "complaint", "Complaint rejected",
               f"Challan {challan_code(c)} stands. Reason: {note}. Total due Rs. {a['total_due']:.0f}, "
               f"due by {a['due_date'].strftime('%d %b %Y')}.", c.id)
    db.commit()
    return _detail(db, vdb, c)
