from datetime import datetime
from sqlalchemy import Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .violations_db import ViolationBase


class ViolationRecord(ViolationBase):
    """One detected violation with its evidence. Written by the GPS check (Module 2),
    CCTV identification (Module 3), offence detection (Module 4) or a TC.
    Ids from the main database are stored as plain numbers (different database)."""
    __tablename__ = "violation_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    violation_code: Mapped[str | None] = mapped_column(String(20), unique=True, index=True)  # SR-V-70001
    passenger_id: Mapped[int | None] = mapped_column(Integer, index=True)    # None when nobody was identified
    passenger_code: Mapped[str | None] = mapped_column(String(20))
    ticket_id: Mapped[int | None] = mapped_column(Integer, index=True)
    ticket_code: Mapped[str | None] = mapped_column(String(20))
    train_id: Mapped[int | None] = mapped_column(Integer)
    train_number: Mapped[str | None] = mapped_column(String(20))
    line: Mapped[str | None] = mapped_column(String(20))
    coach: Mapped[str | None] = mapped_column(String(10))
    station: Mapped[str | None] = mapped_column(String(80))
    violation_type: Mapped[str] = mapped_column(String(40))    # ticketless / wrong_station / late_boarding / return_expired / littering / wrong_coach
    description: Mapped[str | None] = mapped_column(Text)      # what the person did
    detected_by: Mapped[str] = mapped_column(String(20))       # gps / cctv / tc
    confidence: Mapped[float | None] = mapped_column(Float)    # face-match confidence for CCTV cases
    occurred_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    clip_path: Mapped[str | None] = mapped_column(String(255)) # short video clip on disk
    snapshot_path: Mapped[str | None] = mapped_column(String(255))
    evidence_notes: Mapped[str | None] = mapped_column(Text)   # e.g. GPS points for GPS-based cases
    status: Mapped[str] = mapped_column(String(15), default="flagged")  # flagged / needs_review / challan_issued / dismissed / resolved
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
