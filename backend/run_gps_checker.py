"""Runs the GPS violation check automatically, once a minute, until you press Ctrl+C.

Usage (second Git Bash window, backend folder, venv active):
    python run_gps_checker.py          # keeps running
    python run_gps_checker.py --once   # one check, then stop
Leave it running next to the backend while you demo. Each round it looks at every ticket with
recent GPS pings, detects boarding and exit, and reports new violations (never twice).
"""
import sys
import time
import traceback
from datetime import datetime

from app.deps import get_db
from app.gps_check import run_all
from app.violations_db import get_vdb

INTERVAL_SECONDS = 60


def open_session(dep):
    g = dep()
    return next(g) if hasattr(g, "__next__") else g


def main():
    once = "--once" in sys.argv
    print(f"GPS checker started (every {INTERVAL_SECONDS} s). Press Ctrl+C to stop.")
    while True:
        db, vdb = open_session(get_db), open_session(get_vdb)
        try:
            result = run_all(db, vdb, days=3)
            found = result["violations_reported"]
            print(f"[{datetime.now():%H:%M:%S}] checked {result['tickets_checked']} ticket(s), "
                  f"{len(found)} new violation(s)")
            for f in found:
                print(f"    {f['ticket']}: {f['type']} - {f['description']}")
        except Exception:
            traceback.print_exc()
        finally:
            for s in (db, vdb):
                if s is not None and hasattr(s, "close"):
                    s.close()
        if once:
            break
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
