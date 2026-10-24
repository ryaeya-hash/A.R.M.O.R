from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")
    database_url: str = "postgresql+psycopg2://armor:armor@localhost:5432/armor"
    secret_key: str = "change-me"
    algorithm: str = "HS256"
    access_token_minutes: int = 60 * 8
    upload_dir: str = "uploads"

settings = Settings()
