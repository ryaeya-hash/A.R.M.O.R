import os
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..challan_logic import amounts, challan_code, challan_out, clip_flags, new_payment_ref, notify
from ..deps import get_current_user, get_db, require_roles
from ..models import Challan, Complaint, Notification, User
from ..violation_models import ViolationRecord
from ..violations_db import get_vdb

router = APIRouter(tags=["challans"])
passenger_only = require_roles("passenger")


class PayIn(BaseModel):
    method: Literal["upi", "card", "netbanking"]


class DisputeIn(BaseModel):
    reason: Literal["not_me", "valid_ticket", "wrong_details", "other"]
    message: str = Field(default="", max_length=1000)
    channel: Literal["online", "tc"] = "online"


def _own(db: Session, cid: int, user: User) -> Challan:
    c = db.get(Challan, cid)
    if not c or c.passenger_id != user.id:
        raise HTTPException(404, "Challan not found")
    return c


def _latest_complaints(db: Session, ids: list[int]) -> dict[int, Complaint]:
    out: dict[int, Complaint] = {}
    for comp in db.query(Complaint).filter(Complaint.challan_id.in_(ids or [0])).order_by(Complaint.id).all():
        out[comp.challan_id] = comp
    return out


@router.get("/challans")
def list_challans(db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
                  user: User = Depends(passenger_only)):
    rows = db.query(Challan).filter(Challan.passenger_id == user.id).order_by(Challan.id.desc()).all()
    flags, comps, now = clip_flags(vdb, rows), _latest_complaints(db, [c.id for c in rows]), datetime.utcnow()
    return [challan_out(c, flags.get(c.violation_id, False), comps.get(c.id), now) for c in rows]


@router.get("/challans/{cid}")
def get_challan(cid: int, db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
                user: User = Depends(passenger_only)):
    c = _own(db, cid, user)
    v = vdb.get(ViolationRecord, c.violation_id)
    out = challan_out(c, clip_flags(vdb, [c]).get(c.violation_id, False), _latest_complaints(db, [c.id]).get(c.id))
    out["evidence"] = None if not v else {
        "train_number": v.train_number, "line": v.line, "coach": v.coach, "station": v.station,
        "description": v.description, "detected_by": v.detected_by, "confidence": v.confidence,
        "occurred_at": v.occurred_at, "ticket_code": v.ticket_code}
    return out


@router.get("/challans/{cid}/clip")
def get_clip(cid: int, db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
             user: User = Depends(get_current_user)):
    c = db.get(Challan, cid)
    if not c or (user.role == "passenger" and c.passenger_id != user.id):
        raise HTTPException(404, "Challan not found")
    if user.role not in ("passenger", "admin", "tc"):
        raise HTTPException(403, "Not allowed")
    v = vdb.get(ViolationRecord, c.violation_id)
    if not v or not v.clip_path or not os.path.exists(v.clip_path):
        raise HTTPException(404, "No clip for this violation")
    return FileResponse(v.clip_path, media_type="video/webm" if v.clip_path.endswith(".webm") else "video/mp4")


@router.post("/challans/{cid}/pay")
def pay(cid: int, data: PayIn, db: Session = Depends(get_db), user: User = Depends(passenger_only)):
    """Demo payment: no real money moves and no card details are collected."""
    c = _own(db, cid, user)
    if c.status == "paid":
        raise HTTPException(400, "This challan is already paid.")
    if c.status == "disputed":
        raise HTTPException(400, "This challan is under review because you complained. You can pay once the decision is made.")
    if c.status == "waived":
        raise HTTPException(400, "This challan was cancelled. Nothing to pay.")
    total = amounts(c)["total_due"]
    c.status, c.paid_at, c.paid_amount = "paid", datetime.utcnow(), total
    c.payment_method, c.payment_ref = data.method, new_payment_ref()
    notify(db, user.id, "payment", "Payment received",
           f"Rs. {total:.0f} received for challan {challan_code(c)}. Reference {c.payment_ref}.", c.id)
    db.commit()
    return {"status": "paid", "paid_amount": total, "payment_ref": c.payment_ref, "paid_at": c.paid_at}


@router.post("/challans/{cid}/dispute")
def dispute(cid: int, data: DisputeIn, db: Session = Depends(get_db), user: User = Depends(passenger_only)):
    c = _own(db, cid, user)
    if c.status == "paid":
        raise HTTPException(400, "This challan is already paid, so it cannot be disputed.")
    if c.status in ("disputed", "waived") or db.query(Complaint).filter(Complaint.challan_id == c.id).first():
        raise HTTPException(400, "A complaint was already made for this challan.")
    message = data.message.strip()
    if data.channel == "online" and len(message) < 5:
        raise HTTPException(422, "Please explain in a few words why this challan is wrong.")
    comp = Complaint(challan_id=c.id, passenger_id=user.id, message=message, channel=data.channel, reason=data.reason)
    db.add(comp)
    c.status, c.disputed_at = "disputed", datetime.utcnow()
    where = "the admin" if data.channel == "online" else "the ticket checker (TC) on the train"
    notify(db, user.id, "complaint", "Complaint received",
           f"Your complaint about challan {challan_code(c)} will be reviewed by {where}. "
           f"Late fees are paused while it is reviewed.", c.id)
    db.commit()
    return {"complaint_id": comp.id, "channel": comp.channel, "challan_code": challan_code(c)}


@router.get("/complaints")
def my_complaints(db: Session = Depends(get_db), user: User = Depends(passenger_only)):
    rows = db.query(Complaint).filter(Complaint.passenger_id == user.id).order_by(Complaint.id.desc()).all()
    codes = {c.id: challan_code(c) for c in db.query(Challan).filter(Challan.id.in_({r.challan_id for r in rows} or {0})).all()}
    return [{"id": r.id, "challan_id": r.challan_id, "challan_code": codes.get(r.challan_id), "channel": r.channel,
             "reason": r.reason, "message": r.message, "status": r.status, "decision_note": r.decision_note,
             "created_at": r.created_at, "decided_at": r.decided_at} for r in rows]


@router.get("/notifications")
def notifications(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(Notification).filter(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(50).all()
    return {"unread": sum(1 for r in rows if not r.is_read),
            "items": [{"id": r.id, "kind": r.kind, "title": r.title, "body": r.body, "challan_id": r.challan_id,
                       "read": r.is_read, "created_at": r.created_at} for r in rows]}


@router.post("/notifications/read-all")
def read_all(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.query(Notification).filter(Notification.user_id == user.id, Notification.is_read == False).update({"is_read": True})  # noqa: E712
    db.commit()
    return {"status": "ok"}
