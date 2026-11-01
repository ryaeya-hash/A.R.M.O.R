import asyncio
import os
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from .database import Base, engine, SessionLocal
from .models import Train, TrainStop, RailPass
from .locals_data import LINES, generate_services, fmt
from .routers import auth, tickets, local, profile, staff, challans, review, internal, passes
from .challan_logic import run_challan_maintenance
from . import violation_models  # noqa: F401  (registers the violation tables)
from .violations_db import ViolationBase, ViolationSession, violations_engine
from .gps_check import run_sharing_gap_check
from .config import settings
from .retention import purge_old_tickets
from .routers.passes import pass_expiry_reminders

# Adds the new columns to tables created by the first version (PostgreSQL only).
MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS divyangjan_status VARCHAR(12) DEFAULT 'unknown'",
    "ALTER TABLE notifications ADD COLUMN IF NOT EXISTS violation_id INTEGER",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS otp_hash VARCHAR(128)",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS otp_expires_at TIMESTAMP",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS otp_sent_at TIMESTAMP",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS otp_attempts INTEGER DEFAULT 0",
    "ALTER TABLE trains ADD COLUMN IF NOT EXISTS line VARCHAR(20)",
    "ALTER TABLE trains ADD COLUMN IF NOT EXISTS service_type VARCHAR(10)",
    "ALTER TABLE trains ADD COLUMN IF NOT EXISTS direction VARCHAR(4)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS line VARCHAR(20)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS dep_time VARCHAR(5)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS arr_time VARCHAR(5)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS second_train_id INTEGER REFERENCES trains(id)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS change_station VARCHAR(80)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS second_dep_time VARCHAR(5)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS second_arr_time VARCHAR(5)",
    "ALTER TABLE tickets ALTER COLUMN line TYPE VARCHAR(60)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS valid_from TIMESTAMP",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS valid_until TIMESTAMP",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS consent_gps BOOLEAN DEFAULT FALSE",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS delivery VARCHAR(10) DEFAULT 'online'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS created_by_staff_id INTEGER",
    "ALTER TABLE challans DROP CONSTRAINT IF EXISTS challans_violation_id_fkey",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS violation_code VARCHAR(20)",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS violation_type VARCHAR(40)",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS summary TEXT",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS occurred_at TIMESTAMP",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS paid_amount DOUBLE PRECISION",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS payment_method VARCHAR(20)",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS payment_ref VARCHAR(30)",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS disputed_at TIMESTAMP",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS paused_days DOUBLE PRECISION DEFAULT 0",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS reminder_sent BOOLEAN DEFAULT FALSE",
    "ALTER TABLE challans ADD COLUMN IF NOT EXISTS fine_periods_notified INTEGER DEFAULT 0",
    "ALTER TABLE complaints ADD COLUMN IF NOT EXISTS channel VARCHAR(10) DEFAULT 'online'",
    "ALTER TABLE complaints ADD COLUMN IF NOT EXISTS reason VARCHAR(30)",
    "ALTER TABLE complaints ADD COLUMN IF NOT EXISTS decided_at TIMESTAMP",
    # Thane-Vashi is now a route of the Trans-Harbour line, not a line of its own
    "UPDATE trains SET line = 'Trans-Harbour' WHERE line = 'Thane-Vashi'",
    "UPDATE tickets SET line = 'Trans-Harbour' WHERE line = 'Thane-Vashi'",
]


def run_migrations():
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as conn:
        for stmt in MIGRATIONS:
            conn.execute(text(stmt))


def seed_local_trains():
    """Adds any sample train that is not in the database yet (matched by train number).
    Trains that already exist are never changed or deleted, so booked tickets keep working."""
    db = SessionLocal()
    try:
        existing = {n for (n,) in db.query(Train.number)}
        services = [s for s in generate_services() if s["number"] not in existing]
        if not services:
            return
        print(f"Adding {len(services)} sample trains to the timetable ...", flush=True)
        trains = []
        for s in services:
            first, last = s["stops"][0], s["stops"][-1]
            trains.append(Train(
                number=s["number"], name=s["name"], source=first[0], destination=last[0],
                departure_time=fmt(first[1]), arrival_time=fmt(last[1]), base_fare=0,
                line=s["line"], service_type=s["stype"].lower(), direction=s["direction"]))
        db.add_all(trains)
        db.flush()
        rows = []
        for t, s in zip(trains, services):
            for i, (station, minute) in enumerate(s["stops"]):
                rows.append(TrainStop(train_id=t.id, seq=i, station=station, minute=minute))
        db.bulk_save_objects(rows)
        db.commit()
        print(f"Added {len(trains)} trains.", flush=True)
    finally:
        db.close()


async def retention_loop():
    """Deletes tickets older than the retention period, now and then every 6 hours."""
    while True:
        try:
            n = await asyncio.to_thread(purge_old_tickets)
            if n:
                print(f"Retention: deleted {n} ticket(s) older than {settings.ticket_retention_days} days.", flush=True)
            db = SessionLocal()
            try:
                reminders = pass_expiry_reminders(db)
                if reminders:
                    print(f"Pass reminders: sent {reminders} expiry notification(s).", flush=True)
            finally:
                db.close()
        except Exception as e:  # never let the cleanup job crash the server
            print("Retention job failed:", e, flush=True)
        await asyncio.sleep(6 * 3600)


def sharing_gap_job() -> int:
    """Rs 10 challan for passengers who switched location sharing off during their journey."""
    db = SessionLocal()
    vdb = ViolationSession()
    try:
        found = run_sharing_gap_check(db, vdb)
        for f in found:
            print(f"Location switched off: challan issued for ticket {f['ticket']}.", flush=True)
        return len(found)
    finally:
        db.close()
        vdb.close()


async def sharing_gap_loop():
    """Looks for switched-off location sharing once a minute."""
    await asyncio.sleep(20)
    while True:
        try:
            await asyncio.to_thread(sharing_gap_job)
        except Exception as e:  # never let this job crash the server
            print("Sharing check failed:", e, flush=True)
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ViolationBase.metadata.create_all(bind=violations_engine)
    run_migrations()
    seed_local_trains()
    os.makedirs(settings.upload_dir, exist_ok=True)
    os.makedirs(settings.evidence_dir, exist_ok=True)
    tasks = [asyncio.create_task(retention_loop()), asyncio.create_task(sharing_gap_loop())]
    yield
    for task in tasks:
        task.cancel()
    for task in tasks:
        with suppress(asyncio.CancelledError):
            await task


os.makedirs(settings.upload_dir, exist_ok=True)
app = FastAPI(title="A.R.M.O.R API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)
app.include_router(tickets.router)
app.include_router(local.router)
app.include_router(profile.router)
app.include_router(staff.router)
app.include_router(challans.router)
app.include_router(review.router)
app.include_router(internal.router)
app.include_router(passes.router)
