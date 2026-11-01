from datetime import datetime, date, timedelta
from sqlalchemy import String, Float, ForeignKey, Text, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base
from .config import settings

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
    # Set only after a TC/admin checks the passenger's accessibility documents.
    divyangjan_status: Mapped[str] = mapped_column(String(12), default="unknown")  # unknown / eligible / ineligible
    is_verified: Mapped[bool] = mapped_column(default=False)
    otp_hash: Mapped[str | None] = mapped_column(String(128))
    otp_expires_at: Mapped[datetime | None]
    otp_sent_at: Mapped[datetime | None]
    otp_attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_by_staff_id: Mapped[int | None] = mapped_column(Integer)   # set when registered at a counter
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
    line: Mapped[str | None] = mapped_column(String(20), index=True)
    service_type: Mapped[str | None] = mapped_column(String(10))   # slow / fast
    direction: Mapped[str | None] = mapped_column(String(4))       # UP / DOWN

class TrainStop(Base):
    """One row per station a local train stops at. minute = minutes after midnight of the service date."""
    __tablename__ = "train_stops"
    id: Mapped[int] = mapped_column(primary_key=True)
    train_id: Mapped[int] = mapped_column(ForeignKey("trains.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    station: Mapped[str] = mapped_column(String(80), index=True)
    minute: Mapped[int] = mapped_column(Integer)

class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_code: Mapped[str | None] = mapped_column(String(20), unique=True)  # SR-T-50127
    passenger_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    train_id: Mapped[int] = mapped_column(ForeignKey("trains.id"))
    second_train_id: Mapped[int | None] = mapped_column(ForeignKey("trains.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(80))
    destination: Mapped[str] = mapped_column(String(80))
    journey_date: Mapped[date]
    travel_class: Mapped[str] = mapped_column(String(20))
    ticket_type: Mapped[str] = mapped_column(String(10))
    fare: Mapped[float] = mapped_column(Float)
    payment_status: Mapped[str] = mapped_column(String(10), default="paid")
    payment_mode: Mapped[str] = mapped_column(String(10), default="online")
    booked_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    line: Mapped[str | None] = mapped_column(String(60))
    dep_time: Mapped[str | None] = mapped_column(String(5))
    arr_time: Mapped[str | None] = mapped_column(String(5))
    change_station: Mapped[str | None] = mapped_column(String(80))
    second_dep_time: Mapped[str | None] = mapped_column(String(5))
    second_arr_time: Mapped[str | None] = mapped_column(String(5))
    valid_from: Mapped[datetime | None]
    valid_until: Mapped[datetime | None]
    consent_gps: Mapped[bool] = mapped_column(default=False)
    delivery: Mapped[str] = mapped_column(String(10), default="online")   # online / print
    status: Mapped[str] = mapped_column(String(15), default="active")
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

    @property
    def delete_on(self) -> datetime | None:
        """When this ticket (and its GPS logs) will be removed automatically."""
        base = self.valid_until or self.created_at
        return base + timedelta(days=settings.ticket_retention_days) if base else None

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

class Station(Base):
    """Sample GPS position of each station (filled automatically by the GPS check)."""
    __tablename__ = "stations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)

class GpsFlag(Base):
    """Remembers which GPS violations were already reported for a ticket, so none is reported twice.
    Plain ticket id (no foreign key) so it survives ticket deletion."""
    __tablename__ = "gps_flags"
    __table_args__ = (UniqueConstraint("ticket_id", "flag_key", name="uq_gps_flag"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(Integer, index=True)
    flag_key: Mapped[str] = mapped_column(String(40))
    violation_type: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

class Challan(Base):
    """A fine. The evidence (clip, GPS data) lives in the separate violations database;
    violation_id points there, so it is a plain number rather than a foreign key."""
    __tablename__ = "challans"
    id: Mapped[int] = mapped_column(primary_key=True)
    violation_id: Mapped[int] = mapped_column(Integer, index=True)
    violation_code: Mapped[str | None] = mapped_column(String(20))
    violation_type: Mapped[str | None] = mapped_column(String(40))
    summary: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime | None]
    passenger_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    base_amount: Mapped[float] = mapped_column(Float)
    issued_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(10), default="unpaid")   # unpaid / disputed / paid / waived
    paid_at: Mapped[datetime | None]
    paid_amount: Mapped[float | None] = mapped_column(Float)
    payment_method: Mapped[str | None] = mapped_column(String(20))
    payment_ref: Mapped[str | None] = mapped_column(String(30))
    disputed_at: Mapped[datetime | None]
    paused_days: Mapped[float] = mapped_column(Float, default=0.0)       # time spent in dispute does not add fines
    reminder_sent: Mapped[bool] = mapped_column(default=False)
    fine_periods_notified: Mapped[int] = mapped_column(Integer, default=0)

class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[int] = mapped_column(primary_key=True)
    challan_id: Mapped[int] = mapped_column(ForeignKey("challans.id"))
    passenger_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    message: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(String(10), default="online")  # online (admin) / tc (shown to a TC)
    reason: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10), default="open")     # open / accepted / rejected
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decision_note: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))      # challan / reminder / late_fee / payment / complaint
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    challan_id: Mapped[int | None] = mapped_column(Integer)
    # Plain id: CCTV evidence is kept in the separate violations database.
    violation_id: Mapped[int | None] = mapped_column(Integer)
    is_read: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

class RailPass(Base):
    """A monthly, quarterly, or half-yearly sample pass and its optional concession review."""
    __tablename__ = "rail_passes"
    id: Mapped[int] = mapped_column(primary_key=True)
    pass_code: Mapped[str | None] = mapped_column(String(24), unique=True)
    passenger_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    source: Mapped[str] = mapped_column(String(80))
    destination: Mapped[str] = mapped_column(String(80))
    line: Mapped[str] = mapped_column(String(40))
    travel_class: Mapped[str] = mapped_column(String(20))
    duration: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date]
    end_date: Mapped[date]
    fare: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(24), default="active") # active / pending_review / approved / rejected / expired
    payment_status: Mapped[str] = mapped_column(String(12), default="paid")
    concession_requested: Mapped[bool] = mapped_column(default=False)
    concession_verified: Mapped[bool] = mapped_column(default=False)
    concession_slip_path: Mapped[str | None] = mapped_column(String(255))
    identity_proof_path: Mapped[str | None] = mapped_column(String(255))
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
    created_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    remind_3d_sent: Mapped[bool] = mapped_column(default=False)
    remind_1d_sent: Mapped[bool] = mapped_column(default=False)

class AuditLog(Base):
    """What each counter staff member did. Plain ids (no foreign keys) so the trail survives ticket deletion."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(30))   # LOGIN / REGISTER_PASSENGER / BOOK_TICKET / PRINT_TICKET
    passenger_id: Mapped[int | None] = mapped_column(Integer)
    ticket_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
