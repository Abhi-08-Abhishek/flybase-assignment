from __future__ import annotations

from dataclasses import dataclass, field
from ..config import settings
from ..vocab import canonical_identity, colors_clash
from ..schemas import AlertIncident, DetectedObject, EntityTrack, PersonBehavior, TelemetryPacket


_REF_LETTERS = {"vehicle": "V", "person": "P", "animal": "A", "package": "K", "other": "O"}
_TELEMETRY_RULES = {"LOW_BATTERY_RTH", "ALTITUDE_ANOMALY"}


@dataclass
class TemporalEntityTracker:
    """Maintains whole-video context across non-adjacent frames and zone dwell history."""

    mission_id: str
    tracks: dict[str, EntityTrack] = field(default_factory=dict)
    _last_seen_frame: dict[str, int] = field(default_factory=dict)
    _absent_since: dict[str, int] = field(default_factory=dict)
    _last_zone: dict[str, str] = field(default_factory=dict)
    _last_seen_sec: dict[str, int] = field(default_factory=dict)
    _last_observed_sec: int | None = None
    _person_zone: str | None = None
    _person_since: int = 0
    _person_timestamp: int = 0
    _active_alerts: set[tuple[str, str]] = field(default_factory=set)
    _reported_vehicle_visits: set[str] = field(default_factory=set)

    def _visits(self) -> dict[str, tuple[str, int]]:
        return {t.ref: (t.display_label, t.seen_count) for t in self.tracks.values()}

    def _resolve(self, obj: DetectedObject) -> tuple[str, str]:
        """Prefer a valid reference to a known object, otherwise match by colour, make and type."""
        for key, track in self.tracks.items():
            if (
                obj.track_ref and track.ref == obj.track_ref and track.category == obj.category
                and not (obj.category == "vehicle" and colors_clash(f"{obj.color or ''} {obj.label}", track.display_label))
            ):
                return key, track.display_label
        return canonical_identity(obj)

    def _next_number(self, category: str) -> int:
        """One above the highest in use, because an operator can remove objects in between."""
        return max((int(t.ref[1:]) for t in self.tracks.values() if t.category == category and t.ref[1:].isdigit()), default=0) + 1

    def forget_object(self, ref: str) -> None:
        """Drop an object the operator removed."""
        for key in [key for key, track in self.tracks.items() if track.ref == ref]:
            for memory in (self.tracks, self._last_seen_frame, self._absent_since, self._last_zone, self._last_seen_sec):
                memory.pop(key, None)
        self._reported_vehicle_visits = {visit for visit in self._reported_vehicle_visits if visit.split("#")[0] != ref}

    def forget_alert(self, alert: AlertIncident) -> None:
        """Let the same danger raise a new alert after the operator removed this one."""
        self._active_alerts = {key for key in self._active_alerts if key not in ((alert.rule_id, alert.zone), (alert.rule_id, "drone"))}

    def memory(self) -> str:
        """Known objects, most recent first, as context for the vision model."""
        recent = sorted(self.tracks.items(), key=lambda item: self._last_seen_frame.get(item[0], 0), reverse=True)[:20]
        return "\n".join(
            f"{t.ref}: {t.display_label} ({t.category}), visits {t.seen_count}, up to {t.max_count} at once, last seen {t.last_seen} at {self._last_zone.get(key, '')}"
            for key, t in recent
        ) or "None yet."

    def update(
        self,
        frame_index: int,
        telemetry: TelemetryPacket,
        objects: list[DetectedObject],
        observed: bool = True,
        behavior: PersonBehavior = "stationary",
        movement: str = "",
    ) -> tuple[dict[str, tuple[str, int]], int]:
        """Update cross-frame counts and return (visits per object ref, seconds a person has stayed in this zone).

        `movement` is "entering" or "leaving" when the operator's text says so.
        """
        zone = telemetry.zone.lower().strip()
        if not observed:
            return self._visits(), 0
        now = telemetry.timestamp_sec
        if self._last_observed_sec is not None and now - self._last_observed_sec > settings.person_gap_sec:
            # Nobody was watching in between, so a danger seen now is a new incident.
            self._active_alerts = {key for key in self._active_alerts if key[0] in _TELEMETRY_RULES}
        self._last_observed_sec = now
        if sum(o.category == "vehicle" for o in objects) != 1:
            movement = ""  # The text does not say which vehicle moved.
        seen_in_frame: dict[str, int] = {}
        person_present = False

        for obj in objects:
            key, label = self._resolve(obj)
            if obj.category == "person":
                person_present = True
            if key in seen_in_frame:
                seen_in_frame[key] += obj.count
                obj.track_ref = self.tracks[key].ref
                self.tracks[key].max_count = max(self.tracks[key].max_count, seen_in_frame[key])
                continue
            seen_in_frame[key] = obj.count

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
                    ref=f"{_REF_LETTERS[obj.category]}{self._next_number(obj.category)}",
                    max_count=obj.count,
                )
            else:
                # Zone movement alone is not a departure. Require absence, or entering the same place again much later.
                absent_since = self._absent_since.get(key)
                returned = absent_since is not None and now - absent_since >= settings.reentry_absence_sec
                entered_again = (
                    movement == "entering" and obj.category == "vehicle" and zone in existing.zones_visited
                    and now - self._last_seen_sec.get(key, now) > settings.person_gap_sec
                )
                if (returned or entered_again) and not (movement == "leaving" and obj.category == "vehicle"):
                    existing.seen_count += 1
                existing.last_seen = telemetry.clock_time
                existing.max_count = max(existing.max_count, obj.count)
                if zone not in existing.zones_visited:
                    existing.zones_visited.append(zone)
            obj.track_ref = self.tracks[key].ref
            self._last_seen_frame[key] = frame_index
            self._last_zone[key] = zone
            self._last_seen_sec[key] = now
            self._absent_since.pop(key, None)
            if movement == "leaving" and obj.category == "vehicle":
                self._absent_since[key] = now

        for key in self.tracks.keys() - seen_in_frame.keys():
            self._absent_since.setdefault(key, now)

        if not person_present or behavior == "moving":
            self._person_zone = None
            return self._visits(), 0
        if self._person_zone != zone or now - self._person_timestamp > settings.person_gap_sec:
            self._person_since = now
        self._person_zone, self._person_timestamp = zone, now
        return self._visits(), now - self._person_since

    def new_incidents(self, alerts: list[AlertIncident], visual_observation: bool = True) -> list[AlertIncident]:
        """Emit an incident when a condition starts, preserving visual state across skipped frames."""
        def incident_key(alert: AlertIncident) -> tuple[str, str]:
            if alert.rule_id == "REPEAT_VEHICLE_REENTRY":
                return alert.rule_id, alert.subject
            return alert.rule_id, "drone" if alert.rule_id in _TELEMETRY_RULES else alert.zone

        current = {incident_key(a) for a in alerts}
        fresh: list[AlertIncident] = []
        emitted: set[tuple[str, str]] = set()
        for alert in alerts:
            key = incident_key(alert)
            if alert.rule_id == "REPEAT_VEHICLE_REENTRY" and key[1] in self._reported_vehicle_visits:
                continue
            if key not in self._active_alerts and key not in emitted:
                fresh.append(alert)
                emitted.add(key)
                if alert.rule_id == "REPEAT_VEHICLE_REENTRY":
                    self._reported_vehicle_visits.add(key[1])
        if not visual_observation:
            current |= {key for key in self._active_alerts if key[0] not in _TELEMETRY_RULES}
        self._active_alerts = current
        return fresh

    def snapshot(self) -> dict:
        return {
            "tracks": {key: track.model_dump() for key, track in self.tracks.items()},
            "last_seen_frame": self._last_seen_frame,
            "absent_since": self._absent_since,
            "last_zone": self._last_zone,
            "last_seen_sec": self._last_seen_sec,
            "last_observed_sec": self._last_observed_sec,
            "person_zone": self._person_zone,
            "person_since": self._person_since,
            "person_timestamp": self._person_timestamp,
            "active_alerts": sorted(self._active_alerts),
            "reported_vehicle_visits": sorted(self._reported_vehicle_visits),
        }

    @classmethod
    def from_snapshot(cls, mission_id: str, data: dict) -> TemporalEntityTracker:
        return cls(
            mission_id=mission_id,
            tracks={k: EntityTrack.model_validate(v) for k, v in data.get("tracks", {}).items()},
            _last_seen_frame=data.get("last_seen_frame", {}),
            _absent_since=data.get("absent_since", {}),
            _last_zone=data.get("last_zone", {}),
            _last_seen_sec=data.get("last_seen_sec", {}),
            _last_observed_sec=data.get("last_observed_sec"),
            _person_zone=data.get("person_zone"),
            _person_since=data.get("person_since", 0),
            _person_timestamp=data.get("person_timestamp", 0),
            _active_alerts={tuple(key) for key in data.get("active_alerts", [])},
            _reported_vehicle_visits=set(data.get("reported_vehicle_visits", [])),
        )

    def get_tracks(self) -> list[EntityTrack]:
        return sorted(self.tracks.values(), key=lambda t: (-t.seen_count, t.first_seen))
