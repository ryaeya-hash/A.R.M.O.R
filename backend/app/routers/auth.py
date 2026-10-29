import os, uuid, shutil
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from .. import email_service
from ..config import settings
from ..deps import get_db, get_current_user
from ..models import User
from ..photo_quality import analyse_bytes, photo_problems
from ..schemas import TokenOut, UserOut, RegisterOut, OtpVerify, OtpResend, ForgotIn, ResetIn
from ..security import (hash_password, verify_password, create_token,
                        generate_otp, hash_otp, check_otp)
from ..validators import clean_email, clean_phone, password_problems, COUNTER_DOMAIN

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_otp(user: User, db: Session) -> bool:
    """Create a new OTP, store its hash and email it. Returns True if a real email was sent."""
    now = datetime.utcnow()
    if user.otp_sent_at and (now - user.otp_sent_at).total_seconds() < settings.otp_resend_seconds:
        wait = settings.otp_resend_seconds - int((now - user.otp_sent_at).total_seconds())
        raise HTTPException(429, f"Please wait {wait} seconds before requesting another code.")
    otp = generate_otp()
    user.otp_hash = hash_otp(user.email, otp)
    user.otp_expires_at = now + timedelta(minutes=settings.otp_minutes)
    user.otp_sent_at = now
    user.otp_attempts = 0
    db.commit()
    try:
        return email_service.send_otp_email(user.email, otp, user.name)
    except Exception:
        raise HTTPException(502, "Could not send the verification email. Check the SMTP settings in backend/.env.")


@router.post("/photo-check")
def photo_check(photo: UploadFile = File(...)):
    """Used by the camera screen. Tells the person what to fix (distance, blur, light, face)."""
    data = photo.file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "Photo must be smaller than 5 MB")
    return analyse_bytes(data)


@router.post("/register", response_model=RegisterOut)
def register(
    name: str = Form(...), email: str = Form(...), phone: str = Form(...),
    password: str = Form(...),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    name = name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Please enter your full name.")
    try:
        email = clean_email(email)
        phone = clean_phone(phone)
    except ValueError as e:
        raise HTTPException(422, str(e))
    probs = password_problems(password, email, name)
    if probs:
        raise HTTPException(422, "Weak password. It needs: " + ", ".join(probs) + ".")
    if photo.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(400, "Photo must be JPEG or PNG")

    existing = db.query(User).filter(User.email == email).first()
    if existing and existing.is_verified:
        raise HTTPException(400, "This email is already registered. Please log in.")
    phone_taken = db.query(User).filter(User.phone == phone, User.is_verified == True, User.email != email).first()  # noqa: E712
    if phone_taken:
        raise HTTPException(400, "This phone number is already registered.")

    folder = os.path.join(settings.upload_dir, "photos")
    os.makedirs(folder, exist_ok=True)
    ext = "png" if photo.content_type == "image/png" else "jpg"
    path = os.path.join(folder, f"{uuid.uuid4().hex}.{ext}")
    with open(path, "wb") as f:
        shutil.copyfileobj(photo.file, f)
    if os.path.getsize(path) > 5 * 1024 * 1024:
        os.remove(path)
        raise HTTPException(400, "Photo must be smaller than 5 MB")
    problems = photo_problems(path)
    if problems:
        os.remove(path)
        raise HTTPException(422, "Photo not accepted: " + " ".join(problems))

    if existing:  # unverified earlier attempt: update it so the email is never locked
        user = existing
        user.name, user.phone, user.photo_path = name, phone, path
        user.password_hash = hash_password(password)
    else:
        user = User(name=name, email=email, phone=phone, password_hash=hash_password(password),
                    photo_path=path, role="passenger", is_verified=False)
        db.add(user)
        db.flush()
        user.passenger_code = f"SR-P-{10000 + user.id}"
    db.commit()

    sent = _issue_otp(user, db)
    return RegisterOut(message="We sent a 6-digit code to your email.", email=email, email_sent=sent)


@router.post("/verify-otp")
def verify_otp(data: OtpVerify, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(400, "Invalid code.")
    if user.is_verified:
        return {"message": "Email already verified. You can log in."}
    if not user.otp_hash or not user.otp_expires_at or datetime.utcnow() > user.otp_expires_at:
        raise HTTPException(400, "This code has expired. Please request a new one.")
    if user.otp_attempts >= settings.otp_max_attempts:
        raise HTTPException(429, "Too many wrong attempts. Please request a new code.")
    if not check_otp(email, data.otp.strip(), user.otp_hash):
        user.otp_attempts += 1
        db.commit()
        left = settings.otp_max_attempts - user.otp_attempts
        raise HTTPException(400, f"Incorrect code. {left} attempt(s) left.")
    user.is_verified = True
    user.otp_hash = None
    user.otp_expires_at = None
    db.commit()
    return {"message": "Email verified. You can now log in."}


@router.post("/resend-otp", response_model=RegisterOut)
def resend_otp(data: OtpResend, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or user.is_verified:
        # same answer either way, so nobody can probe which emails are registered
        return RegisterOut(message="If this email needs verification, a new code was sent.", email=email, email_sent=True)
    sent = _issue_otp(user, db)
    return RegisterOut(message="A new code was sent.", email=email, email_sent=sent)


@router.post("/login", response_model=TokenOut)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username.strip().lower()).first()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    if user.role != "passenger":
        raise HTTPException(403, "This is a staff account. Please use the Staff login.")
    if not user.is_verified:
        raise HTTPException(403, "EMAIL_NOT_VERIFIED")
    return TokenOut(access_token=create_token(user.id, user.role), user=user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/forgot-password")
def forgot_password(data: ForgotIn, db: Session = Depends(get_db)):
    """Emails a 6-digit code. Always gives the same answer, so nobody can probe which emails exist."""
    email = data.email.strip().lower()
    user = db.query(User).filter(User.email == email, User.role == "passenger").first()
    if user and not email.endswith(COUNTER_DOMAIN):
        try:
            _issue_otp(user, db)
        except HTTPException as e:
            if e.status_code != 429:
                raise
    return {
        "message": "If an account exists for this email, a 6-digit code has been sent. You can request a code once a minute.",
        "dev_mode": not (settings.smtp_user and settings.smtp_password),
    }


@router.post("/reset-password")
def reset_password(data: ResetIn, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    bad = HTTPException(400, "Invalid or expired code.")
    user = db.query(User).filter(User.email == email, User.role == "passenger").first()
    if not user or not user.otp_hash or not user.otp_expires_at or datetime.utcnow() > user.otp_expires_at:
        raise bad
    if user.otp_attempts >= settings.otp_max_attempts:
        raise HTTPException(429, "Too many wrong attempts. Please request a new code.")
    if not check_otp(email, data.otp.strip(), user.otp_hash):
        user.otp_attempts += 1
        db.commit()
        raise HTTPException(400, f"Incorrect code. {settings.otp_max_attempts - user.otp_attempts} attempt(s) left.")
    probs = password_problems(data.new_password, user.email, user.name)
    if probs:
        raise HTTPException(422, "Weak password. It needs: " + ", ".join(probs) + ".")
    user.password_hash = hash_password(data.new_password)
    user.is_verified = True          # they proved they own this email
    user.otp_hash = None
    user.otp_expires_at = None
    db.commit()
    return {"message": "Password changed. You can log in now."}
