from datetime import datetime
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from sqlalchemy.orm import Session
from ..challan_logic import FINES, report_violation, save_clip
from ..config import settings
from ..deps import get_db
from ..gps_check import run_all
from ..models import Ticket, User
from ..violations_db import get_vdb

router = APIRouter(prefix="/internal", tags=["for the GPS and CCTV modules"])


@router.post("/violations")
def create_violation(
    violation_type: str = Form(...), detected_by: str = Form(...),
    passenger_id: int | None = Form(None), ticket_id: int | None = Form(None),
    train_number: str | None = Form(None), line: str | None = Form(None), coach: str | None = Form(None),
    station: str | None = Form(None), description: str | None = Form(None),
    confidence: float | None = Form(None), occurred_at: datetime | None = Form(None),
    evidence_notes: str | None = Form(None), fine_amount: float | None = Form(None),
    clip: UploadFile | None = File(None),
    x_api_key: str = Header(""),
    db: Session = Depends(get_db), vdb: Session = Depends(get_vdb),
):
    """Used by the GPS check (Module 2) and the CCTV modules (3 and 4) to report a violation.
    Send the header  X-API-Key: <INTERNAL_API_KEY from backend/.env>."""
    if x_api_key != settings.internal_api_key:
        raise HTTPException(401, "Invalid API key")
    if violation_type not in FINES:
        raise HTTPException(422, "violation_type must be one of: " + ", ".join(FINES))
    if detected_by not in ("gps", "cctv", "tc"):
        raise HTTPException(422, "detected_by must be gps, cctv or tc")
    passenger = db.get(User, passenger_id) if passenger_id else None
    ticket = db.get(Ticket, ticket_id) if ticket_id else None
    clip_path = None
    if clip is not None and clip.filename:
        try:
            clip_path = save_clip(clip.file, clip.filename)
        except ValueError as e:
            raise HTTPException(422, str(e))
    return report_violation(
        db, vdb, violation_type=violation_type, detected_by=detected_by, passenger=passenger, ticket=ticket,
        train_number=train_number, line=line, coach=coach, station=station, description=description,
        confidence=confidence, occurred_at=occurred_at, clip_path=clip_path,
        evidence_notes=evidence_notes, fine_amount=fine_amount)


@router.post("/gps-check")
def run_gps_check(days: int = 3, x_api_key: str = Header(""),
                  db: Session = Depends(get_db), vdb: Session = Depends(get_vdb)):
    """Module 2: checks the GPS logs of every ticket with activity in the last `days` days
    and reports any new violations. Safe to run again and again (nothing is reported twice).
    Send the header  X-API-Key: <INTERNAL_API_KEY from backend/.env>."""
    if x_api_key != settings.internal_api_key:
        raise HTTPException(401, "Invalid API key")
    return run_all(db, vdb, days=days)
