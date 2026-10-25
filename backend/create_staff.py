"""Create or reset counter staff accounts. Staff cannot register themselves.

Run these from the backend folder, after the backend has been started at least once:
    python create_staff.py create "Ravi Kumar" ravi.counter@gmail.com 9876543210            (counter staff)
    python create_staff.py create "Asha Menon" asha.admin@gmail.com 9876543211 admin        (admin)
    python create_staff.py create "Vijay Rao" vijay.tc@gmail.com 9876543212 tc              (ticket checker)
    python create_staff.py reset ravi.counter@gmail.com
"""
import getpass
import sys

from app.database import SessionLocal
from app.models import User
from app.security import hash_password
from app.validators import STAFF_EMAIL_RE, clean_phone, password_problems


def create_staff(db, name: str, email: str, phone: str, password: str, role: str = "staff") -> User:
    email = email.strip().lower()
    if not STAFF_EMAIL_RE.match(email):
        raise ValueError("That does not look like an email address.")
    phone = clean_phone(phone)
    probs = password_problems(password, email, name)
    if probs:
        raise ValueError("Weak password. It needs: " + ", ".join(probs) + ".")
    if db.query(User).filter(User.email == email).first():
        raise ValueError("An account with this email already exists.")
    user = User(name=name.strip(), email=email, phone=phone, role=role, is_verified=True,
                password_hash=hash_password(password))
    db.add(user)
    db.flush()
    prefix = {"staff": "SR-S", "admin": "SR-A", "tc": "SR-TC"}[role]
    user.passenger_code = f"{prefix}-{10000 + user.id}"
    db.commit()
    return user


def reset_staff_password(db, email: str, password: str) -> User:
    user = db.query(User).filter(User.email == email.strip().lower(), User.role.in_(["staff", "admin", "tc"])).first()
    if not user:
        raise ValueError("No staff, admin or TC account with this email.")
    probs = password_problems(password, user.email, user.name)
    if probs:
        raise ValueError("Weak password. It needs: " + ", ".join(probs) + ".")
    user.password_hash = hash_password(password)
    db.commit()
    return user


def ask_password() -> str:
    while True:
        p1 = getpass.getpass("Password (typing is hidden): ")
        p2 = getpass.getpass("Repeat password: ")
        if p1 == p2:
            return p1
        print("Passwords did not match, try again.")


if __name__ == "__main__":
    args = sys.argv[1:]
    db = SessionLocal()
    try:
        if len(args) in (4, 5) and args[0] == "create":
            role = args[4] if len(args) == 5 else "staff"
            if role not in ("staff", "admin", "tc"):
                raise ValueError("Role must be staff, admin or tc.")
            u = create_staff(db, args[1], args[2], args[3], ask_password(), role)
            print(f"{role} account created: {u.name} <{u.email}>  ID {u.passenger_code}")
        elif len(args) == 2 and args[0] == "reset":
            u = reset_staff_password(db, args[1], ask_password())
            print(f"Password reset for {u.name} <{u.email}>")
        else:
            print(__doc__)
    except ValueError as e:
        print("Error:", e)
    finally:
        db.close()
