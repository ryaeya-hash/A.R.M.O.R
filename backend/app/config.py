from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg2://armor:armor@localhost:5432/armor"
    secret_key: str = "change-me"
    algorithm: str = "HS256"
    access_token_minutes: int = 60 * 8
    upload_dir: str = "uploads"
    ticket_retention_days: int = 30

    # Violations (evidence) live in their own database. Empty = use the main database.
    violations_database_url: str = ""
    evidence_dir: str = "evidence"
    internal_api_key: str = "dev-internal-key-change-me"   # used by the GPS / CCTV modules to report violations
    auto_challan_confidence: float = 0.85                  # below this, a CCTV match goes to a TC instead of a challan

    # Challans
    challan_due_days: int = 20
    late_fee_percent: float = 10.0
    late_fee_min: float = 50.0
    reminder_days_before: int = 5

    # OTP / email
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    otp_minutes: int = 10
    otp_resend_seconds: int = 60
    otp_max_attempts: int = 5

    # Tickets (and their GPS logs) are deleted this many days after they expire
    ticket_retention_days: int = 30

    # Violations (evidence) live in their own database. Empty = use the main database.
    violations_database_url: str = ""
    evidence_dir: str = "evidence"
    internal_api_key: str = "dev-internal-key-change-me"   # used by the GPS / CCTV modules to report violations
    auto_challan_confidence: float = 0.85                  # below this, a CCTV match goes to a TC instead of a challan

    # Challans
    challan_due_days: int = 20
    late_fee_percent: float = 10.0
    late_fee_min: float = 50.0
    reminder_days_before: int = 5

settings = Settings()
