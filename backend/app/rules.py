from __future__ import annotations

from dataclasses import dataclass
from .config import settings
from .schemas import FrameAnalysis, Severity, TelemetryPacket
from .site import ZONES


PERIMETER_ZONES = {"main_gate", "perimeter_north", "loading_bay", "east_fence"}
MIN_ALTITUDE_M, MAX_ALTITUDE_M, LOW_BATTERY_PCT = 5, 120, 20


@dataclass(frozen=True)
class RuleTrigger:
    rule_id: str
    severity: Severity
    title: str
    default_recommendation: str
    subject: str = ""


def parse_hour(clock_time: str) -> int:
    """Extract 24-hour integer from 'HH:MM' or 'HH:MM:SS' safely."""
    try:
        hour_str = clock_time.strip().split(":")[0]
        return int(hour_str) % 24
    except (ValueError, IndexError):
        return 12


def format_zone(zone: str) -> str:
    return zone.replace("_", " ").strip()


def is_night(clock_time: str) -> bool:
    hour, start, end = parse_hour(clock_time), settings.night_start_hour, settings.night_end_hour
    return hour >= start or hour < end if start > end else start <= hour < end


def describe_rules() -> list[dict[str, str]]:
    """The rules below in plain words, with the limits they really use."""
    *zones, last_zone = sorted(ZONES[z].label.lower() for z in PERIMETER_ZONES)
    night = f"{settings.night_start_hour:02d}:00 and {settings.night_end_hour:02d}:00"
    return [{"severity": severity, "text": text} for severity, text in (
        ("CRITICAL", "Fire or smoke, explosion, gas leak, weapon, break-in, or a person lying down. At any time, in any zone."),
        ("CRITICAL", f"A person stays in one zone for {settings.loiter_dwell_sec} seconds or more."),
        ("CRITICAL", f"A person between {night} at the {', '.join(zones)} or {last_zone}."),
        ("WARN", f"The same vehicle comes back after {settings.reentry_absence_sec} seconds or more."),
        ("WARN", f"Drone battery at {LOW_BATTERY_PCT}% or less."),
        ("WARN", f"Drone lower than {MIN_ALTITUDE_M} m or higher than {MAX_ALTITUDE_M} m."),
    )]


def evaluate_security_rules(
    telemetry: TelemetryPacket,
    analysis: FrameAnalysis,
    repeat_counts: dict[str, tuple[str, int]],
    dwell_sec: int,
) -> list[RuleTrigger]:
    """Evaluate deterministic security and safety policies with zero prompt drift."""
    triggers: list[RuleTrigger] = []
    zone_norm = telemetry.zone.lower().strip()
    zone_human = format_zone(zone_norm)

    has_person = any(o.category == "person" for o in analysis.objects)
    vehicles = [o for o in analysis.objects if o.category == "vehicle"]

    # Rule 0: emergencies apply at any hour and in any zone.
    hazards = set(analysis.hazards)
    people = sum(o.count for o in analysis.objects if o.category == "person")
    where = f"at {zone_human}, {telemetry.clock_time}."
    if hazards & {"fire", "smoke"}:
        seen = " and ".join(h for h in ("fire", "smoke") if h in hazards).capitalize()
        triggers.append(RuleTrigger("FIRE_SMOKE", "CRITICAL", f"{seen} {where}", "Call the fire service, keep the drone upwind at a safe height, and stream live video to responders."))
    if "explosion" in hazards:
        triggers.append(RuleTrigger("EXPLOSION", "CRITICAL", f"Explosion {where}", "Call emergency services, evacuate the area, and keep the drone at a safe distance."))
    if "gas_leak" in hazards:
        triggers.append(RuleTrigger("GAS_LEAK", "CRITICAL", f"Gas leak {where}", "Evacuate the area, avoid any spark, keep the drone away, and call the fire service."))
    if "weapon" in hazards:
        triggers.append(RuleTrigger("WEAPON_VISIBLE", "CRITICAL", f"Weapon visible {where}", "Call the police, keep guards back, and track from a safe distance."))
    if "intrusion" in hazards:
        who = f" by {people} {'person' if people == 1 else 'people'}" if people else ""
        triggers.append(RuleTrigger("PERIMETER_BREACH", "CRITICAL", f"Perimeter breach{who} {where}", "Track the intruder, dispatch guards to intercept, and lock nearby gates."))
    if "person_down" in hazards:
        triggers.append(RuleTrigger("PERSON_DOWN", "CRITICAL", f"Person down {where}", "Send medical help, hover over the person, and light the area."))
    # The same person does not also need a loitering or after-hours alert.
    person_handled = bool(hazards & {"weapon", "intrusion", "person_down"})

    # Rule 1: people stayed for the dwell time, or an operator typed "loitering". The AI's word alone is not enough.
    reported = analysis.person_behavior == "loitering" and analysis.analyzer_mode == "simulator"
    if has_person and not person_handled and (reported or dwell_sec >= settings.loiter_dwell_sec):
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
    elif has_person and not person_handled and is_night(telemetry.clock_time) and zone_norm in PERIMETER_ZONES:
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
        label, seen = repeat_counts.get(v.track_ref or "", (v.label, 1))
        if seen >= 2:
            triggers.append(
                RuleTrigger(
                    rule_id="REPEAT_VEHICLE_REENTRY",
                    severity="WARN",
                    title=(
                        f"{label} seen on {seen} separated visits this mission at "
                        f"{zone_human}, {telemetry.clock_time}."
                    ),
                    default_recommendation=(
                        f"Cross-check {label} against authorized visitor log and capture "
                        f"high-resolution plate frame at {zone_human}."
                    ),
                    subject=f"{v.track_ref}#{seen}",
                )
            )

    # Rule 4: Drone safety / telemetry geofence & battery checks
    if telemetry.altitude_m is not None and not MIN_ALTITUDE_M <= telemetry.altitude_m <= MAX_ALTITUDE_M:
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

    if telemetry.battery_pct is not None and telemetry.battery_pct <= LOW_BATTERY_PCT:
        triggers.append(
            RuleTrigger(
                rule_id="LOW_BATTERY_RTH",
                severity="WARN",
                title=f"Drone battery low ({telemetry.battery_pct}%) near {zone_human}.",
                default_recommendation="Trigger Return-to-Dock (RTD) after completing current waypoint.",
            )
        )

    return triggers
