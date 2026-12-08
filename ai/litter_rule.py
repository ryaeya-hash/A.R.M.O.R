"""Phase 3 Temporal + Spatial Littering Rule.

Plain-English definition implemented here:
  Littering = a detected litter object starts near a tracked person (hand/body
  area), separates from that person across subsequent frames within a sliding
  time window, and lands on the floor/ground zone.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LitterEvent:
    person_track_id: int
    start_frame: int
    separation_frame: int
    floor_frame: int
    confidence: float
    litter_bbox: tuple[int, int, int, int]
    reason: str


@dataclass
class _LitterTrack:
    litter_id: int
    history: list[dict] = field(default_factory=list)
    source_person_id: int | None = None
    first_near_frame: int | None = None
    separated_frame: int | None = None
    floor_frames: int = 0
    triggered: bool = False


def _box_center(xyxy: tuple[int, int, int, int]) -> tuple[float, float]:
    x1, y1, x2, y2 = xyxy
    return 0.5 * (x1 + x2), 0.5 * (y1 + y2)


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(1, (ax2 - ax1) * (ay2 - ay1))
    area_b = max(1, (bx2 - bx1) * (by2 - by1))
    return inter / float(area_a + area_b - inter)


def _in_hand_or_body_zone(litter_xyxy: tuple[int, int, int, int], person_xyxy: tuple[int, int, int, int]) -> bool:
    """True when the litter object is inside/near a person's hand/torso region (upper 85% + slight margin)."""
    px1, py1, px2, py2 = person_xyxy
    pw = max(1, px2 - px1)
    ph = max(1, py2 - py1)
    cx, cy = _box_center(litter_xyxy)
    pad_x = 0.20 * pw
    return (px1 - pad_x <= cx <= px2 + pad_x) and (py1 <= cy <= py1 + 0.85 * ph)


def _is_separated_from_body(litter_xyxy: tuple[int, int, int, int], person_xyxy: tuple[int, int, int, int]) -> bool:
    """True once the litter object is clearly outside the person's upper body/hand box."""
    px1, py1, px2, py2 = person_xyxy
    pw = max(1, px2 - px1)
    ph = max(1, py2 - py1)
    cx, cy = _box_center(litter_xyxy)
    in_upper_body = (px1 - 0.05 * pw <= cx <= px2 + 0.05 * pw) and (py1 <= cy <= py1 + 0.78 * ph)
    return not in_upper_body


def _is_on_floor_zone(
    litter_xyxy: tuple[int, int, int, int],
    person_xyxy: tuple[int, int, int, int] | None,
    frame_height: int,
) -> bool:
    """True when the litter object is down near the person's feet or the lower floor area."""
    _, _, _, ly2 = litter_xyxy
    if person_xyxy is not None:
        _, py1, _, py2 = person_xyxy
        ph = max(1, py2 - py1)
        if ly2 >= py2 - 0.18 * ph:
            return True
    return ly2 >= 0.72 * frame_height


class LitteringDetector:
    """Stateful sliding-window detector linking tracked people and detected litter items."""

    def __init__(
        self,
        fps: float = 30.0,
        window_seconds: float = 3.0,
        min_floor_frames: int = 2,
        match_distance_px: float = 90.0,
    ):
        self.fps = max(1.0, float(fps))
        self.window_frames = max(5, int(round(window_seconds * self.fps)))
        self.min_floor_frames = min_floor_frames
        self.match_distance_px = match_distance_px
        self._next_id = 1
        self._tracks: dict[int, _LitterTrack] = {}
        self._last_person_boxes: dict[int, tuple[int, int, int, int]] = {}

    def update(
        self,
        frame_idx: int,
        frame_height: int,
        persons: dict[int, tuple[int, int, int, int]],
        litter_detections: list[tuple[tuple[int, int, int, int], float]],
    ) -> list[LitterEvent]:
        """Process one video frame and return any newly confirmed LitterEvent(s)."""
        for pid, pbox in persons.items():
            self._last_person_boxes[pid] = pbox

        # Match current litter detections to existing litter tracks
        unmatched_tracks = set(self._tracks.keys())
        assigned: list[tuple[int, tuple[int, int, int, int], float]] = []

        for lbox, lconf in litter_detections:
            lcx, lcy = _box_center(lbox)
            best_tid = None
            best_score = -1e9
            for tid in unmatched_tracks:
                prev = self._tracks[tid].history[-1]
                if frame_idx - prev["frame"] > max(6, int(0.5 * self.fps)):
                    continue
                pcx, pcy = _box_center(prev["bbox"])
                dist = ((lcx - pcx) ** 2 + (lcy - pcy) ** 2) ** 0.5
                overlap = _iou(lbox, prev["bbox"])
                if dist <= self.match_distance_px or overlap > 0.1:
                    score = overlap * 100.0 - dist
                    if score > best_score:
                        best_score = score
                        best_tid = tid
            if best_tid is not None:
                unmatched_tracks.remove(best_tid)
                assigned.append((best_tid, lbox, lconf))
            else:
                tid = self._next_id
                self._next_id += 1
                self._tracks[tid] = _LitterTrack(litter_id=tid)
                assigned.append((tid, lbox, lconf))

        events: list[LitterEvent] = []
        for tid, lbox, lconf in assigned:
            tr = self._tracks[tid]
            tr.history.append({"frame": frame_idx, "bbox": lbox, "conf": lconf})
            # Prune observations older than the sliding time window
            tr.history = [h for h in tr.history if frame_idx - h["frame"] <= self.window_frames]

            if tr.triggered:
                continue

            # Step 1: Associate litter object with the closest person whose hand/body zone it starts in
            if tr.source_person_id is None:
                best_pid = None
                best_dist = 1e9
                lcx, lcy = _box_center(lbox)
                for pid, pbox in persons.items():
                    if _in_hand_or_body_zone(lbox, pbox):
                        pcx, pcy = _box_center(pbox)
                        d = ((lcx - pcx) ** 2 + (lcy - pcy) ** 2) ** 0.5
                        if d < best_dist:
                            best_dist = d
                            best_pid = pid
                if best_pid is not None:
                    tr.source_person_id = best_pid
                    tr.first_near_frame = frame_idx
                continue

            # Check if window expired since it was near the person
            if tr.first_near_frame is not None and (frame_idx - tr.first_near_frame) > self.window_frames:
                tr.source_person_id = None
                tr.first_near_frame = None
                tr.separated_frame = None
                tr.floor_frames = 0
                continue

            pbox = persons.get(tr.source_person_id) or self._last_person_boxes.get(tr.source_person_id)
            if pbox is None:
                continue

            # Step 2: Check separation from the person's body/hand area (and downward motion)
            start_cy = _box_center(tr.history[0]["bbox"])[1]
            curr_cy = _box_center(lbox)[1]
            moved_down = curr_cy >= start_cy - 5.0
            if tr.separated_frame is None:
                if _is_separated_from_body(lbox, pbox) and moved_down:
                    tr.separated_frame = frame_idx
                else:
                    continue

            # Step 3: Check that the separated litter object lands in the floor zone
            if _is_on_floor_zone(lbox, pbox, frame_height) and _is_separated_from_body(lbox, pbox):
                tr.floor_frames += 1
            if tr.floor_frames >= self.min_floor_frames:
                tr.triggered = True
                peak_conf = max(h["conf"] for h in tr.history)
                events.append(
                    LitterEvent(
                        person_track_id=tr.source_person_id,
                        start_frame=tr.first_near_frame or tr.history[0]["frame"],
                        separation_frame=tr.separated_frame,
                        floor_frame=frame_idx,
                        confidence=float(peak_conf),
                        litter_bbox=lbox,
                        reason=(
                            f"Object near track {tr.source_person_id} at frame {tr.first_near_frame}, "
                            f"separated at frame {tr.separated_frame}, landed on floor by frame {frame_idx}."
                        ),
                    )
                )

        # Clean up stale inactive tracks
        stale = [
            tid for tid, tr in self._tracks.items()
            if tr.history and (frame_idx - tr.history[-1]["frame"]) > self.window_frames
        ]
        for tid in stale:
            del self._tracks[tid]

        return events
