"""Module 2 - GPS violation checks.

Reads the GPS points that passengers share while a ticket is valid (gate_logs),
works out which stations they boarded at and left from, compares that with the
ticket, and reports violations through report_violation() (the same code that
POST /internal/violations uses).

Checks (a GPS violation always has a passenger, so a challan is issued):
  wrong_station  - boarded BEFORE the ticket's source station (or at a station off
                   the ticket's line), or travelled/left AFTER (beyond) the destination.
                   Boarding later than the source, or getting off early, is not an offence.
Exit is judged in real time, not when the ticket expires: once the passenger has been
riding (moving fast) and then stays slow near a station for 2 minutes, they have got off.
That station is their exit station, an EXIT row is written, and the ticket counts as used.
  return_expired - return ticket with GPS / station events logged on a day other than
                   the journey date.
  gps_off        - location sharing stopped while the journey was still on: no location for
                   10 minutes, the train should still be running, and no exit was recorded.
                   Rs 10 challan (no late fee), once per ticket.
  late_boarding  - SWITCHED OFF (ENFORCE_LATE_BOARDING = False). Passengers are only shown a
                   note to board within 1 hour of booking; nobody is fined for it.
                   Set the flag to True to bring the rule back.
Each (ticket, check) is reported only once (table gps_flags).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy.orm import Session

from .challan_logic import report_violation
from .locals_data import LINES
from .models import GateLog, GpsFlag, Station, Ticket, Train, TrainStop, User
from .stations_data import STATION_COORDS

STATION_RADIUS_M = 400                  # a ping this close to a station counts as "at the station"
MIN_HITS = 2                            # need 2+ pings (about 1 minute) at a station to count it
LATE_BOARDING_LIMIT = timedelta(hours=1)
ENFORCE_LATE_BOARDING = False           # False = only a note to passengers, no fine
MOVING_MS = 5.0                         # faster than this (about 18 km/h) = riding a train
EXIT_DWELL = timedelta(minutes=2)       # a train stops for under a minute; walking off takes longer
EXIT_RADIUS_M = 600                     # the stop must be this close to a station
MAX_GAP = timedelta(minutes=5)          # bigger gaps between pings are ignored for speed
STOP_SHARING_RADIUS_M = 100             # after getting off, location sharing stops this far from the station
GPS_OFF_AFTER = timedelta(minutes=10)   # no location for this long while the journey is on = sharing switched off
GPS_OFF_MARGIN = timedelta(minutes=10)  # silence in the last 10 minutes before arrival is not counted (getting off, walking out)
GPS_OFF_FINE = 10.0                     # Rs


# ---------- time helpers ----------
# gate_logs.logged_at is stored in UTC (datetime.utcnow) but tickets use local time (datetime.now).
def _offset() -> timedelta:
    diff = datetime.now() - datetime.utcnow()
    return timedelta(minutes=round(diff.total_seconds() / 60))


def utc_to_local(dt: datetime) -> datetime:
    return dt + _offset()


def local_to_utc(dt: datetime) -> datetime:
    return dt - _offset()


# ---------- geometry ----------
def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_station(lat, lon, stations, radius=STATION_RADIUS_M):
    """(name, distance in metres) of the closest station, or None if none within radius."""
    best = None
    for name, (la, lo) in stations.items():
        d = distance_m(lat, lon, la, lo)
        if best is None or d < best[1]:
            best = (name, d)
    return best if best and best[1] <= radius else None


@dataclass
class Visit:
    station: str
    first: datetime
    last: datetime
    hits: int
    lat: float
    lon: float
    last_lat: float
    last_lon: float


def derive_visits(points, stations, min_hits: int = MIN_HITS) -> list[Visit]:
    """points = [(local_time, lat, lon)]. Consecutive pings near the same station form one visit."""
    visits: list[Visit] = []
    cur: Visit | None = None

    def close():
        nonlocal cur
        if cur is not None and cur.hits >= min_hits:
            visits.append(cur)
        cur = None

    for t, lat, lon in sorted(points, key=lambda p: p[0]):
        hit = nearest_station(lat, lon, stations)
        if hit is None:
            close()
            continue
        if cur is not None and cur.station == hit[0]:
            cur.last, cur.hits, cur.last_lat, cur.last_lon = t, cur.hits + 1, lat, lon
        else:
            close()
            cur = Visit(hit[0], t, t, 1, lat, lon, lat, lon)
    close()
    return visits


@dataclass
class Exit:
    station: str
    time: datetime
    index: int
    lat: float
    lon: float


def point_speeds(points):
    """Sorted points and the speed (m/s) at each one, from the previous ping. None = unknown."""
    pts = sorted(points, key=lambda p: p[0])
    speeds = [None]
    for a, b in zip(pts, pts[1:]):
        dt = (b[0] - a[0]).total_seconds()
        if dt <= 0 or dt > MAX_GAP.total_seconds():
            speeds.append(None)
        else:
            speeds.append(distance_m(a[1], a[2], b[1], b[2]) / dt)
    return pts, speeds


def find_exit(pts, speeds, stations, ignore_station=None, ignore_until=None):
    """The passenger got off when, after riding, they stay slow near a station for EXIT_DWELL."""
    moved, start = False, None
    for i, (t, _lat, _lon) in enumerate(pts):
        v = speeds[i]
        if v is None:
            start = None
            continue
        if v >= MOVING_MS:
            moved, start = True, None
            continue
        if not moved:
            continue                      # still waiting on the platform before the ride
        if start is None:
            start = i
        if t - pts[start][0] >= EXIT_DWELL:
            hit = nearest_station(pts[start][1], pts[start][2], stations, EXIT_RADIUS_M)
            if hit:
                if hit[0] == ignore_station and ignore_until and t < ignore_until:
                    start = None  # changing trains is part of the through-journey, not an exit
                    continue
                return Exit(hit[0], pts[start][0], start, pts[start][1], pts[start][2])
            start = None                  # stopped away from a station (signal): keep watching
    return None


def ticket_route_order(db: Session, ticket: Ticket) -> list[str]:
    """Ordered station sequence for a direct ticket or both legs of a through-ticket."""
    first = db.query(TrainStop).filter(TrainStop.train_id == ticket.train_id).order_by(TrainStop.seq).all()
    by1 = {s.station: s for s in first}
    if ticket.second_train_id and ticket.change_station in by1 and ticket.source in by1:
        change1 = by1[ticket.change_station]
        # Keep stops before the origin and after the final destination too, so GPS can
        # distinguish boarding early from travelling beyond the ticket's destination.
        leg_a = [s.station for s in first if s.seq <= change1.seq]
        second = db.query(TrainStop).filter(TrainStop.train_id == ticket.second_train_id).order_by(TrainStop.seq).all()
        by2 = {s.station: s for s in second}
        if ticket.change_station not in by2 or ticket.destination not in by2:
            return []
        change2, dest = by2[ticket.change_station], by2[ticket.destination]
        leg_b = [s.station for s in second if s.seq > change2.seq]
        return leg_a + leg_b
    if ticket.source not in by1 or ticket.destination not in by1:
        return []
    return [s.station for s in first]


def _line_math(line, source, destination, route_order=None):
    order = route_order or LINES.get(line or "", {}).get("stations", [])
    pos = lambda s: order.index(s) if s in order else None
    sp, dp = pos(source), pos(destination)
    sign = 1 if (sp is not None and dp is not None and dp > sp) else -1
    return order, pos, sp, dp, sign


def beyond_visit(visits, line, source, destination, route_order=None):
    """First station visit (station, time) that lies beyond the destination, or None."""
    _order, pos, _sp, dp, sign = _line_math(line, source, destination, route_order)
    if dp is None:
        return None
    for v in visits:
        xp = pos(v.station)
        if xp is not None and (xp - dp) * sign > 0:
            return (v.station, v.first)
    return None


# ---------- the rules (pure logic, no database) ----------
@dataclass
class Finding:
    key: str
    violation_type: str
    station: str
    description: str
    occurred_at: datetime


def _hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def evaluate(*, line, source, destination, ticket_type, journey_date, valid_from,
             entry, exit_, activity_times, beyond=None, route_order=None) -> list[Finding]:
    """entry / exit_ / beyond = (station, local_time) or None.
    beyond = seen at a station past the destination while still on the train."""
    out: list[Finding] = []
    order, pos, sp, dp, sign = _line_math(line, source, destination, route_order)

    if entry:
        st, t = entry
        if st != source:
            ep = pos(st)
            wrong = ep is None or (sp is not None and (sp - ep) * sign > 0)
            if wrong:
                out.append(Finding(
                    "wrong_station:board", "wrong_station", st,
                    f"Boarded at {st} at {_hm(t)}, but the ticket starts at {source}.", t))
        if (ENFORCE_LATE_BOARDING and ticket_type != "return" and valid_from
                and t - valid_from > LATE_BOARDING_LIMIT):
            mins = int((t - valid_from).total_seconds() // 60)
            out.append(Finding(
                "late_boarding", "late_boarding", st,
                f"Boarded at {st} at {_hm(t)}, {mins} minutes after the ticket became valid "
                f"({_hm(valid_from)}); the limit is 60 minutes.", t))

    if beyond:
        st, t = beyond
        out.append(Finding(
            "wrong_station:exit", "wrong_station", st,
            f"Still travelling at {st} at {_hm(t)}, beyond the ticket's destination {destination}.", t))
    elif exit_:
        st, t = exit_
        xp = pos(st)
        if st != destination and xp is not None and dp is not None and (xp - dp) * sign > 0:
            out.append(Finding(
                "wrong_station:exit", "wrong_station", st,
                f"Left the train area at {st} at {_hm(t)}, beyond the ticket's destination {destination}.", t))

    if ticket_type == "return" and journey_date:
        for t in sorted(activity_times):
            if t.date() != journey_date:
                out.append(Finding(
                    "return_expired", "return_expired", source,
                    f"Return ticket for {journey_date:%d %b %Y} was used on {t:%d %b %Y} at {_hm(t)}.", t))
                break
    return out


def gps_notes(points, stations, limit: int = 12) -> str:
    rows = []
    for t, lat, lon in sorted(points, key=lambda p: p[0]):
        hit = nearest_station(lat, lon, stations)
        where = f"at {hit[0]} ({hit[1]:.0f} m)" if hit else "between stations"
        rows.append(f"{t:%d %b %H:%M:%S}  {lat:.5f},{lon:.5f}  {where}")
    if len(rows) > limit:
        rows = rows[: limit // 2] + ["..."] + rows[-limit // 2:]
    return "GPS points (local time):\n" + ("\n".join(rows) if rows else "none")


# ---------- database side ----------
def ensure_stations(db: Session) -> int:
    have = {r[0] for r in db.query(Station.name).all()}
    added = 0
    for name, (la, lo) in STATION_COORDS.items():
        if name not in have:
            db.add(Station(name=name, latitude=la, longitude=lo))
            added += 1
    if added:
        db.commit()
    return added


def load_stations(db: Session) -> dict:
    ensure_stations(db)
    return {s.name: (s.latitude, s.longitude) for s in db.query(Station).all()}


def journey_state(db: Session, ticket: Ticket) -> dict:
    """Has this passenger got off yet? Also what the CCTV check should treat the ticket as:
    ended=True means the ticket is used up (they left the train)."""
    ex = (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "EXIT")
          .order_by(GateLog.id.desc()).first())
    if not ex:
        return {"ended": False}
    route_order = ticket_route_order(db, ticket)
    _order, pos, _sp, dp, sign = _line_math(ticket.line, ticket.source, ticket.destination, route_order)
    xp = pos(ex.station) if ex.station else None
    if ex.station == ticket.destination:
        kind = "reached_destination"
    elif xp is not None and dp is not None and (xp - dp) * sign < 0:
        kind = "early_exit"          # got off before the destination: fine, but the ticket is used up
    elif xp is not None and dp is not None:
        kind = "beyond_destination"
    else:
        kind = "other"
    return {"ended": True, "kind": kind, "exit_station": ex.station, "exit_time": utc_to_local(ex.logged_at)}


def scheduled_position(route, now):
    """Where the train should be right now according to the timetable.
    route = [{"lat", "lon", "name", "t": datetime}] from the ticket's source to its destination.
    Returns (position dict or None, status, next_station): status is waiting / running / arrived."""
    if not route:
        return None, "unknown", None
    first, last = route[0], route[-1]
    if now <= first["t"]:
        return {"lat": first["lat"], "lon": first["lon"]}, "waiting", first["name"]
    if now >= last["t"]:
        return {"lat": last["lat"], "lon": last["lon"]}, "arrived", None
    for a, b in zip(route, route[1:]):
        if a["t"] <= now < b["t"]:
            span = (b["t"] - a["t"]).total_seconds() or 1
            f = (now - a["t"]).total_seconds() / span
            return ({"lat": a["lat"] + (b["lat"] - a["lat"]) * f,
                     "lon": a["lon"] + (b["lon"] - a["lon"]) * f}, "running", b["name"])
    return {"lat": last["lat"], "lon": last["lon"]}, "arrived", None


def _exit_row(db: Session, ticket: Ticket):
    return (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "EXIT")
            .order_by(GateLog.id.desc()).first())


def _transfer_window(ticket: Ticket):
    if not ticket.second_train_id or not ticket.change_station or not ticket.second_dep_time:
        return None, None
    try:
        dep = datetime.combine(ticket.journey_date, time(int(ticket.second_dep_time[:2]), int(ticket.second_dep_time[3:5])))
    except (TypeError, ValueError):
        return None, None
    return ticket.change_station, dep + timedelta(minutes=2)


def should_stop_sharing(db: Session, ticket: Ticket, lat: float, lon: float) -> bool:
    """True once the passenger has got off (an EXIT is recorded) and is more than
    STOP_SHARING_RADIUS_M from where they got off. The ping endpoint then refuses to store the point."""
    ex = _exit_row(db, ticket)
    return bool(ex and distance_m(lat, lon, ex.latitude, ex.longitude) > STOP_SHARING_RADIUS_M)


def record_exit_if_any(db: Session, ticket: Ticket) -> bool:
    """Called after every stored ping: writes the EXIT row the moment the passenger has got off,
    so sharing can stop within about 100 m instead of waiting for the next timed check."""
    if _exit_row(db, ticket):
        return False
    logs = (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "PING")
            .order_by(GateLog.logged_at, GateLog.id).all())
    if len(logs) < 4:
        return False
    pts, speeds = point_speeds([(utc_to_local(l.logged_at), l.latitude, l.longitude) for l in logs])
    ignore_station, ignore_until = _transfer_window(ticket)
    ex = find_exit(pts, speeds, load_stations(db), ignore_station, ignore_until)
    if not ex:
        return False
    db.add(GateLog(passenger_id=ticket.passenger_id, ticket_id=ticket.id, train_id=ticket.train_id,
                   station=ex.station, event="EXIT", latitude=ex.lat, longitude=ex.lon,
                   logged_at=local_to_utc(ex.time)))
    db.commit()
    return True


def check_ticket(db: Session, vdb, ticket: Ticket, final: bool | None = None) -> list[dict]:
    """Analyse one ticket's GPS logs, write ENTRY/EXIT rows, report new violations.
    Exit is detected as soon as the passenger gets off (see find_exit). final=True (automatic
    once the ticket has expired) also falls back to the last station seen if no exit was detected."""
    if final is None:
        final = bool(ticket.valid_until and ticket.valid_until < datetime.now())
    logs = (db.query(GateLog)
            .filter(GateLog.ticket_id == ticket.id, GateLog.event.in_(["PING", "ENTRY", "EXIT"]))
            .order_by(GateLog.logged_at, GateLog.id).all())
    if not logs:
        return []
    stations = load_stations(db)
    route_order = ticket_route_order(db, ticket)
    line_stations = {n: stations[n] for n in route_order if n in stations}

    points = [(utc_to_local(l.logged_at), l.latitude, l.longitude) for l in logs if l.event == "PING"]
    pts, speeds = point_speeds(points)
    ignore_station, ignore_until = _transfer_window(ticket)
    ex = find_exit(pts, speeds, stations, ignore_station, ignore_until)
    visits = derive_visits(pts, stations)
    on_train = pts[: ex.index] if ex else pts          # after getting off, rides and walks do not count
    beyond = beyond_visit(derive_visits(on_train, line_stations, min_hits=1), ticket.line,
                          ticket.source, ticket.destination, route_order)

    ent_log = next((l for l in logs if l.event == "ENTRY" and l.station), None)
    exit_log = next((l for l in reversed(logs) if l.event == "EXIT" and l.station), None)
    entry = exit_ = None
    if ent_log:
        entry = (ent_log.station, utc_to_local(ent_log.logged_at))
    elif visits:
        v = visits[0]
        entry = (v.station, v.first)
        db.add(GateLog(passenger_id=ticket.passenger_id, ticket_id=ticket.id, train_id=ticket.train_id,
                       station=v.station, event="ENTRY", latitude=v.lat, longitude=v.lon,
                       logged_at=local_to_utc(v.first)))
    if exit_log:
        exit_ = (exit_log.station, utc_to_local(exit_log.logged_at))
    elif ex:
        exit_ = (ex.station, ex.time)
        db.add(GateLog(passenger_id=ticket.passenger_id, ticket_id=ticket.id, train_id=ticket.train_id,
                       station=ex.station, event="EXIT", latitude=ex.lat, longitude=ex.lon,
                       logged_at=local_to_utc(ex.time)))
    elif final and len(visits) >= 2:                   # sparse data: use the last station seen
        v = visits[-1]
        exit_ = (v.station, v.last)
        db.add(GateLog(passenger_id=ticket.passenger_id, ticket_id=ticket.id, train_id=ticket.train_id,
                       station=v.station, event="EXIT", latitude=v.last_lat, longitude=v.last_lon,
                       logged_at=local_to_utc(v.last)))

    findings = evaluate(
        line=ticket.line, source=ticket.source, destination=ticket.destination,
        ticket_type=ticket.ticket_type, journey_date=ticket.journey_date, valid_from=ticket.valid_from,
        entry=entry, exit_=exit_, activity_times=[utc_to_local(l.logged_at) for l in logs],
        beyond=beyond, route_order=route_order)

    done = {f.flag_key for f in db.query(GpsFlag).filter(GpsFlag.ticket_id == ticket.id)}
    passenger = db.get(User, ticket.passenger_id)
    train = db.get(Train, ticket.train_id)
    notes = gps_notes(points, stations)
    reported = []
    for f in findings:
        if f.key in done:
            continue
        result = report_violation(
            db, vdb, violation_type=f.violation_type, detected_by="gps", passenger=passenger, ticket=ticket,
            train_number=train.number if train else None, line=ticket.line, coach=None, station=f.station,
            description=f.description, confidence=None, occurred_at=f.occurred_at, clip_path=None,
            evidence_notes=notes, fine_amount=None)
        db.add(GpsFlag(ticket_id=ticket.id, flag_key=f.key, violation_type=f.violation_type))
        reported.append({"ticket": ticket.ticket_code, "type": f.violation_type,
                         "description": f.description, "result": result})
    db.commit()
    return reported


def gps_off_due(*, now, valid_from, valid_until, dep, arr, last_ping) -> bool:
    """Pure rule (no database). True when location sharing was switched off during the journey:
    the ticket is valid, the train has left, the last location is old, and it went quiet while the
    train should still have been running (not in the last minutes before arrival, when people get off)."""
    if not (valid_from <= now <= valid_until):
        return False
    if now < dep:
        return False
    if last_ping >= arr - GPS_OFF_MARGIN:
        return False
    return now - last_ping >= GPS_OFF_AFTER


def _on_date(day, hhmm: str) -> datetime:
    return datetime.combine(day, time(int(hhmm[:2]), int(hhmm[3:5])))


def check_sharing_gap(db: Session, vdb, ticket: Ticket, now: datetime | None = None) -> dict | None:
    """Rs 10 challan if the passenger switched location sharing off during the journey. Once per ticket.
    Never fines: tickets without consent, printed tickets, passengers who never shared a point,
    journeys that already ended (an EXIT was recorded), or a ticket already flagged."""
    now = now or datetime.now()
    if not ticket.consent_gps or ticket.status != "active" or ticket.delivery == "print":
        return None
    if not (ticket.valid_from and ticket.valid_until and ticket.dep_time and ticket.arr_time):
        return None
    if _exit_row(db, ticket):
        return None
    if db.query(GpsFlag).filter(GpsFlag.ticket_id == ticket.id, GpsFlag.flag_key == "gps_off").first():
        return None
    last = (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "PING")
            .order_by(GateLog.logged_at.desc(), GateLog.id.desc()).first())
    if not last:
        return None
    dep = _on_date(ticket.journey_date, ticket.dep_time)
    arr = _on_date(ticket.journey_date, ticket.arr_time)
    if arr <= dep:
        arr += timedelta(days=1)
    last_t = utc_to_local(last.logged_at)
    if not gps_off_due(now=now, valid_from=ticket.valid_from, valid_until=ticket.valid_until,
                       dep=dep, arr=arr, last_ping=last_t):
        return None
    mins = int((now - last_t).total_seconds() // 60)
    description = (f"Location sharing was switched off during the journey {ticket.source} to {ticket.destination}. "
                   f"The last location was received at {_hm(last_t)}; nothing was received for {mins} minutes "
                   f"while the train was still running.")
    passenger = db.get(User, ticket.passenger_id)
    train = db.get(Train, ticket.train_id)
    stations = load_stations(db)
    recent = (db.query(GateLog).filter(GateLog.ticket_id == ticket.id, GateLog.event == "PING")
              .order_by(GateLog.logged_at.desc(), GateLog.id.desc()).limit(6).all())
    notes = gps_notes([(utc_to_local(l.logged_at), l.latitude, l.longitude) for l in recent], stations)
    result = report_violation(
        db, vdb, violation_type="gps_off", detected_by="gps", passenger=passenger, ticket=ticket,
        train_number=train.number if train else None, line=ticket.line, coach=None, station=None,
        description=description, confidence=None, occurred_at=last_t, clip_path=None,
        evidence_notes="Last locations before sharing stopped:\n" + notes, fine_amount=GPS_OFF_FINE)
    db.add(GpsFlag(ticket_id=ticket.id, flag_key="gps_off", violation_type="gps_off"))
    db.commit()
    return {"ticket": ticket.ticket_code, "type": "gps_off", "description": description, "result": result}


def run_sharing_gap_check(db: Session, vdb) -> list[dict]:
    """Checks every ticket that is valid right now for switched-off location sharing."""
    now = datetime.now()
    tickets = (db.query(Ticket)
               .filter(Ticket.consent_gps.is_(True), Ticket.status == "active",
                       Ticket.valid_from <= now, Ticket.valid_until >= now).all())
    found = []
    for t in tickets:
        try:
            r = check_sharing_gap(db, vdb, t, now)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            print("Sharing check failed:", exc)
            continue
        if r:
            found.append(r)
    return found


def run_all(db: Session, vdb, days: int = 3) -> dict:
    """Check every ticket that has GPS logs from the last `days` days."""
    ensure_stations(db)
    since = datetime.utcnow() - timedelta(days=days)
    ids = [r[0] for r in db.query(GateLog.ticket_id)
           .filter(GateLog.ticket_id.isnot(None), GateLog.logged_at >= since).distinct().all()]
    tickets = db.query(Ticket).filter(Ticket.id.in_(ids)).order_by(Ticket.id).all() if ids else []
    found = []
    for t in tickets:
        found.extend(check_ticket(db, vdb, t))
    found.extend(run_sharing_gap_check(db, vdb))
    return {"tickets_checked": len(tickets), "violations_reported": found}
