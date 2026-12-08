"""Phase 4 Violation Rules: Ticketless, Wrong-Coach, and Littering decision logic.

Rules implemented against the actual A.R.M.O.R PostgreSQL schema:
  - Ticketless:
      * Face matched with high confidence (ArcFace >= high_conf_arcface) to a
        registered passenger AND that passenger has NO valid active paid Ticket
        or RailPass for that train/date/time -> `ticketless` with confidence >= 0.85.
      * Moderate confidence (0.45..0.55) -> `ticketless` with confidence < 0.85
        so the backend routes it to `needs_review` for a TC to check.
      * Unmatched / occluded / low-score faces -> NEVER fined; sent with
        `passenger_id=None, confidence=None` -> `needs_review` with clip.
  - Wrong-coach:
      * Checked only when ticket/pass class (`Ticket.travel_class` /
        `RailPass.travel_class`) or `User.divyangjan_status` applies AND the
        camera's `--coach-type` (`first` or `divyangjan`) is configured.
      * Specific coach-number rosters and Ladies-coach enforcement are NOT in the
        current database schema (no `coaches` table or `gender` column) and are
        marked as future work.
  - Littering:
      * Combines Phase 3's `LitterEvent` (object separating from person and
        landing on the floor) with the person's face-match status.
"""
from __future__ import annotations

from datetime import datetime


HIGH_CONF_ARCFACE = 0.55  # Maps to 0.85 calibrated confidence (backend auto-challan cutoff)


def calibrate_face_confidence(
    arcface_score: float,
    *,
    base_threshold: float = 0.45,
    high_conf_arcface: float = HIGH_CONF_ARCFACE,
) -> float:
    """Map raw ArcFace cosine similarity into [0.0, 0.99] aligned with backend's 0.85 cutoff.

    * score < base_threshold       -> < 0.70 (needs_review)
    * base_threshold .. high_conf  -> 0.70 .. 0.84 (needs_review, TC verifies)
    * score >= high_conf_arcface   -> 0.85 .. 0.99 (high-confidence auto-challan eligible)
    """
    if arcface_score < base_threshold:
        return round(max(0.0, 0.69 * (arcface_score / max(base_threshold, 1e-6))), 3)
    if arcface_score < high_conf_arcface:
        span = max(1e-6, high_conf_arcface - base_threshold)
        frac = (arcface_score - base_threshold) / span
        return round(0.70 + 0.14 * frac, 3)
    extra = min(1.0, (arcface_score - high_conf_arcface) / 0.30)
    return round(min(0.99, 0.85 + 0.14 * extra), 3)


def find_valid_tickets_and_passes(db, passenger_id: int, train, event_at: datetime):
    """Return (active_tickets, active_passes) valid for this passenger, train, and timestamp."""
    from app.models import RailPass, Ticket

    active_tickets = []
    if train is not None:
        rows = db.query(Ticket).filter(
            Ticket.passenger_id == passenger_id,
            Ticket.journey_date == event_at.date(),
            Ticket.status == "active",
            Ticket.payment_status == "paid",
        ).all()
        for t in rows:
            if t.train_id != train.id and t.second_train_id != train.id:
                continue
            if t.valid_from and event_at < t.valid_from:
                continue
            if t.valid_until and event_at > t.valid_until:
                continue
            active_tickets.append(t)

    active_passes = []
    pass_rows = db.query(RailPass).filter(
        RailPass.passenger_id == passenger_id,
        RailPass.status.in_(("active", "approved")),
        RailPass.payment_status == "paid",
        RailPass.start_date <= event_at.date(),
        RailPass.end_date >= event_at.date(),
    ).all()
    for p in pass_rows:
        if train is not None and train.line and p.line and p.line.lower() != train.line.lower():
            continue
        active_passes.append(p)

    return active_tickets, active_passes


def evaluate_track_violations(
    *,
    track_id: int,
    camera: str,
    coach_type: str,
    train_number: str,
    train_exists: bool,
    matched_user,
    match_result: dict,
    active_tickets: list,
    active_passes: list,
    litter_events: list,
    face_threshold: float = 0.45,
    high_conf_arcface: float = HIGH_CONF_ARCFACE,
) -> list[dict]:
    """Return 0 or more violation payloads ready for POST /internal/violations."""
    violations: list[dict] = []
    score = float(match_result.get("score") or 0.0)
    votes = int(match_result.get("votes") or 0)
    frames_used = int(match_result.get("frames_used") or 0)
    reason = match_result.get("reason") or "unknown"

    is_matched = matched_user is not None
    calibrated = calibrate_face_confidence(
        score, base_threshold=face_threshold, high_conf_arcface=high_conf_arcface
    )
    high_conf = is_matched and score >= high_conf_arcface and votes >= 3

    # 1. Littering events detected by YOLO litter model + LitteringDetector temporal rule
    if litter_events:
        best_ev = max(litter_events, key=lambda e: e.confidence)
        if is_matched:
            violations.append({
                "violation_type": "littering",
                "passenger_id": matched_user.id,
                "ticket_id": active_tickets[0].id if active_tickets else None,
                "confidence": calibrated,
                "description": (
                    f"Littering detected in camera {camera} (track {track_id}): {best_ev.reason} "
                    f"Matched passenger {matched_user.name} (ArcFace {score:.3f}, votes {votes}/{frames_used})."
                ),
            })
        else:
            violations.append({
                "violation_type": "littering",
                "passenger_id": None,
                "ticket_id": None,
                "confidence": None,
                "description": (
                    f"Possible littering detected in camera {camera} (track {track_id}): {best_ev.reason} "
                    f"Identity uncertain ({reason}); TC review required."
                ),
            })

    # 2. Unmatched / low-confidence face -> NEVER fined; route to needs_review
    if not is_matched:
        violations.append({
            "violation_type": "ticketless",
            "passenger_id": None,
            "ticket_id": None,
            "confidence": None,
            "description": (
                f"Unidentified person in camera {camera}, track {track_id} ({reason}). "
                "No fine issued automatically; TC verification required."
            ),
        })
        return violations

    # 3. Matched passenger: check valid ticket / rail pass for this train & time
    has_travel_authority = bool(active_tickets or active_passes)
    if train_exists and not has_travel_authority:
        violations.append({
            "violation_type": "ticketless",
            "passenger_id": matched_user.id,
            "ticket_id": None,
            "confidence": calibrated if high_conf else min(0.84, calibrated),
            "description": (
                f"Passenger {matched_user.name} matched on train {train_number} (camera {camera}, "
                f"ArcFace {score:.3f}, votes {votes}/{frames_used}) with no valid active ticket or rail pass."
            ),
        })
        return violations

    # 4. Wrong-coach checks (only where DB schema supports it: travel_class and divyangjan_status)
    if coach_type == "first" and has_travel_authority:
        allowed_first = any(t.travel_class == "first" for t in active_tickets) or any(
            p.travel_class == "first" for p in active_passes
        )
        if not allowed_first:
            held_class = (
                active_tickets[0].travel_class if active_tickets else active_passes[0].travel_class
            )
            violations.append({
                "violation_type": "wrong_coach",
                "passenger_id": matched_user.id,
                "ticket_id": active_tickets[0].id if active_tickets else None,
                "confidence": calibrated if high_conf else min(0.84, calibrated),
                "description": (
                    f"Wrong-coach travel: {matched_user.name} holds a {held_class}-class ticket/pass "
                    f"for train {train_number}, detected in first-class camera {camera} "
                    f"(ArcFace {score:.3f}, votes {votes}/{frames_used})."
                ),
            })
    elif coach_type == "divyangjan":
        eligibility = matched_user.divyangjan_status or "unknown"
        if eligibility != "eligible":
            violations.append({
                "violation_type": "wrong_coach",
                "passenger_id": matched_user.id,
                "ticket_id": active_tickets[0].id if active_tickets else None,
                "confidence": None,  # Always requires TC document check
                "description": (
                    f"Possible Divyangjan coach entry by {matched_user.name} "
                    f"(eligibility={eligibility}). TC must verify documents before any challan."
                ),
            })

    return violations
