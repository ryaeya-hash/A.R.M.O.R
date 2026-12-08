"""Create the shared team demo Staff, Admin, and TC accounts in one command.

Run from the backend folder (after starting the backend at least once):
    python seed_demo_accounts.py
    python seed_demo_accounts.py --password "YourSharedTeamPass#2026"

Or set DEMO_STAFF_PASSWORD in your environment / backend/.env.
Accounts created (if not already present):
  - Counter Staff: staff.demo@example.com (login at /staff/login)
  - Admin:         admin.demo@example.com (login at /review/login)
  - TC:            tc.demo@example.com    (login at /review/login)
"""
from __future__ import annotations

import argparse
import os

from app.database import Base, SessionLocal, engine
from app.models import User
from create_staff import ask_password, create_staff, reset_staff_password


DEMO_ACCOUNTS = [
    ("Demo Counter Staff", "staff.demo@example.com", "9000000001", "staff"),
    ("Demo Admin", "admin.demo@example.com", "9000000002", "admin"),
    ("Demo TC", "tc.demo@example.com", "9000000003", "tc"),
]


def main():
    parser = argparse.ArgumentParser(description="Seed shared demo Staff, Admin, and TC accounts.")
    parser.add_argument("--password", default="", help="Shared password for the 3 demo accounts (or set DEMO_STAFF_PASSWORD)")
    parser.add_argument("--reset", action="store_true", help="Update password if demo accounts already exist")
    args = parser.parse_args()

    password = (args.password or os.environ.get("DEMO_STAFF_PASSWORD") or "").strip()
    if not password:
        print("Enter the shared demo password for Staff, Admin, and TC (min 8 chars, upper+lower+number+symbol):")
        password = ask_password()

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        for name, email, phone, role in DEMO_ACCOUNTS:
            existing = db.query(User).filter(User.email == email).first()
            if existing:
                if args.reset:
                    reset_staff_password(db, email, password)
                    print(f"[RESET] {role:5s} -> {email} (ID {existing.passenger_code})")
                else:
                    print(f"[EXISTS] {role:5s} -> {email} (ID {existing.passenger_code})")
            else:
                u = create_staff(db, name, email, phone, password, role)
                print(f"[CREATED] {role:5s} -> {email} (ID {u.passenger_code})")
    finally:
        db.close()


if __name__ == "__main__":
    main()
