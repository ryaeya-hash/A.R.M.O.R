from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, aliased
from ..deps import get_db
from ..locals_data import (LINES, all_stations, connections, direct_lines, fare, fmt,
                           resolve_station)
from ..models import Train, TrainStop
from ..schemas import ServiceOut

router = APIRouter(prefix="/local", tags=["local trains"])


class ServiceWithLine(ServiceOut):
    line: str


@router.get("/lines")
def lines():
    """Line name -> ordered list of stations (sample data)."""
    return {name: cfg["stations"] for name, cfg in LINES.items()}


@router.get("/stations")
def stations():
    """Every station with its code and the lines that serve it (for the search boxes)."""
    return all_stations()


def _station_or_400(text: str) -> str:
    name = resolve_station(text)
    if not name:
        raise HTTPException(400, f"Unknown station '{text}'. Type a station name or code, for example Thane or TNA.")
    return name


@router.get("/search", response_model=list[ServiceWithLine])
def search(from_station: str, to_station: str, journey_date: date,
           line: str | None = None, service: str | None = None, ac_only: bool = False,
           after: str | None = None, db: Session = Depends(get_db)):
    """Trains between two stations on ANY line. Optional filters: one line, and the train type
    (service = fast, ac or slow; ac_only=true is the same as service=ac)."""
    a, b = _station_or_400(from_station), _station_or_400(to_station)
    if a == b:
        raise HTTPException(400, "Choose two different stations")
    if line and line not in LINES:
        raise HTTPException(404, "Unknown line")
    if ac_only:
        service = "ac"
    if service and service not in ("fast", "ac", "slow"):
        raise HTTPException(400, "service must be fast, ac or slow")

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
    q = (
        db.query(Train, s1.minute, s2.minute)
        .join(s1, s1.train_id == Train.id)
        .join(s2, s2.train_id == Train.id)
        .filter(Train.line.isnot(None), s1.station == a, s2.station == b,
                s1.seq < s2.seq, s1.minute >= after_min)
    )
    if line:
        q = q.filter(Train.line == line)
    if service:
        q = q.filter(Train.service_type == service)
    out = []
    for t, dep, arr in q.order_by(s1.minute).limit(20).all():
        if t.line not in LINES:
            continue
        out.append(ServiceWithLine(
            train_id=t.id, number=t.number, name=t.name, line=t.line,
            service_type=t.service_type or "slow", direction=t.direction or "",
            departure=fmt(dep), arrival=fmt(arr), duration_min=arr - dep,
            fare_second=fare(t.line, a, b, "second", t.service_type),
            fare_first=fare(t.line, a, b, "first", t.service_type),
        ))
    return out


@router.get("/connections")
def connection_options(from_station: str, to_station: str):
    """If no single train goes from A to B, which stations to change at (for example Thane to Borivali: change at Dadar)."""
    a, b = _station_or_400(from_station), _station_or_400(to_station)
    direct = direct_lines(a, b)
    return {"from": a, "to": b, "direct": bool(direct), "direct_lines": direct,
            "options": [] if direct or a == b else connections(a, b)}


@router.get("/through-search")
def through_search(from_station: str, to_station: str, journey_date: date,
                   after: str | None = None, db: Session = Depends(get_db)):
    """Find sample two-train connections with a 5–45 minute transfer for one through-ticket."""
    a, b = _station_or_400(from_station), _station_or_400(to_station)
    if a == b:
        raise HTTPException(400, "Choose two different stations")
    after_min = 0
    if after:
        try:
            h, m = after.split(":")
            after_min = int(h) * 60 + int(m)
        except (ValueError, TypeError):
            raise HTTPException(400, "after must look like HH:MM")
    elif journey_date == date.today():
        now = datetime.now()
        after_min = now.hour * 60 + now.minute

    s1, s2 = aliased(TrainStop), aliased(TrainStop)
    found = []
    for option in connections(a, b, limit=8):
        if option["changes"] != 1:
            continue
        hub = option["change_at"][0]
        leg1 = (db.query(Train, s1.minute, s2.minute)
                .join(s1, s1.train_id == Train.id).join(s2, s2.train_id == Train.id)
                .filter(Train.line.isnot(None), s1.station == a, s2.station == hub,
                        s1.seq < s2.seq, s1.minute >= after_min).all())
        for t1, dep1, arr1 in leg1:
            s3, s4 = aliased(TrainStop), aliased(TrainStop)
            leg2 = (db.query(Train, s3.minute, s4.minute)
                    .join(s3, s3.train_id == Train.id).join(s4, s4.train_id == Train.id)
                    .filter(Train.line.isnot(None), Train.id != t1.id,
                            s3.station == hub, s4.station == b, s3.seq < s4.seq,
                            s3.minute.between(arr1 + 5, arr1 + 45)).all())
            for t2, dep2, arr2 in leg2:
                if t1.line == t2.line:
                    continue
                found.append({
                    "through": True, "change_station": hub,
                    "from": a, "to": b,
                    "leg1": {"train_id": t1.id, "number": t1.number, "line": t1.line,
                             "service_type": t1.service_type or "slow", "departure": fmt(dep1), "arrival": fmt(arr1)},
                    "leg2": {"train_id": t2.id, "number": t2.number, "line": t2.line,
                             "service_type": t2.service_type or "slow", "departure": fmt(dep2), "arrival": fmt(arr2)},
                    "transfer_min": dep2 - arr1,
                    "fare_second": round(fare(t1.line, a, hub, "second", t1.service_type) + fare(t2.line, hub, b, "second", t2.service_type), 2),
                    "fare_first": round(fare(t1.line, a, hub, "first", t1.service_type) + fare(t2.line, hub, b, "first", t2.service_type), 2),
                })
    return sorted(found, key=lambda x: (x["leg1"]["departure"], x["leg2"]["departure"]))[:20]
