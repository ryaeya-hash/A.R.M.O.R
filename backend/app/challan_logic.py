import math
import os
import secrets
import shutil
import uuid
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from .config import settings
from .database import SessionLocal
from .evidence_files import resolve_evidence_file
from .models import Challan, Complaint, Notification, User
from .violation_models import ViolationRecord
from .violations_db import ViolationSession

VIOLATION_TITLES = {
    "ticketless": "Travelling without a valid ticket",
    "wrong_station": "Boarding or leaving at a station that is not on your ticket",
    "late_boarding": "Boarded later than your ticket allows",
    "return_expired": "Return ticket used after its validity",
    "littering": "Littering in the train or station",
    "wrong_coach": "Travelling in the wrong coach",
    "gps_off": "Location sharing was switched off during your journey",
}
FINES = {"ticketless": 500.0, "wrong_station": 250.0, "late_boarding": 100.0,
         "return_expired": 250.0, "littering": 200.0, "wrong_coach": 100.0,
         "gps_off": 10.0}
# Challans of these types never get the repeating late fee: they stay at their base amount.
NO_LATE_FEE = {"gps_off"}


def challan_code(c: Challan) -> str:
    return f"SR-C-{80000 + c.id}"


def notify(db: Session, user_id: int, kind: str, title: str, body: str,
           challan_id: int | None = None, violation_id: int | None = None) -> None:
    db.add(Notification(user_id=user_id, kind=kind, title=title, body=body,
                        challan_id=challan_id, violation_id=violation_id))


def amounts(c: Challan, now: datetime | None = None) -> dict:
    """Late fines are worked out on the fly: one fine for every full 20 days unpaid, repeating until paid.
    Time spent in a dispute does not count. Challans in NO_LATE_FEE (the Rs 10 location challan) never grow."""
    now = now or datetime.utcnow()
    base = float(c.base_amount)
    no_late = (c.violation_type or "") in NO_LATE_FEE
    each = 0.0 if no_late else float(max(settings.late_fee_min, round(base * settings.late_fee_percent / 100)))
    if c.status == "paid" and c.paid_at:
        as_of = c.paid_at
    elif c.status == "disputed" and c.disputed_at:
        as_of = c.disputed_at
    else:
        as_of = now
    days = (as_of - c.issued_at).total_seconds() / 86400 - (c.paused_days or 0)
    periods = 0 if (c.status == "waived" or no_late) else max(0, int(days // settings.challan_due_days))
    due_date = c.issued_at + timedelta(days=settings.challan_due_days + (c.paused_days or 0))
    total = 0.0 if c.status == "waived" else base + periods * each
    if c.status == "paid" and c.paid_amount is not None:     # what was actually paid is final
        total = float(c.paid_amount)
        periods = max(0, round((total - base) / each)) if each else 0
    return {
        "late_fee_each": each, "late_periods": periods, "late_fee_total": periods * each if c.status != "waived" else 0.0,
        "total_due": total, "due_date": due_date,
        "days_left": math.ceil((due_date - now).total_seconds() / 86400),
    }


def challan_out(c: Challan, has_clip: bool, complaint: Complaint | None = None, now: datetime | None = None) -> dict:
    a = amounts(c, now)
    return {
        "id": c.id, "challan_code": challan_code(c), "violation_code": c.violation_code,
        "violation_type": c.violation_type, "title": VIOLATION_TITLES.get(c.violation_type or "", c.violation_type),
        "summary": c.summary, "occurred_at": c.occurred_at, "issued_at": c.issued_at,
        "base_amount": c.base_amount, **a, "status": c.status, "paid_at": c.paid_at,
        "paid_amount": c.paid_amount, "payment_method": c.payment_method, "payment_ref": c.payment_ref,
        "has_clip": has_clip,
        "complaint": None if not complaint else {
            "id": complaint.id, "channel": complaint.channel, "reason": complaint.reason,
            "message": complaint.message, "status": complaint.status,
            "decision_note": complaint.decision_note, "created_at": complaint.created_at,
            "decided_at": complaint.decided_at},
    }


def clip_flags(vdb: Session, challans: list[Challan]) -> dict[int, bool]:
    ids = {c.violation_id for c in challans}
    if not ids:
        return {}
    rows = vdb.query(ViolationRecord.id, ViolationRecord.clip_path).filter(ViolationRecord.id.in_(ids)).all()
    return {i: resolve_evidence_file(p) is not None for i, p in rows}


def save_clip(fileobj, filename: str) -> str:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in (".mp4", ".webm"):
        raise ValueError("Clip must be an .mp4 or .webm file")
    folder = os.path.join(settings.evidence_dir, "clips")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{uuid.uuid4().hex}{ext}")
    with open(path, "wb") as f:
        shutil.copyfileobj(fileobj, f)
    return path


def report_violation(db: Session, vdb: Session, *, violation_type: str, detected_by: str,
                     passenger: User | None = None, ticket=None, train_number: str | None = None,
                     train_id: int | None = None, line: str | None = None, coach: str | None = None,
                     station: str | None = None, description: str | None = None,
                     confidence: float | None = None, occurred_at: datetime | None = None,
                     clip_path: str | None = None, evidence_notes: str | None = None,
                     fine_amount: float | None = None, backdate_days: float = 0) -> dict:
    """Stores a violation in the violations database and, when the person is reliably identified,
    issues a challan. Uncertain CCTV matches are NOT turned into challans: they go to a TC to check."""
    occurred_at = occurred_at or datetime.utcnow()
    rec = ViolationRecord(
        passenger_id=passenger.id if passenger else None,
        passenger_code=passenger.passenger_code if passenger else None,
        ticket_id=ticket.id if ticket else None, ticket_code=ticket.ticket_code if ticket else None,
        train_id=train_id or (ticket.train_id if ticket else None), train_number=train_number,
        line=line or (ticket.line if ticket else None), coach=coach, station=station,
        violation_type=violation_type, description=description, detected_by=detected_by,
        confidence=confidence, occurred_at=occurred_at, clip_path=clip_path, evidence_notes=evidence_notes)
    vdb.add(rec)
    vdb.flush()
    rec.violation_code = f"SR-V-{70000 + rec.id}"

    amount = FINES.get(violation_type, 100.0) if fine_amount is None else fine_amount
    reliable = passenger is not None and (detected_by != "cctv" or (confidence or 0) >= settings.auto_challan_confidence)
    challan = None
    if reliable and amount > 0:
        challan = Challan(
            violation_id=rec.id, violation_code=rec.violation_code, violation_type=violation_type,
            summary=description, occurred_at=occurred_at, passenger_id=passenger.id, base_amount=amount,
            issued_at=datetime.utcnow() - timedelta(days=backdate_days))
        db.add(challan)
        db.flush()
        rec.status = "challan_issued"
        title = VIOLATION_TITLES.get(violation_type, violation_type)
        if violation_type in NO_LATE_FEE:
            body = (f"{title}. Fine: Rs. {amount:.0f}. No late fee is added to this challan. "
                    f"If your phone lost signal or this is a mistake, you can complain.")
        else:
            body = (f"{title}. Fine: Rs. {amount:.0f}. "
                    f"Pay within {settings.challan_due_days} days to avoid late fines. If this is not you, you can complain.")
        if detected_by == "cctv":
            body += " You can submit a complaint within 30 days of the challan issue date."
        notify(db, passenger.id, "challan", "New challan issued", body, challan.id)
    else:
        rec.status = "needs_review"
        if detected_by == "cctv":
            place = " · ".join(part for part in (
                line, f"Train {train_number}" if train_number else None,
                f"Coach {coach}" if coach else None, station) if part)
            title = "CCTV review needed"
            detail = f" Details: {description}" if description else ""
            body = f"A possible CCTV {violation_type.replace('_', ' ')} case needs a manual check. {place}. No challan was issued automatically.{detail}"
            for tc in db.query(User).filter(User.role == "tc").all():
                notify(db, tc.id, "cctv_review", "CCTV review needed", body,
                       violation_id=rec.id)
    db.commit()
    vdb.commit()
    return {"violation_id": rec.id, "violation_code": rec.violation_code, "status": rec.status,
            "challan_code": challan_code(challan) if challan else None, "challan_id": challan.id if challan else None}


def run_challan_maintenance() -> int:
    """Creates reminder / late-fee notifications. Runs hourly. Returns how many were created."""
    db = SessionLocal()
    created = 0
    try:
        now = datetime.utcnow()
        for c in db.query(Challan).filter(Challan.status == "unpaid").all():
            a = amounts(c, now)
            if not c.reminder_sent and 0 < a["days_left"] <= settings.reminder_days_before:
                late_part = (f"After that a late fee of Rs. {a['late_fee_each']:.0f} is added every {settings.challan_due_days} days."
                             if a["late_fee_each"] else "No late fee is added to this challan.")
                notify(db, c.passenger_id, "reminder", "Challan due soon",
                       f"Challan {challan_code(c)} (Rs. {a['total_due']:.0f}) is due in {a['days_left']} day(s). {late_part}", c.id)
                c.reminder_sent = True
                created += 1
            if a["late_periods"] > (c.fine_periods_notified or 0):
                notify(db, c.passenger_id, "late_fee", "Late fee added",
                       f"Challan {challan_code(c)} is overdue. A late fee of Rs. {a['late_fee_each']:.0f} was added. "
                       f"Total due now: Rs. {a['total_due']:.0f}. Another fee is added every {settings.challan_due_days} days until you pay.", c.id)
                c.fine_periods_notified = a["late_periods"]
                created += 1
        db.commit()
        return created
    finally:
        db.close()


def new_payment_ref() -> str:
    return "PAY-" + secrets.token_hex(4).upper()
