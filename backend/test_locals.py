"""Quick self-test of the station search and train generator (no database).  Run:  python test_locals.py"""
from app.locals_data import (LINES, STATION_CODES, all_stations, connections, direct_lines, fare,
                             generate_services, resolve_station)
from app.stations_data import STATION_COORDS


def main():
    # one Trans-Harbour line, no separate Thane-Vashi line, and Vashi is on it
    assert list(LINES) == ["Central", "Western", "Harbour", "Trans-Harbour"], list(LINES)
    assert "Vashi" in LINES["Trans-Harbour"]["stations"]
    assert [r["name"] for r in LINES["Trans-Harbour"]["routes"]] == ["Thane-Panvel", "Thane-Vashi"]
    # every station has GPS coordinates and codes only name real stations
    names = {s["name"] for s in all_stations()}
    for n in names:
        assert n in STATION_COORDS, f"no coordinates: {n}"
    for n in STATION_CODES:
        assert n in names, f"code for unknown station {n}"
    # names and codes both work
    assert resolve_station("tna") == "Thane" and resolve_station(" THANE ") == "Thane"
    assert resolve_station("BVI") == "Borivali" and resolve_station("cst") == "CSMT"
    assert resolve_station("nowhere") is None
    # Thane is on Central and Trans-Harbour; Borivali only on Western
    thane = next(s for s in all_stations() if s["name"] == "Thane")
    assert thane["lines"] == ["Central", "Trans-Harbour"], thane
    # Thane to Borivali has no direct train: change at Dadar
    assert direct_lines("Thane", "Borivali") == []
    opt = connections("Thane", "Borivali")
    assert opt and opt[0]["change_at"] == ["Dadar"], opt
    assert opt[0]["legs"][0]["lines"] == ["Central"] and opt[0]["legs"][1]["lines"] == ["Western"]
    # Vashi to Borivali needs two changes
    opt2 = connections("Vashi", "Borivali")
    assert opt2 and opt2[0]["changes"] == 2, opt2
    # direct routes
    assert direct_lines("Thane", "Panvel") == ["Trans-Harbour"]
    assert direct_lines("Thane", "Vashi") == ["Trans-Harbour"]
    assert direct_lines("Vashi", "Panvel") == ["Harbour"]          # not on the Trans-Harbour routes
    assert connections("Thane", "Dadar") == []
    # AC fare is one fare for every class, above first class
    f1, f2, ac = fare("Central", "Thane", "CSMT", "first"), fare("Central", "Thane", "CSMT", "second"), \
        fare("Central", "Thane", "CSMT", "second", "ac")
    assert ac == fare("Central", "Thane", "CSMT", "first", "ac") and ac > f1 > f2, (f1, f2, ac)
    # the generator: unique train numbers, AC trains on every line, Vashi trains on Trans-Harbour
    sv = list(generate_services())
    numbers = [s["number"] for s in sv]
    assert len(numbers) == len(set(numbers)), "duplicate train numbers"
    assert all(len(n) <= 10 for n in numbers)
    for line in LINES:
        assert any(s["line"] == line and s["stype"] == "AC" for s in sv), f"no AC train on {line}"
    assert any(s["line"] == "Trans-Harbour" and s["stops"][-1][0] == "Vashi" and s["stype"] == "Slow" for s in sv)
    assert not any(s["line"] == "Thane-Vashi" for s in sv)
    # old train numbers are unchanged, so tickets already booked keep working
    assert "CSD0500" in numbers and "TSD0500" in numbers and "VSD0500" in numbers and "HSD0500" in numbers
    print(f"All station and train tests passed ({len(sv)} trains, {len(names)} stations).")


if __name__ == "__main__":
    main()
