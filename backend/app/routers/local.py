from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, aliased
from ..deps import get_db
from ..locals_data import LINES, fare, fmt
from ..models import Train, TrainStop
from ..schemas import ServiceOut

router = APIRouter(prefix="/local", tags=["local trains"])


@router.get("/lines")
def lines():
    """Line name -> ordered list of stations (sample data)."""
    return {name: cfg["stations"] for name, cfg in LINES.items()}


@router.get("/search", response_model=list[ServiceOut])
def search(line: str, from_station: str, to_station: str, journey_date: date,
           after: str | None = None, db: Session = Depends(get_db)):
    if line not in LINES:
        raise HTTPException(404, "Unknown line")
    st = LINES[line]["stations"]
    if from_station not in st or to_station not in st:
        raise HTTPException(400, "Unknown station for this line")
    if from_station == to_station:
        raise HTTPException(400, "Choose two different stations")

    if after:
        try:
            h, m = after.split(":")
            after_min = int(h) * 60 + int(m)
        except ValueError:
            raise HTTPException(400, "after must look like HH:MM")
    elif journey_date == date.today():
        now = datetime.now()
        after_min = now.hour * 60 + now.minute
    else:
        after_min = 0

    s1, s2 = aliased(TrainStop), aliased(TrainStop)
    rows = (
        db.query(Train, s1.minute, s2.minute)
        .join(s1, s1.train_id == Train.id)
        .join(s2, s2.train_id == Train.id)
        .filter(Train.line == line, s1.station == from_station,
                s2.station == to_station, s1.seq < s2.seq)
        .order_by(s1.minute)
        .all()
    )
    out = []
    for t, dep, arr in rows:
        if dep < after_min:
            continue
        out.append(ServiceOut(
            train_id=t.id, number=t.number, name=t.name,
            service_type=t.service_type or "slow", direction=t.direction or "",
            departure=fmt(dep), arrival=fmt(arr), duration_min=arr - dep,
            fare_second=fare(line, from_station, to_station, "second"),
            fare_first=fare(line, from_station, to_station, "first"),
        ))
        if len(out) >= 15:
            break
    return out
