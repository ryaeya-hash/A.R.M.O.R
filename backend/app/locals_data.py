"""Sample Mumbai suburban (local train) network.

IMPORTANT: this is SAMPLE data for the prototype. Station order follows the real
lines, but timings are generated (a slow train every 15 min, a fast train every
20 min, an AC train every hour) and fares are approximate. It is NOT the official timetable.

Trans-Harbour is ONE line with two routes: Thane-Panvel and Thane-Vashi.
"""

TRANS_PANVEL = ["Thane", "Airoli", "Rabale", "Ghansoli", "Kopar Khairane", "Turbhe",
                "Juinagar", "Nerul", "Seawoods-Darave", "CBD Belapur", "Kharghar",
                "Mansarovar", "Khandeshwar", "Panvel"]
TRANS_VASHI = ["Thane", "Airoli", "Rabale", "Ghansoli", "Kopar Khairane", "Turbhe",
               "Sanpada", "Vashi"]
# every Trans-Harbour station in one list (the Vashi branch comes before the Panvel branch)
TRANS_ALL = TRANS_PANVEL[:6] + TRANS_VASHI[6:] + TRANS_PANVEL[6:]

LINES = {
    "Central": {
        "code": "C",
        "stations": ["CSMT", "Masjid", "Sandhurst Road", "Byculla", "Chinchpokli", "Currey Road",
                     "Parel", "Dadar", "Matunga", "Sion", "Kurla", "Vidyavihar", "Ghatkopar",
                     "Vikhroli", "Kanjurmarg", "Bhandup", "Nahur", "Mulund", "Thane", "Kalva",
                     "Mumbra", "Diva", "Kopar", "Dombivli", "Thakurli", "Kalyan"],
        "fast": ["CSMT", "Byculla", "Dadar", "Kurla", "Ghatkopar", "Mulund", "Thane",
                 "Dombivli", "Kalyan"],
    },
    "Western": {
        "code": "W",
        "stations": ["Churchgate", "Marine Lines", "Charni Road", "Grant Road", "Mumbai Central",
                     "Mahalaxmi", "Lower Parel", "Prabhadevi", "Dadar", "Matunga Road",
                     "Mahim Junction", "Bandra", "Khar Road", "Santacruz", "Vile Parle", "Andheri",
                     "Jogeshwari", "Ram Mandir", "Goregaon", "Malad", "Kandivali", "Borivali",
                     "Dahisar", "Mira Road", "Bhayandar", "Naigaon", "Vasai Road", "Nalasopara",
                     "Virar"],
        "fast": ["Churchgate", "Mumbai Central", "Dadar", "Bandra", "Andheri", "Borivali",
                 "Bhayandar", "Vasai Road", "Virar"],
    },
    "Harbour": {
        "code": "H",
        "stations": ["CSMT", "Masjid", "Sandhurst Road", "Dockyard Road", "Reay Road",
                     "Cotton Green", "Sewri", "Vadala Road", "GTB Nagar", "Chunabhatti", "Kurla",
                     "Tilak Nagar", "Chembur", "Govandi", "Mankhurd", "Vashi", "Sanpada",
                     "Juinagar", "Nerul", "Seawoods-Darave", "CBD Belapur", "Kharghar",
                     "Mansarovar", "Khandeshwar", "Panvel"],
        "fast": None,
    },
    "Trans-Harbour": {
        "code": "T",
        "stations": TRANS_ALL,
        "routes": [
            {"name": "Thane-Panvel", "code": "T", "stations": TRANS_PANVEL, "fast": None},
            {"name": "Thane-Vashi", "code": "V", "stations": TRANS_VASHI, "fast": None},
        ],
        "fast": None,
    },
}

SLOW_START, SLOW_END, SLOW_STEP = 300, 1410, 15   # 05:00 to 23:30, every 15 min
FAST_START, FAST_END, FAST_STEP = 310, 1390, 20   # 05:10 to 23:10, every 20 min
AC_START, AC_END, AC_STEP = 360, 1320, 60         # 06:00 to 22:00, every hour

# Station codes people type (sample list; the common ones follow the real codes)
STATION_CODES = {
    "CSMT": "CSMT", "Masjid": "MSD", "Sandhurst Road": "SNRD", "Byculla": "BY", "Chinchpokli": "CHG",
    "Currey Road": "CRD", "Parel": "PR", "Dadar": "DR", "Matunga": "MTN", "Sion": "SIN", "Kurla": "CLA",
    "Vidyavihar": "VVH", "Ghatkopar": "GC", "Vikhroli": "VK", "Kanjurmarg": "KJMG", "Bhandup": "BND",
    "Nahur": "NHU", "Mulund": "MLND", "Thane": "TNA", "Kalva": "KLVA", "Mumbra": "MBQ", "Diva": "DIVA",
    "Kopar": "KOPR", "Dombivli": "DI", "Thakurli": "TKL", "Kalyan": "KYN",
    "Churchgate": "CCG", "Marine Lines": "MEL", "Charni Road": "CYR", "Grant Road": "GTR",
    "Mumbai Central": "MMCT", "Mahalaxmi": "MX", "Lower Parel": "LPL", "Prabhadevi": "PBHD",
    "Matunga Road": "MRU", "Mahim Junction": "MM", "Bandra": "BA", "Khar Road": "KHAR",
    "Santacruz": "STC", "Vile Parle": "VLP", "Andheri": "ADH", "Jogeshwari": "JOS", "Ram Mandir": "RMAR",
    "Goregaon": "GMN", "Malad": "MDD", "Kandivali": "KILE", "Borivali": "BVI", "Dahisar": "DIC",
    "Mira Road": "MIRA", "Bhayandar": "BYR", "Naigaon": "NIG", "Vasai Road": "BSR", "Nalasopara": "NSP",
    "Virar": "VR",
    "Dockyard Road": "DKRD", "Reay Road": "RRD", "Cotton Green": "CTGN", "Sewri": "SWRI",
    "Vadala Road": "VDLR", "GTB Nagar": "GTBN", "Chunabhatti": "CHBR", "Tilak Nagar": "TKNG",
    "Chembur": "CMBR", "Govandi": "GV", "Mankhurd": "MNKD", "Vashi": "VSH", "Sanpada": "SNPD",
    "Juinagar": "JNJ", "Nerul": "NRL", "Seawoods-Darave": "SWDV", "CBD Belapur": "BEPR",
    "Kharghar": "KHAG", "Mansarovar": "MANR", "Khandeshwar": "KNDS", "Panvel": "PNVL",
    "Airoli": "AIRL", "Rabale": "RABE", "Ghansoli": "GNSL", "Kopar Khairane": "KPHN", "Turbhe": "TUH",
}
# other names people use
STATION_ALIASES = {
    "CSMT": ["CST", "VT", "Victoria Terminus", "Chhatrapati Shivaji"],
    "Mumbai Central": ["BCT", "Bombay Central"],
    "Mahim Junction": ["Mahim"],
    "Kopar Khairane": ["Khairane"],
    "Seawoods-Darave": ["Seawoods"],
    "CBD Belapur": ["Belapur"],
}


def fmt(minute: int) -> str:
    return f"{(minute // 60) % 24:02d}:{minute % 60:02d}"


def routes_of(line: str) -> list[dict]:
    """The routes of a line. Most lines have one; Trans-Harbour has two."""
    cfg = LINES[line]
    return cfg.get("routes") or [{"name": line, "code": cfg["code"], "stations": cfg["stations"],
                                  "fast": cfg["fast"]}]


def hops(line: str, a: str, b: str) -> int:
    """Number of stations between a and b on this line (within one route if they share one)."""
    for r in routes_of(line):
        st = r["stations"]
        if a in st and b in st:
            return abs(st.index(a) - st.index(b))
    st = LINES[line]["stations"]
    return abs(st.index(a) - st.index(b))


def fare(line: str, a: str, b: str, travel_class: str, service_type: str | None = None) -> float:
    """Approximate fare. AC trains have one AC fare for every class (a bit above first class)."""
    n = hops(line, a, b)
    base = 5 if n <= 4 else 10 if n <= 8 else 15 if n <= 14 else 20
    if (service_type or "").lower() == "ac":
        return float(int(base * 7.5 + 0.5))
    return float(base * 6 if travel_class == "first" else base)


def ac_stops(route: dict) -> list[str]:
    """AC trains stop at the fast-train stations, or at every second station when a route has no fast service."""
    if route["fast"]:
        return route["fast"]
    st = route["stations"]
    stops = st[::2]
    if st[-1] not in stops:
        stops = stops + [st[-1]]
    return stops


def generate_services(only_lines=None):
    for line, cfg in LINES.items():
        if only_lines is not None and line not in only_lines:
            continue
        for route in routes_of(line):
            slow = route["stations"]
            idx = {s: i for i, s in enumerate(slow)}
            plans = [("Slow", slow, SLOW_START, SLOW_END, SLOW_STEP)]
            if route["fast"]:
                plans.append(("Fast", route["fast"], FAST_START, FAST_END, FAST_STEP))
            plans.append(("AC", ac_stops(route), AC_START, AC_END, AC_STEP))
            for stype, stops, start, end, step in plans:
                for direction in ("DOWN", "UP"):
                    order = stops if direction == "DOWN" else list(reversed(stops))
                    for s in range(start, end + 1, step):
                        t = s
                        times = [(order[0], t)]
                        for prev, cur in zip(order, order[1:]):
                            n = abs(idx[cur] - idx[prev])
                            t += 3 * n if stype == "Slow" else max(4, 2 * n)
                            times.append((cur, t))
                        number = f"{route['code']}{stype[0]}{direction[0]}{fmt(s).replace(':', '')}"
                        yield {
                            "line": line,
                            "stype": stype,
                            "direction": direction,
                            "number": number,
                            "name": f"{line} {stype} {order[0]} to {order[-1]}",
                            "stops": times,
                        }


# ---------- stations, search by name or code, and changing trains ----------
def lines_of(station: str) -> list[str]:
    return [ln for ln, cfg in LINES.items() if station in cfg["stations"]]


def all_stations() -> list[dict]:
    """Every station once, with its code, other names and the lines that serve it."""
    seen: dict[str, list[str]] = {}
    for ln, cfg in LINES.items():
        for s in cfg["stations"]:
            seen.setdefault(s, []).append(ln)
    return sorted(
        ({"name": s, "code": STATION_CODES.get(s, ""), "aliases": STATION_ALIASES.get(s, []), "lines": ls}
         for s, ls in seen.items()),
        key=lambda x: x["name"])


def resolve_station(text: str | None) -> str | None:
    """'tna', 'Thane' or 'THANE' -> 'Thane'. None if it is not a known station."""
    if not text:
        return None
    t = text.strip().lower()
    for s in all_stations():
        if t == s["name"].lower() or t == s["code"].lower() or t in (a.lower() for a in s["aliases"]):
            return s["name"]
    return None


def direct_lines(a: str, b: str) -> list[str]:
    """Lines with a route that serves both stations (so a train can run from a to b)."""
    return [ln for ln in LINES
            if any(a in r["stations"] and b in r["stations"] for r in routes_of(ln))]


def _leg(a: str, b: str):
    ls = direct_lines(a, b)
    if not ls:
        return None
    return min(hops(ln, a, b) for ln in ls), ls


def connections(a: str, b: str, limit: int = 3) -> list[dict]:
    """Ways to get from a to b when no single train goes there: change at 1 station, else at 2."""
    if a == b or direct_lines(a, b):
        return []
    names = [s["name"] for s in all_stations()]
    hubs = [s for s in names if len(lines_of(s)) >= 2 and s not in (a, b)]
    found = []
    for x in hubs:
        l1, l2 = _leg(a, x), _leg(x, b)
        if l1 and l2:
            found.append((l1[0] + l2[0], [(a, x, l1[1]), (x, b, l2[1])]))
    if not found:
        for x in hubs:
            l1 = _leg(a, x)
            if not l1:
                continue
            for y in hubs:
                if y == x:
                    continue
                l2, l3 = _leg(x, y), _leg(y, b)
                if l2 and l3:
                    found.append((l1[0] + l2[0] + l3[0], [(a, x, l1[1]), (x, y, l2[1]), (y, b, l3[1])]))
    found.sort(key=lambda f: f[0])
    return [{"changes": len(legs) - 1,
             "change_at": [leg[1] for leg in legs[:-1]],
             "legs": [{"from": f, "to": t, "lines": ls} for f, t, ls in legs]}
            for _cost, legs in found[:limit]]
