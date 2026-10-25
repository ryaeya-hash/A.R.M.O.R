from datetime import datetime, timedelta
from sqlalchemy import and_, or_
from .config import settings
from .database import SessionLocal
from .models import Ticket, GateLog
from .violation_models import ViolationRecord
from .violations_db import ViolationSession


def purge_old_tickets() -> int:
    """Delete tickets that expired more than `ticket_retention_days` ago, plus their GPS logs.

    Tickets linked to a violation are kept, because challans and disputes need that evidence.
    Returns the number of tickets deleted.
    """
    cutoff = datetime.now() - timedelta(days=settings.ticket_retention_days)
    db = SessionLocal()
    vdb = ViolationSession()
    try:
        old_ids = [row[0] for row in db.query(Ticket.id).filter(
            or_(Ticket.valid_until < cutoff,
                and_(Ticket.valid_until.is_(None), Ticket.created_at < cutoff))).all()]
        if not old_ids:
            return 0
        protected = set()
        for i in range(0, len(old_ids), 500):
            chunk = old_ids[i:i + 500]
            protected |= {r[0] for r in vdb.query(ViolationRecord.ticket_id).filter(ViolationRecord.ticket_id.in_(chunk)).all()}
        to_delete = [i for i in old_ids if i not in protected]
        for i in range(0, len(to_delete), 500):
            chunk = to_delete[i:i + 500]
            db.query(GateLog).filter(GateLog.ticket_id.in_(chunk)).delete(synchronize_session=False)
            db.query(Ticket).filter(Ticket.id.in_(chunk)).delete(synchronize_session=False)
        db.commit()
        return len(to_delete)
    finally:
        db.close()
        vdb.close()
