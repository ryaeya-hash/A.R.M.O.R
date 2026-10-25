import smtplib
import ssl
from email.message import EmailMessage
from .config import settings


def send_otp_email(to: str, otp: str, name: str) -> bool:
    """Returns True if a real email was sent, False in DEV MODE (OTP printed in terminal)."""
    if not settings.smtp_user or not settings.smtp_password:
        print(f"\n=== DEV MODE: OTP for {to} is {otp} (valid {settings.otp_minutes} min) ===\n", flush=True)
        return False

    msg = EmailMessage()
    msg["Subject"] = "Your A.R.M.O.R verification code"
    msg["From"] = f"A.R.M.O.R <{settings.smtp_user}>"
    msg["To"] = to
    msg.set_content(
        f"Hello {name},\n\n"
        f"Your A.R.M.O.R verification code is: {otp}\n\n"
        f"It is valid for {settings.otp_minutes} minutes. "
        f"If you did not try to register, you can ignore this email.\n"
    )
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ctx, timeout=20) as s:
        s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)
    return True
