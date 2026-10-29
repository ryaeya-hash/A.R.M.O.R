"""Quick self-test of the GPS rules (no database needed).  Run:  python test_gps_check.py"""
from datetime import date, datetime, timedelta

import app.gps_check as gps
from app.gps_check import derive_visits, evaluate, find_exit, gps_off_due, nearest_station, point_speeds
from app.locals_data import LINES
from app.stations_data import STATION_COORDS

T0 = datetime(2026, 10, 26, 9, 0, 0)


def pts(station, start, n=3):
    lat, lon = STATION_COORDS[station]
    return [(start + timedelta(seconds=30 * i), lat + 0.0003, lon) for i in range(n)]


def run(entry, exit_, ticket_type="single", times=None, jdate=date(2026, 10, 26)):
    return evaluate(line="Central", source="Thane", destination="Dadar", ticket_type=ticket_type,
                    journey_date=jdate, valid_from=T0, entry=entry, exit_=exit_,
                    activity_times=times or [T0])


def keys(findings):
    return sorted(f.key for f in findings)


def journey(*legs):
    """legs: ('stay', station, n_pings) or ('ride', from, to, minutes) -> list of (time, lat, lon)"""
    out, t = [], T0
    for leg in legs:
        if leg[0] == "stay":
            la, lo = STATION_COORDS[leg[1]]
            for i in range(leg[2]):
                out.append((t, la + 0.0002 * (i % 2), lo)); t += timedelta(seconds=30)
        else:
            (la, lo), (lb, ob) = STATION_COORDS[leg[1]], STATION_COORDS[leg[2]]
            n = leg[3] * 2
            for i in range(1, n + 1):
                f = i / n
                out.append((t + timedelta(seconds=30 * i), la + (lb - la) * f, lo + (ob - lo) * f))
            t += timedelta(seconds=30 * n)
    return out


def exit_of(points):
    pts, speeds = point_speeds(points)
    ex = find_exit(pts, speeds, STATION_COORDS)
    return ex.station if ex else None


def main():
    # every station used by a line has coordinates
    for line, cfg in LINES.items():
        for s in cfg["stations"]:
            assert s in STATION_COORDS, f"missing coordinates: {s} ({line})"
    # station matching
    lat, lon = STATION_COORDS["Dadar"]
    assert nearest_station(lat + 0.0003, lon, STATION_COORDS)[0] == "Dadar"
    assert nearest_station(lat + 0.05, lon, STATION_COORDS) is None
    # one ping at a station is not enough; two are
    assert derive_visits(pts("Thane", T0, 1), STATION_COORDS) == []
    v = derive_visits(pts("Thane", T0) + pts("Dadar", T0 + timedelta(minutes=30)), STATION_COORDS)
    assert [x.station for x in v] == ["Thane", "Dadar"]
    # rules (Thane -> Dadar runs UP the Central line, towards CSMT)
    assert keys(run(("Thane", T0 + timedelta(minutes=5)), ("Dadar", T0 + timedelta(minutes=40)))) == []
    assert keys(run(("Kalyan", T0), None)) == ["wrong_station:board"]          # boarded before source
    assert keys(run(("Mulund", T0), None)) == []                                # boarded later: fine
    assert keys(run(("Borivali", T0), None)) == ["wrong_station:board"]        # not on the Central line
    assert keys(run(None, ("CSMT", T0))) == ["wrong_station:exit"]             # beyond destination
    assert keys(run(None, ("Parel", T0))) == ["wrong_station:exit"]            # one stop past Dadar
    assert keys(run(None, ("Kurla", T0))) == []                                 # got off early: fine
    # late boarding is switched off: boarding late is only a note to the passenger, never a fine
    assert gps.ENFORCE_LATE_BOARDING is False
    assert keys(run(("Thane", T0 + timedelta(minutes=61)), None)) == []
    assert keys(run(("Thane", T0 + timedelta(minutes=59)), None)) == []
    # ...but the rule still works if someone turns the switch back on
    gps.ENFORCE_LATE_BOARDING = True
    assert keys(run(("Thane", T0 + timedelta(minutes=61)), None)) == ["late_boarding"]
    assert keys(run(("Thane", T0 + timedelta(minutes=59)), None)) == []
    assert keys(run(("Thane", T0 + timedelta(hours=5)), None, ticket_type="return")) == []
    gps.ENFORCE_LATE_BOARDING = False
    assert keys(run(None, None, ticket_type="return", times=[T0 + timedelta(days=1)])) == ["return_expired"]
    assert keys(run(None, None, ticket_type="return", times=[T0])) == []
    # exit detection (real time, no need to wait for the ticket to expire)
    assert exit_of(journey(("stay", "Thane", 3), ("ride", "Thane", "Dadar", 40), ("stay", "Dadar", 6))) == "Dadar"
    assert exit_of(journey(("stay", "Thane", 3), ("ride", "Thane", "Dadar", 40), ("stay", "Dadar", 2))) is None   # 1-minute train stop
    assert exit_of(journey(("stay", "Thane", 20))) is None                       # only waiting on the platform
    assert exit_of(journey(("stay", "Thane", 3), ("ride", "Thane", "Dadar", 40), ("stay", "Dadar", 2),
                           ("ride", "Dadar", "CSMT", 8), ("stay", "CSMT", 6))) == "CSMT"   # train stopped 1 min at Dadar, rode on
    # location switched off during the journey (Rs 10)
    dep, arr = T0, T0 + timedelta(minutes=40)
    vf, vu = T0 - timedelta(hours=1), T0 + timedelta(minutes=100)
    def off(now_min, last_min, **kw):
        a = dict(now=T0 + timedelta(minutes=now_min), valid_from=vf, valid_until=vu, dep=dep, arr=arr,
                 last_ping=T0 + timedelta(minutes=last_min))
        a.update(kw)
        return gps_off_due(**a)
    assert off(25, 5) is True                       # quiet for 20 min in mid-journey
    assert off(14, 5) is False                      # only 9 minutes quiet: phone signal, tunnel
    assert off(15, 5) is True                       # exactly 10 minutes
    assert off(25, 35) is False                     # last location in the last 10 min before arrival: getting off
    assert off(-5, -20) is False                    # train has not left yet
    assert off(120, 5) is False                     # ticket already expired
    print("All GPS rule tests passed.")


if __name__ == "__main__":
    main()
