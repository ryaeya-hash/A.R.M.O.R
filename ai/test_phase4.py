"""Phase 4 verification tests for ticketless, wrong-coach, littering, and /internal/violations."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
AI_DIR = ROOT / "ai"
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(AI_DIR))
sys.path.insert(0, str(BACKEND_DIR))

from litter_rule import LitterEvent
from violation_rules import calibrate_face_confidence, evaluate_track_violations


def test_violation_rules():
    u_ok = SimpleNamespace(id=6, name="Abigail Soj", divyangjan_status="unknown")
    u_div = SimpleNamespace(id=7, name="Divyangjan User", divyangjan_status="eligible")
    t_second = SimpleNamespace(id=101, travel_class="second")
    t_first = SimpleNamespace(id=102, travel_class="first")
    p_first = SimpleNamespace(id=201, travel_class="first")

    # 1. High-confidence match + no valid ticket on real train -> ticketless with conf >= 0.85
    v1 = evaluate_track_violations(
        track_id=1, camera="cam1", coach_type="unknown", train_number="HSD0800", train_exists=True,
        matched_user=u_ok, match_result={"score": 0.71, "votes": 5, "frames_used": 5, "reason": "verified_match"},
        active_tickets=[], active_passes=[], litter_events=[],
    )
    assert len(v1) == 1 and v1[0]["violation_type"] == "ticketless"
    assert v1[0]["passenger_id"] == 6 and v1[0]["confidence"] >= 0.85, v1

    # 2. Unmatched face -> NEVER fined (passenger_id=None, confidence=None)
    v2 = evaluate_track_violations(
        track_id=2, camera="cam1", coach_type="unknown", train_number="HSD0800", train_exists=True,
        matched_user=None, match_result={"score": 0.21, "votes": 0, "frames_used": 5, "reason": "below_threshold"},
        active_tickets=[], active_passes=[], litter_events=[],
    )
    assert len(v2) == 1 and v2[0]["passenger_id"] is None and v2[0]["confidence"] is None, v2

    # 3. Matched passenger WITH valid second-class ticket in general/unknown coach -> 0 violations
    v3 = evaluate_track_violations(
        track_id=3, camera="cam1", coach_type="second", train_number="HSD0800", train_exists=True,
        matched_user=u_ok, match_result={"score": 0.71, "votes": 5, "frames_used": 5, "reason": "verified_match"},
        active_tickets=[t_second], active_passes=[], litter_events=[],
    )
    assert v3 == [], v3

    # 4. Matched passenger WITH second-class ticket in FIRST-class coach -> wrong_coach
    v4 = evaluate_track_violations(
        track_id=4, camera="cam1", coach_type="first", train_number="HSD0800", train_exists=True,
        matched_user=u_ok, match_result={"score": 0.71, "votes": 5, "frames_used": 5, "reason": "verified_match"},
        active_tickets=[t_second], active_passes=[], litter_events=[],
    )
    assert len(v4) == 1 and v4[0]["violation_type"] == "wrong_coach" and v4[0]["ticket_id"] == 101, v4

    # 5. Matched passenger WITH first-class RailPass in first-class coach -> 0 violations
    v5 = evaluate_track_violations(
        track_id=5, camera="cam1", coach_type="first", train_number="HSD0800", train_exists=True,
        matched_user=u_ok, match_result={"score": 0.71, "votes": 5, "frames_used": 5, "reason": "verified_match"},
        active_tickets=[], active_passes=[p_first], litter_events=[],
    )
    assert v5 == [], v5

    # 6. Divyangjan coach: eligible -> ok; unknown -> wrong_coach with confidence=None (TC review)
    v6_ok = evaluate_track_violations(
        track_id=6, camera="cam1", coach_type="divyangjan", train_number="HSD0800", train_exists=True,
        matched_user=u_div, match_result={"score": 0.71, "votes": 5, "frames_used": 5, "reason": "verified_match"},
        active_tickets=[t_second], active_passes=[], litter_events=[],
    )
    assert v6_ok == [], v6_ok

    v6_unk = evaluate_track_violations(
        track_id=7, camera="cam1", coach_type="divyangjan", train_number="HSD0800", train_exists=True,
        matched_user=u_ok, match_result={"score": 0.71, "votes": 5, "frames_used": 5, "reason": "verified_match"},
        active_tickets=[t_second], active_passes=[], litter_events=[],
    )
    assert len(v6_unk) == 1 and v6_unk[0]["violation_type"] == "wrong_coach" and v6_unk[0]["confidence"] is None, v6_unk

    # 7. Littering + unmatched -> littering needs_review + ticketless needs_review
    ev = LitterEvent(person_track_id=8, start_frame=1, separation_frame=2, floor_frame=4, confidence=0.42, litter_bbox=(0, 0, 10, 10), reason="test")
    v7 = evaluate_track_violations(
        track_id=8, camera="cam1", coach_type="unknown", train_number="HSD0800", train_exists=True,
        matched_user=None, match_result={"score": 0.15, "votes": 0, "frames_used": 5, "reason": "below_threshold"},
        active_tickets=[], active_passes=[], litter_events=[ev],
    )
    assert [x["violation_type"] for x in v7] == ["littering", "ticketless"], v7
    assert all(x["confidence"] is None and x["passenger_id"] is None for x in v7), v7

    # 8. Confidence calibration boundaries
    assert calibrate_face_confidence(0.45) == 0.70
    assert calibrate_face_confidence(0.55) == 0.85
    assert calibrate_face_confidence(0.71) > 0.85
    print("PASS: All 8 Phase 4 rule unit checks succeeded.")


def test_internal_violations_endpoint():
    orig_cwd = os.getcwd()
    os.chdir(BACKEND_DIR)
    try:
        from fastapi import FastAPI
        from app.config import settings
        from app.database import Base
        from app.deps import get_db
        from app.models import User
        from app.routers import internal
        from app.violations_db import ViolationBase, get_vdb

        test_app = FastAPI()
        test_app.include_router(internal.router)

        eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        v_eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=eng)
        ViolationBase.metadata.create_all(bind=v_eng)
        TestSession = sessionmaker(bind=eng, autoflush=False, autocommit=False)
        TestVSession = sessionmaker(bind=v_eng, autoflush=False, autocommit=False)

        db = TestSession()
        p = User(name="Test Passenger", email="p@example.com", phone="9999999999", password_hash="x", role="passenger", is_verified=True)
        db.add(p)
        db.commit()
        pid = p.id
        db.close()

        def override_db():
            s = TestSession()
            try:
                yield s
            finally:
                s.close()

        def override_vdb():
            s = TestVSession()
            try:
                yield s
            finally:
                s.close()

        test_app.dependency_overrides[get_db] = override_db
        test_app.dependency_overrides[get_vdb] = override_vdb

        with tempfile.TemporaryDirectory() as tmpdir:
            orig_ev_dir = settings.evidence_dir
            settings.evidence_dir = tmpdir
            try:
                client = TestClient(test_app)
                dummy_mp4 = b"\x00\x00\x00\x18ftypmp42"

                # Invalid API key -> 401
                r_bad = client.post(
                    "/internal/violations",
                    headers={"X-API-Key": "wrong-key"},
                    data={"violation_type": "ticketless", "detected_by": "cctv"},
                )
                assert r_bad.status_code == 401, r_bad.text

                # High-conf matched ticketless -> challan_issued
                r_ch = client.post(
                    "/internal/violations",
                    headers={"X-API-Key": settings.internal_api_key},
                    data={
                        "violation_type": "ticketless",
                        "detected_by": "cctv",
                        "passenger_id": str(pid),
                        "train_number": "HSD0800",
                        "coach": "C1",
                        "confidence": "0.92",
                        "description": "Test high-conf ticketless",
                    },
                    files={"clip": ("clip.mp4", dummy_mp4, "video/mp4")},
                )
                assert r_ch.status_code == 200, r_ch.text
                d_ch = r_ch.json()
                assert d_ch["status"] == "challan_issued" and d_ch["challan_code"], d_ch

                # Unmatched face -> needs_review (never challan_issued)
                r_rev = client.post(
                    "/internal/violations",
                    headers={"X-API-Key": settings.internal_api_key},
                    data={
                        "violation_type": "ticketless",
                        "detected_by": "cctv",
                        "train_number": "HSD0800",
                        "coach": "C1",
                        "description": "Unmatched face",
                    },
                    files={"clip": ("clip2.mp4", dummy_mp4, "video/mp4")},
                )
                assert r_rev.status_code == 200, r_rev.text
                d_rev = r_rev.json()
                assert d_rev["status"] == "needs_review" and d_rev["challan_code"] is None, d_rev

                print(f"PASS: POST /internal/violations verified (challan={d_ch['status']}, unmatched={d_rev['status']}).")
            finally:
                settings.evidence_dir = orig_ev_dir
                test_app.dependency_overrides.clear()
    finally:
        os.chdir(orig_cwd)


if __name__ == "__main__":
    test_violation_rules()
    test_internal_violations_endpoint()
