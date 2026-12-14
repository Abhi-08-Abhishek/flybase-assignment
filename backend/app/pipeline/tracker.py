from __future__ import annotations

from dataclasses import dataclass, field
from ..schemas import DetectedObject, EntityTrack, TelemetryPacket


def canonicalize_object(obj: DetectedObject) -> tuple[str, str]:
    return obj.canonical_identity()


@dataclass
class TemporalEntityTracker:
    """Maintains whole-video context across non-adjacent frames and zone dwell history."""

    mission_id: str
    tracks: dict[str, EntityTrack] = field(default_factory=dict)
    _last_seen_frame: dict[str, int] = field(default_factory=dict)
    _consecutive_zone_person: dict[str, int] = field(default_factory=dict)
    _last_zone_person_frame: dict[str, int] = field(default_factory=dict)

    def update(
        self,
        frame_index: int,
        telemetry: TelemetryPacket,
        objects: list[DetectedObject],
    ) -> tuple[dict[str, int], int]:
        """Update cross-frame counts and return (repeat_counts_snapshot, consecutive_person_frames_in_zone)."""
        zone = telemetry.zone.lower().strip()
        seen_in_frame: set[str] = set()
        person_present = False

        for obj in objects:
            key, label = canonicalize_object(obj)
            if obj.category == "person":
                person_present = True
            if key in seen_in_frame:
                continue
            seen_in_frame.add(key)

            existing = self.tracks.get(key)
            if existing is None:
                self.tracks[key] = EntityTrack(
                    mission_id=self.mission_id,
                    canonical_key=key,
                    display_label=label,
                    category=obj.category,
                    seen_count=1,
                    first_seen=telemetry.clock_time,
                    last_seen=telemetry.clock_time,
                    zones_visited=[zone],
                    consecutive_zone_frames=1,
                )
            else:
                prev_idx = self._last_seen_frame.get(key, -999)
                # Count as a new visit/entry if absent for >=2 keyframes or zone changed
                is_new_visit = (frame_index - prev_idx) >= 2 or zone not in existing.zones_visited[-1:]
                if is_new_visit:
                    existing.seen_count += 1
                existing.last_seen = telemetry.clock_time
                if zone not in existing.zones_visited:
                    existing.zones_visited.append(zone)
            self._last_seen_frame[key] = frame_index

        if person_present:
            prev_p_frame = self._last_zone_person_frame.get(zone, -999)
            if frame_index - prev_p_frame <= 2:
                self._consecutive_zone_person[zone] = self._consecutive_zone_person.get(zone, 0) + 1
            else:
                self._consecutive_zone_person[zone] = 1
            self._last_zone_person_frame[zone] = frame_index
        else:
            self._consecutive_zone_person[zone] = 0

        repeat_snapshot = {k: t.seen_count for k, t in self.tracks.items()}
        return repeat_snapshot, self._consecutive_zone_person.get(zone, 0)

    def get_tracks(self) -> list[EntityTrack]:
        return sorted(self.tracks.values(), key=lambda t: (-t.seen_count, t.first_seen))
