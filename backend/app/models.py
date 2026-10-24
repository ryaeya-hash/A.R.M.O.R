from datetime import datetime, date
from sqlalchemy import String, Float, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    passenger_code: Mapped[str | None] = mapped_column(String(20), unique=True)  # SR-P-10482
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="passenger")  # passenger/staff/admin/tc
    photo_path: Mapped[str | None] = mapped_column(String(255))
    is_verified: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

class Train(Base):
    __tablename__ = "trains"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(80))
    destination: Mapped[str] = mapped_column(String(80))
    departure_time: Mapped[str] = mapped_column(String(5))
    arrival_time: Mapped[str] = mapped_column(String(5))
    base_fare: Mapped[float] = mapped_column(Float)

class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_code: Mapped[str | None] = mapped_column(String(20), unique=True)  # SR-T-50127
    passenger_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    train_id: Mapped[int] = mapped_column(ForeignKey("trains.id"))
    source: Mapped[str] = mapped_column(String(80))
    destination: Mapped[str] = mapped_column(String(80))
    journey_date: Mapped[date]
    travel_class: Mapped[str] = mapped_column(String(20))
    ticket_type: Mapped[str] = mapped_column(String(10))
    fare: Mapped[float] = mapped_column(Float)
    payment_status: Mapped[str] = mapped_column(String(10), default="paid")
    payment_mode: Mapped[str] = mapped_column(String(10), default="online")
    booked_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(15), default="active")
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

class GateLog(Base):
    """Entry/exit/booking events with GPS. Module 2 reads this to check violations."""
    __tablename__ = "gate_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    passenger_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id"))
    train_id: Mapped[int | None] = mapped_column(ForeignKey("trains.id"))
    station: Mapped[str | None] = mapped_column(String(80))
    event: Mapped[str] = mapped_column(String(10))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    logged_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

class Violation(Base):
    __tablename__ = "violations"
    id: Mapped[int] = mapped_column(primary_key=True)
    passenger_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id"))
    train_id: Mapped[int | None] = mapped_column(ForeignKey("trains.id"))
    coach: Mapped[str | None] = mapped_column(String(10))
    violation_type: Mapped[str] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)
    evidence_path: Mapped[str | None] = mapped_column(String(255))
    detected_by: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(15), default="flagged")
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

class Challan(Base):
    __tablename__ = "challans"
    id: Mapped[int] = mapped_column(primary_key=True)
    violation_id: Mapped[int] = mapped_column(ForeignKey("violations.id"))
    passenger_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    base_amount: Mapped[float] = mapped_column(Float)
    issued_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(10), default="unpaid")
    paid_at: Mapped[datetime | None]

class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[int] = mapped_column(primary_key=True)
    challan_id: Mapped[int] = mapped_column(ForeignKey("challans.id"))
    passenger_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="open")
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
