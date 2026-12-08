from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..challan_logic import FINES, VIOLATION_TITLES, amounts, challan_code, challan_out, clip_flags, notify
from ..config import settings
from ..evidence_files import browser_video_file, display_demo_coach, resolve_evidence_file, synthetic_camera_feed
from ..deps import get_db, require_roles
from ..models import Challan, Complaint, Notification, Ticket, Train, TrainStop, User
from ..locals_data import LINES, fmt
from ..security import create_token, verify_password
from ..schemas import TokenOut
from ..violation_models import ViolationRecord
from ..violations_db import get_vdb
import os
from pathlib import Path

router = APIRouter(prefix="/review", tags=["admin and TC review"])
reviewer_only = require_roles("admin", "tc")
admin_only = require_roles("admin")
tc_only = require_roles("tc")

# These are private demo feeds, delivered only by the authenticated admin endpoints below.
DEMO_CAMERA_ROOT = Path(__file__).resolve().parents[3] / "ai" / "demo_videos"
DEMO_CAMERAS = [
    {"id": "coach11-general-end", "file": "Camera_General_End_COach11.mp4",
     "coach": "Coach 11", "type": "General", "position": "Coach end"},
    {"id": "coach11-general-door2", "file": "Camera_Door2_General_Coach11.mp4",
     "coach": "Coach 11", "type": "General", "position": "Door 2"},
    {"id": "coach3-ladies-door1", "file": "Camera_door1.mp4",
     "coach": "Coach 3", "type": "Ladies", "position": "Door 1"},
    {"id": "coach5-first-ladies", "file": "Camera_FirstClass_Ladies_Caoch5.mp4",
     "coach": "Coach 5", "type": "First-class ladies", "position": "Coach camera"},
    {"id": "coach2-ladies-second-pink-demo", "file": "littering/detetected_thrwoing1.mp4",
     "coach": "Coach 2", "type": "Second-class ladies", "position": "Littering demo - pink shirt"},
    {"id": "coach5-ladies-first-black-demo", "file": "littering/detetected_throwing2.mp4",
     "coach": "Coach 5", "type": "First-class ladies", "position": "Littering demo - black shirt"},
    {"id": "coach4-ladies-second-crowd-demo", "file": "littering/detected_throwing3.mp4",
     "coach": "Coach 4", "type": "Second-class ladies", "position": "Littering demo - crowded"},
    {"id": "coach1-ladies-first-blue-demo", "file": "littering/detected_throwing4.mp4",
     "coach": "Coach 1", "type": "First-class ladies", "position": "Littering demo - blue shirt"},
    {"id": "coach3-ladies-second-covered-demo", "file": "littering/not_detetced_throwing1.mp4",
     "coach": "Coach 3", "type": "Second-class ladies", "position": "Covered / uncertain demo 1"},
    {"id": "coach6-ladies-first-covered-demo", "file": "littering/not_detected_throwing2.mp4",
     "coach": "Coach 6", "type": "First-class ladies", "position": "Covered / uncertain demo 2"},
    {"id": "coach7-ladies-second-covered-demo", "file": "littering/not_detetected_throwing3.mp4",
     "coach": "Coach 7", "type": "Second-class ladies", "position": "Covered / uncertain demo 3"},
]


class DecisionIn(BaseModel):
    decision: Literal["accept", "reject"]
    note: str = Field(default="", max_length=1000)


class CctvDecisionIn(BaseModel):
    decision: Literal["confirm", "dismiss"]
    note: str = Field(default="", max_length=1000)
    divyangjan_status: Literal["eligible", "ineligible"] | None = None


class TcCctvResolutionIn(BaseModel):
    outcome: Literal["issue_challan", "valid_ticket", "not_identified"]


def _note_value(notes: str, key: str) -> str | None:
    prefix = key + "="
    values = [part.strip()[len(prefix):] for part in notes.split(";") if part.strip().startswith(prefix)]
    return values[-1] if values else None


def _set_note_value(notes: str, key: str, value: str) -> str:
    prefix = key + "="
    parts = [part.strip() for part in notes.split(";") if part.strip() and not part.strip().startswith(prefix)]
    parts.append(f"{key}={value}")
    return "; ".join(parts)


def _has_open_cctv_complaint(db: Session, violation_id: int) -> bool:
    return (db.query(Complaint.id).join(Challan, Complaint.challan_id == Challan.id)
            .filter(Challan.violation_id == violation_id, Complaint.status == "open").first() is not None)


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
    if who.role == "admin" and not db.query(Complaint.id).filter(
            Complaint.challan_id == c.id, Complaint.status == "open").first():
        raise HTTPException(404, "Admins can review a CCTV challan only after the passenger files a complaint.")
    return _detail(db, vdb, c)


@router.get("/passengers/{pid}/photo")
def passenger_photo(pid: int, db: Session = Depends(get_db), who: User = Depends(reviewer_only)):
    u = db.get(User, pid)
    if not u or not u.photo_path or not os.path.exists(u.photo_path):
        raise HTTPException(404, "No photo")
    return FileResponse(u.photo_path)


@router.get("/cctv-cameras")
def cctv_demo_cameras(who: User = Depends(admin_only)):
    """Private camera roster for the sample Harbour train HSD0800 at Vashi."""
    return [{key: value for key, value in camera.items() if key != "file"} for camera in DEMO_CAMERAS]


@router.get("/cctv-catalog")
def cctv_catalog(who: User = Depends(admin_only)):
    """Line and station navigation for the admin camera browser."""
    harbour_demo_stations = ["Airoli", "Digha Gaon", "Ghansoli", "Rabale",
                             "Kopar Khairane", "Turbhe", "Sanpada", "Vashi"]
    return [{"name": line, "stations": harbour_demo_stations if line == "Harbour" else cfg["stations"]}
            for line, cfg in LINES.items()]


@router.get("/cctv-catalog/trains")
def cctv_catalog_trains(line: str, station: str, db: Session = Depends(get_db),
                        who: User = Depends(admin_only)):
    """All sample local services stopping at the selected station."""
    if line not in LINES:
        raise HTTPException(404, "Railway section not found")
    query = db.query(Train, TrainStop).join(TrainStop, TrainStop.train_id == Train.id).filter(
        TrainStop.station == station)
    # The Harbour browser includes the Navi Mumbai Trans-Harbour corridor in its
    # station list; keep both sets of trains visible under the user's section.
    if line == "Harbour":
        query = query.filter(Train.line.in_(["Harbour", "Trans-Harbour"]))
    else:
        query = query.filter(Train.line == line)
    rows = query.order_by(Train.number.asc()).all()
    return [{"id": train.id, "number": train.number, "name": train.name,
             "line": train.line, "service_type": train.service_type,
             "direction": train.direction, "station_time": fmt(stop.minute)}
            for train, stop in rows]


@router.get("/cctv-cameras/{camera_id}/video")
def cctv_demo_camera_video(camera_id: str, who: User = Depends(admin_only)):
    camera = next((item for item in DEMO_CAMERAS if item["id"] == camera_id), None)
    if not camera:
        raise HTTPException(404, "Camera feed not found")
    path = DEMO_CAMERA_ROOT / camera["file"]
    if path.is_file():
        return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, no-store"})
    fallback = synthetic_camera_feed(camera, Path(settings.evidence_dir) / "synthetic_cameras")
    if fallback is not None and fallback.is_file():
        return FileResponse(fallback, media_type="video/webm", headers={"Cache-Control": "private, no-store"})
    raise HTTPException(404, "Demo video is unavailable.")


@router.get("/cctv-alerts")
def cctv_alerts(db: Session = Depends(get_db), vdb: Session = Depends(get_vdb), who: User = Depends(admin_only)):
    """Only show CCTV cases when the passenger has filed an open complaint."""
    complained_ids = {r[0] for r in db.query(Challan.violation_id).join(
        Complaint, Complaint.challan_id == Challan.id).filter(Complaint.status == "open").all()}
    if not complained_ids:
        return []
    rows = (vdb.query(ViolationRecord)
            .filter(ViolationRecord.id.in_(complained_ids), ViolationRecord.detected_by == "cctv")
            .order_by(ViolationRecord.occurred_at.desc(), ViolationRecord.id.desc())
            .limit(200).all())
    out = []
    for row in rows:
        passenger = db.get(User, row.passenger_id) if row.passenger_id else None
        ticket = db.get(Ticket, row.ticket_id) if row.ticket_id else None
        notes = row.evidence_notes or ""
        coach_type = next((part.split("=", 1)[1] for part in notes.split(";")
                           if part.strip().startswith("coach_type=")), "unknown")
        camera = next((part.split("=", 1)[1] for part in notes.split(";")
                       if part.strip().startswith("camera=")), "unknown")
        out.append({
            "id": row.id, "violation_code": row.violation_code,
            "violation_type": row.violation_type,
            "line": row.line, "train_number": row.train_number,
            "coach": display_demo_coach(row.coach, row.evidence_notes),
            "coach_type": coach_type, "camera": camera, "station": row.station, "description": row.description,
            "confidence": row.confidence, "occurred_at": row.occurred_at,
            "has_clip": resolve_evidence_file(row.clip_path) is not None,
            "identified": passenger is not None,
            "passenger": None if not passenger else {
                "id": passenger.id, "name": passenger.name, "passenger_code": passenger.passenger_code,
                "divyangjan_status": passenger.divyangjan_status or "unknown"},
            "ticket": None if not ticket else {
                "id": ticket.id, "ticket_code": ticket.ticket_code, "travel_class": ticket.travel_class},
        })
    return out


@router.get("/tc-cctv-followups")
def tc_cctv_followups(db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
                      who: User = Depends(tc_only)):
    """All TCs share one queue; the assigned TC is visible to everyone."""
    rows = (vdb.query(ViolationRecord)
            .filter(ViolationRecord.detected_by == "cctv", ViolationRecord.status == "needs_review")
            .order_by(ViolationRecord.occurred_at.desc(), ViolationRecord.id.desc())
            .limit(200).all())
    result = []
    for row in rows:
        notes = row.evidence_notes or ""
        camera = next((part.split("=", 1)[1] for part in notes.split(";")
                       if part.strip().startswith("camera=")), "saved demo clip")
        passenger = db.get(User, row.passenger_id) if row.passenger_id else None
        ticket = db.get(Ticket, row.ticket_id) if row.ticket_id else None
        train = db.query(Train).filter(Train.number == row.train_number).first() if row.train_number else None
        claim_id = _note_value(notes, "tc_claimed_by")
        claimed_by = db.get(User, int(claim_id)) if claim_id and claim_id.isdigit() else None
        challan = db.query(Challan).filter(Challan.violation_id == row.id).first()
        result.append({
            "id": row.id, "violation_code": row.violation_code, "violation_type": row.violation_type,
            "line": row.line, "train_number": row.train_number,
            "coach": display_demo_coach(row.coach, row.evidence_notes),
            "route": f"{train.source} to {train.destination}" if train else None,
            "station": row.station, "camera": camera, "description": row.description,
            "occurred_at": row.occurred_at, "recording_timestamp_known": False,
            "status": row.status, "claimed_by_id": claimed_by.id if claimed_by else None,
            "claimed_by_name": claimed_by.name if claimed_by else None,
            "challan_id": challan.id if challan else None,
            "challan_code": challan_code(challan) if challan else None,
            "challan_status": challan.status if challan else None,
            "ticket_code": ticket.ticket_code if ticket else None,
            "has_clip": resolve_evidence_file(row.clip_path) is not None,
            "possible_passenger": None if not passenger else {
                "name": passenger.name, "passenger_code": passenger.passenger_code},
        })
    return result


@router.post("/tc-cctv-followups/{violation_id}/claim")
def claim_tc_cctv_followup(violation_id: int, vdb: Session = Depends(get_vdb),
                           who: User = Depends(tc_only)):
    row = (vdb.query(ViolationRecord).filter(ViolationRecord.id == violation_id)
           .with_for_update().first())
    if not row or row.detected_by != "cctv" or row.status != "needs_review":
        raise HTTPException(404, "This CCTV follow-up is no longer available.")
    notes = row.evidence_notes or ""
    current = _note_value(notes, "tc_claimed_by")
    if current and current != str(who.id):
        raise HTTPException(409, "Another TC has already taken this case. Refresh to see who is going.")
    row.evidence_notes = _set_note_value(notes, "tc_claimed_by", str(who.id))
    row.evidence_notes = _set_note_value(row.evidence_notes, "tc_claimed_at", datetime.utcnow().isoformat())
    vdb.commit()
    return {"claimed_by_id": who.id, "claimed_by_name": who.name}


@router.post("/tc-cctv-followups/{violation_id}/resolve")
def resolve_tc_cctv_followup(violation_id: int, data: TcCctvResolutionIn,
                             db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
                             who: User = Depends(tc_only)):
    row = (vdb.query(ViolationRecord).filter(ViolationRecord.id == violation_id)
           .with_for_update().first())
    if not row or row.detected_by != "cctv" or row.status != "needs_review":
        raise HTTPException(404, "This CCTV follow-up is already resolved or unavailable.")
    notes = row.evidence_notes or ""
    claimed_by = _note_value(notes, "tc_claimed_by")
    if claimed_by != str(who.id):
        raise HTTPException(403, "Click ‘I’m going’ before resolving this follow-up.")

    challan = db.query(Challan).filter(Challan.violation_id == row.id).first()
    if data.outcome == "issue_challan":
        passenger = db.get(User, row.passenger_id) if row.passenger_id else None
        if not passenger:
            raise HTTPException(400, "The person is not identified, so a challan cannot be issued.")
        if not challan:
            amount = float(FINES.get(row.violation_type, 0))
            if amount <= 0:
                raise HTTPException(400, "No fine is configured for this CCTV case.")
            challan = Challan(violation_id=row.id, violation_code=row.violation_code,
                              violation_type=row.violation_type,
                              summary=row.description or VIOLATION_TITLES.get(row.violation_type, row.violation_type),
                              occurred_at=row.occurred_at, passenger_id=passenger.id,
                              base_amount=amount, issued_at=datetime.utcnow())
            db.add(challan)
            db.flush()
            notify(db, passenger.id, "challan", "New challan issued",
                   f"{VIOLATION_TITLES.get(row.violation_type, row.violation_type)}. Fine: Rs. {amount:.0f}. "
                   "A ticket checker reviewed this CCTV case. You can submit a complaint within 30 days of issue.",
                   challan.id, row.id)
        row.status = "challan_issued"
        outcome_note = "challan_issued"
        result = {"status": row.status, "challan_code": challan_code(challan)}
    elif data.outcome in ("valid_ticket", "not_identified"):
        if row.status != "needs_review":
            raise HTTPException(400, "A challan has already been issued for this case.")
        row.status = "dismissed"
        outcome_note = data.outcome
        result = {"status": row.status, "challan_code": None}
    row.evidence_notes = _set_note_value(row.evidence_notes or "", "tc_resolution", outcome_note)
    row.evidence_notes = _set_note_value(row.evidence_notes, "tc_resolved_by", str(who.id))
    db.query(Notification).filter(
        Notification.violation_id == row.id,
        Notification.kind == "cctv_review",
    ).update({"is_read": True}, synchronize_session=False)
    db.commit()
    vdb.commit()
    return result


@router.get("/tc-cctv-followups/{violation_id}/clip")
def tc_cctv_followup_clip(violation_id: int, vdb: Session = Depends(get_vdb),
                          who: User = Depends(tc_only)):
    row = vdb.get(ViolationRecord, violation_id)
    if not row or row.detected_by != "cctv" or row.status != "needs_review":
        raise HTTPException(404, "Unresolved CCTV follow-up clip not found")
    clip_path = resolve_evidence_file(row.clip_path)
    if not clip_path:
        raise HTTPException(404, "Unresolved CCTV follow-up clip not found")
    playable_path = browser_video_file(clip_path)
    media_type = "video/webm" if playable_path.suffix.lower() == ".webm" else "video/mp4"
    return FileResponse(str(playable_path), media_type=media_type, headers={"Cache-Control": "private, no-store"})


@router.get("/cctv-alerts/{violation_id}/clip")
def cctv_alert_clip(violation_id: int, vdb: Session = Depends(get_vdb),
                    db: Session = Depends(get_db), who: User = Depends(admin_only)):
    row = vdb.get(ViolationRecord, violation_id)
    if not row or row.detected_by != "cctv" or not _has_open_cctv_complaint(db, violation_id):
        raise HTTPException(404, "CCTV clip not found")
    clip_path = resolve_evidence_file(row.clip_path)
    if not clip_path:
        raise HTTPException(404, "CCTV clip not found")
    playable_path = browser_video_file(clip_path)
    media_type = "video/webm" if playable_path.suffix.lower() == ".webm" else "video/mp4"
    return FileResponse(str(playable_path), media_type=media_type)


@router.post("/cctv-alerts/{violation_id}/decision")
def decide_cctv_alert(violation_id: int, data: CctvDecisionIn,
                      db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
                      who: User = Depends(admin_only)):
    """TC/Admin confirms a matched CCTV candidate or dismisses it. No face-only automatic fine."""
    row = vdb.get(ViolationRecord, violation_id)
    if not row or row.detected_by != "cctv" or not _has_open_cctv_complaint(db, violation_id):
        raise HTTPException(404, "CCTV review candidate not found")
    if row.status != "needs_review":
        raise HTTPException(400, "This CCTV candidate has already been reviewed.")
    passenger = db.get(User, row.passenger_id) if row.passenger_id else None
    notes = row.evidence_notes or ""
    coach_type = next((part.split("=", 1)[1] for part in notes.split(";")
                       if part.strip().startswith("coach_type=")), "unknown")

    if coach_type == "divyangjan":
        if not passenger:
            raise HTTPException(400, "The passenger must be identified before checking coach eligibility.")
        if data.divyangjan_status not in ("eligible", "ineligible"):
            raise HTTPException(422, "For a Divyangjan coach, confirm eligibility after checking with the passenger.")
        passenger.divyangjan_status = data.divyangjan_status
        if data.divyangjan_status == "eligible" and data.decision == "confirm":
            raise HTTPException(400, "An eligible passenger cannot be confirmed for a Divyangjan coach offence.")
        if data.divyangjan_status == "ineligible" and data.decision == "dismiss":
            raise HTTPException(400, "An ineligible passenger must be confirmed or marked eligible instead.")

    if data.decision == "confirm":
        if not passenger:
            raise HTTPException(400, "The passenger is unidentified; no challan can be issued yet.")
        amount = float(FINES.get(row.violation_type, 0))
        if amount <= 0:
            raise HTTPException(422, "No fine is configured for this violation type.")
        challan = Challan(
            violation_id=row.id, violation_code=row.violation_code,
            violation_type=row.violation_type,
            summary=row.description or VIOLATION_TITLES.get(row.violation_type, row.violation_type),
            occurred_at=row.occurred_at, passenger_id=passenger.id, base_amount=amount,
            issued_at=datetime.utcnow())
        db.add(challan)
        db.flush()
        row.status = "challan_issued"
        notify(db, passenger.id, "challan", "New challan issued",
               f"{VIOLATION_TITLES.get(row.violation_type, row.violation_type)}. Fine: Rs. {amount:.0f}. "
               "A TC reviewed the CCTV evidence. You may dispute this challan if it is incorrect.", challan.id)
        result = {"status": row.status, "challan_code": challan_code(challan)}
    else:
        row.status = "dismissed"
        result = {"status": row.status, "challan_code": None}

    decision_note = data.note.strip() or f"Reviewed by {who.name} ({who.role})."
    row.evidence_notes = (notes + f"; tc_review={decision_note}")[:8000]
    db.commit()
    vdb.commit()
    return result


@router.post("/challans/{cid}/decision")
def decide(cid: int, data: DecisionIn, db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
           who: User = Depends(reviewer_only)):
    c = db.get(Challan, cid)
    if not c:
        raise HTTPException(404, "Challan not found")
    if who.role == "admin" and not db.query(Complaint.id).filter(
            Complaint.challan_id == c.id, Complaint.status == "open").first():
        raise HTTPException(403, "Admins can decide only after the passenger files a complaint.")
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
