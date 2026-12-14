from __future__ import annotations

from dataclasses import dataclass
from .schemas import DetectedObject, Severity, TelemetryPacket


NIGHT_HOURS = set(range(0, 5))  # 00:00 - 04:59
PERIMETER_ZONES = {"main_gate", "perimeter_north", "loading_bay", "east_fence"}


@dataclass(frozen=True)
class RuleTrigger:
    rule_id: str
    severity: Severity
    title: str
    default_recommendation: str


def parse_hour(clock_time: str) -> int:
    """Extract 24-hour integer from 'HH:MM' or 'HH:MM:SS' safely."""
    try:
        hour_str = clock_time.strip().split(":")[0]
        return int(hour_str) % 24
    except (ValueError, IndexError):
        return 12


def format_zone(zone: str) -> str:
    return zone.replace("_", " ").strip()


def evaluate_security_rules(
    telemetry: TelemetryPacket,
    objects: list[DetectedObject],
    activity: str,
    repeat_counts: dict[str, int],
    consecutive_person_frames: int,
    loiter_threshold: int = 3,
) -> list[RuleTrigger]:
    """Evaluate deterministic security and safety policies with zero prompt drift."""
    triggers: list[RuleTrigger] = []
    hour = parse_hour(telemetry.clock_time)
    is_night = hour in NIGHT_HOURS
    zone_norm = telemetry.zone.lower().strip()
    zone_human = format_zone(zone_norm)
    activity_lower = activity.lower()

    has_person = any(o.category == "person" for o in objects)
    vehicles = [o for o in objects if o.category == "vehicle"]

    # Rule 1: Person loitering (consecutive frames or explicit loitering activity)
    if has_person and (
        consecutive_person_frames >= loiter_threshold or "loiter" in activity_lower
    ):
        triggers.append(
            RuleTrigger(
                rule_id="ZONE_LOITERING",
                severity="CRITICAL",
                title=f"Person loitering at {zone_human}, {telemetry.clock_time}.",
                default_recommendation=(
                    f"Hold drone hover at 15m over {zone_human}, activate thermal/spotlight, "
                    "and dispatch perimeter security."
                ),
            )
        )
    # Rule 2: After-hours person in perimeter/entry zone (even on first frame)
    elif has_person and is_night and zone_norm in PERIMETER_ZONES:
        triggers.append(
            RuleTrigger(
                rule_id="NIGHT_PERIMETER_PERSON",
                severity="CRITICAL",
                title=f"After-hours person detected at {zone_human}, {telemetry.clock_time}.",
                default_recommendation=(
                    f"Maintain visual lock on subject at {zone_human}, sound dock deterrent, "
                    "and alert on-call guard immediately."
                ),
            )
        )

    # Rule 3: Repeat vehicle sighting across patrol timeline
    for v in vehicles:
        key, _ = v.canonical_identity()
        seen = repeat_counts.get(key, 1)
        if seen >= 2:
            triggers.append(
                RuleTrigger(
                    rule_id="REPEAT_VEHICLE_REENTRY",
                    severity="WARN",
                    title=(
                        f"{v.label} re-entered property ({seen}x today) at "
                        f"{zone_human}, {telemetry.clock_time}."
                    ),
                    default_recommendation=(
                        f"Cross-check {v.label} against authorized visitor log and capture "
                        f"high-resolution plate frame at {zone_human}."
                    ),
                )
            )

    # Rule 4: Drone safety / telemetry geofence & battery checks
    if telemetry.altitude_m < 5.0 or telemetry.altitude_m > 120.0:
        triggers.append(
            RuleTrigger(
                rule_id="ALTITUDE_ANOMALY",
                severity="WARN",
                title=(
                    f"Drone altitude anomaly ({telemetry.altitude_m:.1f}m) over "
                    f"{zone_human}, {telemetry.clock_time}."
                ),
                default_recommendation=(
                    "Restore autonomous patrol altitude band (12m–35m) and verify obstacle sensors."
                ),
            )
        )

    if telemetry.battery_pct <= 20:
        triggers.append(
            RuleTrigger(
                rule_id="LOW_BATTERY_RTH",
                severity="WARN",
                title=f"Drone battery low ({telemetry.battery_pct}%) near {zone_human}.",
                default_recommendation="Trigger Return-to-Dock (RTD) after completing current waypoint.",
            )
        )

    return triggers
