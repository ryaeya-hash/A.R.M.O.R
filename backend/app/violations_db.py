"""The separate violations (evidence) database. If VIOLATIONS_DATABASE_URL is empty it uses the main database."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import settings

violations_engine = create_engine(settings.violations_database_url or settings.database_url)
ViolationSession = sessionmaker(bind=violations_engine, autoflush=False)


class ViolationBase(DeclarativeBase):
    pass


def get_vdb():
    db = ViolationSession()
    try:
        yield db
    finally:
        db.close()
