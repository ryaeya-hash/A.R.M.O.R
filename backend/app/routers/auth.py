import os, uuid, shutil
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from ..config import settings
from ..deps import get_db, get_current_user
from ..models import User
from ..schemas import TokenOut, UserOut
from ..security import hash_password, verify_password, create_token

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/register", response_model=UserOut)
def register(
    name: str = Form(...), email: str = Form(...), phone: str = Form(...),
    password: str = Form(..., min_length=8),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(400, "Email already registered")
    if photo.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(400, "Photo must be JPEG or PNG")

    folder = os.path.join(settings.upload_dir, "photos")
    os.makedirs(folder, exist_ok=True)
    ext = "png" if photo.content_type == "image/png" else "jpg"
    path = os.path.join(folder, f"{uuid.uuid4().hex}.{ext}")
    with open(path, "wb") as f:
        shutil.copyfileobj(photo.file, f)

    user = User(name=name, email=email, phone=phone,
                password_hash=hash_password(password),
                photo_path=path, role="passenger",
                is_verified=True)  # TODO: real email/OTP verification
    db.add(user)
    db.flush()
    user.passenger_code = f"SR-P-{10000 + user.id}"
    db.commit()
    db.refresh(user)
    return user

@router.post("/login", response_model=TokenOut)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username).first()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return TokenOut(access_token=create_token(user.id, user.role), user=user)

@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user
