import os, uuid, shutil
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from ..config import settings
from ..deps import get_db, get_current_user
from ..models import User
from ..photo_quality import photo_problems
from ..schemas import ProfileOut, ProfileUpdate, PasswordChange
from ..security import hash_password, verify_password
from ..validators import COUNTER_DOMAIN, clean_phone, password_problems

router = APIRouter(prefix="/profile", tags=["profile"])


def _out(u: User) -> ProfileOut:
    placeholder = u.email.endswith(COUNTER_DOMAIN)
    return ProfileOut(id=u.id, passenger_code=u.passenger_code, name=u.name,
                      email=None if placeholder else u.email, phone=u.phone, role=u.role,
                      has_photo=bool(u.photo_path), registered_at_counter=u.created_by_staff_id is not None,
                      created_at=u.created_at)


@router.get("", response_model=ProfileOut)
def get_profile(user: User = Depends(get_current_user)):
    return _out(user)


@router.patch("", response_model=ProfileOut)
def update_profile(data: ProfileUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    name = data.name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Please enter your full name.")
    try:
        phone = clean_phone(data.phone)
    except ValueError as e:
        raise HTTPException(422, str(e))
    taken = db.query(User).filter(User.phone == phone, User.id != user.id, User.is_verified == True).first()  # noqa: E712
    if taken:
        raise HTTPException(400, "This phone number is already registered to another account.")
    user.name, user.phone = name, phone
    db.commit()
    return _out(user)


@router.get("/photo")
def my_photo(user: User = Depends(get_current_user)):
    if not user.photo_path or not os.path.exists(user.photo_path):
        raise HTTPException(404, "No photo")
    # This URL is shared across authenticated accounts. Never let the browser
    # reuse one passenger's cached image for a later signed-in passenger.
    return FileResponse(user.photo_path, headers={
        "Cache-Control": "private, no-store, max-age=0",
        "Pragma": "no-cache",
    })


@router.post("/photo", response_model=ProfileOut)
def change_photo(photo: UploadFile = File(...), db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    if photo.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(400, "Photo must be JPEG or PNG")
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
    old = user.photo_path
    user.photo_path = path
    db.commit()
    if old and os.path.exists(old):
        os.remove(old)
    return _out(user)


@router.post("/change-password")
def change_password(data: PasswordChange, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Your current password is incorrect.")
    if data.new_password == data.current_password:
        raise HTTPException(422, "The new password must be different from the current one.")
    probs = password_problems(data.new_password, user.email, user.name)
    if probs:
        raise HTTPException(422, "Weak password. It needs: " + ", ".join(probs) + ".")
    user.password_hash = hash_password(data.new_password)
    db.commit()
    return {"message": "Password changed."}
