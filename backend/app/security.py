from datetime import datetime, timedelta
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from jose import jwt
from .config import settings

_ph = PasswordHasher()

def hash_password(p: str) -> str:
    return _ph.hash(p)

def verify_password(p: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, p)
    except VerifyMismatchError:
        return False

def create_token(user_id: int, role: str) -> str:
    exp = datetime.utcnow() + timedelta(minutes=settings.access_token_minutes)
    return jwt.encode({"sub": str(user_id), "role": role, "exp": exp},
                      settings.secret_key, algorithm=settings.algorithm)

def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
