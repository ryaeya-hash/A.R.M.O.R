"""Sample Mumbai suburban (local train) network.

IMPORTANT: this is SAMPLE data for the prototype. Station order follows the real
lines, but timings are generated (a train every 15 min slow / 20 min fast) and
fares are approximate. It is NOT the official timetable.
"""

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
        "stations": ["Thane", "Airoli", "Rabale", "Ghansoli", "Kopar Khairane", "Turbhe",
                     "Juinagar", "Nerul", "Seawoods-Darave", "CBD Belapur", "Kharghar",
                     "Mansarovar", "Khandeshwar", "Panvel"],
        "fast": None,
    },
    "Thane-Vashi": {
        "code": "V",
        "stations": ["Thane", "Airoli", "Rabale", "Ghansoli", "Kopar Khairane", "Turbhe",
                     "Sanpada", "Vashi"],
        "fast": None,
    },
    "Thane-Vashi": {
        "code": "V",
        "stations": ["Thane", "Airoli", "Rabale", "Ghansoli", "Kopar Khairane", "Turbhe",
                     "Sanpada", "Vashi"],
        "fast": None,
    },
}

SLOW_START, SLOW_END, SLOW_STEP = 300, 1410, 15   # 05:00 to 23:30, every 15 min
FAST_START, FAST_END, FAST_STEP = 310, 1390, 20   # 05:10 to 23:10, every 20 min


def fmt(minute: int) -> str:
    return f"{(minute // 60) % 24:02d}:{minute % 60:02d}"


def fare(line: str, a: str, b: str, travel_class: str) -> float:
    st = LINES[line]["stations"]
    n = abs(st.index(a) - st.index(b))
    base = 5 if n <= 4 else 10 if n <= 8 else 15 if n <= 14 else 20
    return float(base * 6 if travel_class == "first" else base)


def generate_services(only_lines=None):
    for line, cfg in LINES.items():
        if only_lines is not None and line not in only_lines:
            continue
        slow = cfg["stations"]
        idx = {s: i for i, s in enumerate(slow)}
        plans = [("Slow", slow, SLOW_START, SLOW_END, SLOW_STEP)]
        if cfg["fast"]:
            plans.append(("Fast", cfg["fast"], FAST_START, FAST_END, FAST_STEP))
        for stype, stops, start, end, step in plans:
            for direction in ("DOWN", "UP"):
                order = stops if direction == "DOWN" else list(reversed(stops))
                for s in range(start, end + 1, step):
                    t = s
                    times = [(order[0], t)]
                    for prev, cur in zip(order, order[1:]):
                        hops = abs(idx[cur] - idx[prev])
                        t += 3 * hops if stype == "Slow" else max(4, 2 * hops)
                        times.append((cur, t))
                    number = f"{cfg['code']}{stype[0]}{direction[0]}{fmt(s).replace(':', '')}"
                    yield {
                        "line": line,
                        "stype": stype,
                        "direction": direction,
                        "number": number,
                        "name": f"{line} {stype} {order[0]} to {order[-1]}",
                        "stops": times,
                    }
