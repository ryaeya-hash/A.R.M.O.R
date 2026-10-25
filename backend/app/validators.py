import re

GMAIL_RE = re.compile(r"^(?!.*\.\.)[a-z0-9][a-z0-9.]{4,28}[a-z0-9]@gmail\.com$")
COUNTER_DOMAIN = "@counter.armor.local"   # placeholder email for walk-in passengers without an email
STAFF_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[6-9]\d{9}$")
COMMON_PASSWORDS = {
    "password", "password1", "password123", "qwerty123", "12345678", "123456789",
    "iloveyou", "admin123", "welcome1", "letmein123", "abc12345", "passw0rd",
    "p@ssw0rd", "p@ssword1", "qwerty@123", "test@1234", "password@123",
}


def clean_email(raw: str) -> str:
    e = raw.strip().lower()
    if not GMAIL_RE.match(e):
        raise ValueError("Enter a valid Gmail address (for example name@gmail.com).")
    return e


def clean_phone(raw: str) -> str:
    p = re.sub(r"[\s-]", "", raw)
    if not PHONE_RE.match(p):
        raise ValueError("Phone number must be exactly 10 digits and start with 6, 7, 8 or 9.")
    return p


def password_problems(pw: str, email: str = "", name: str = "") -> list[str]:
    probs = []
    if len(pw) < 8:
        probs.append("at least 8 characters")
    if not re.search(r"[A-Z]", pw):
        probs.append("an uppercase letter")
    if not re.search(r"[a-z]", pw):
        probs.append("a lowercase letter")
    if not re.search(r"\d", pw):
        probs.append("a number")
    if not re.search(r"[^A-Za-z0-9]", pw):
        probs.append("a special character (like @ # $ !)")
    low = pw.lower()
    if low in COMMON_PASSWORDS:
        probs.append("a password that is not commonly used")
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in low:
        probs.append("no part of your email name")
    for part in re.split(r"\s+", name.lower().strip()):
        if len(part) >= 4 and part in low:
            probs.append("no part of your name")
            break
    return probs
