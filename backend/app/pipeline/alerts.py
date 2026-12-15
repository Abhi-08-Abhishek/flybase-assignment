from __future__ import annotations

from ..rules import evaluate_security_rules
from ..schemas import AlertIncident, FrameAnalysis, TelemetryPacket


def build_alerts_for_frame(
    mission_id: str,
    frame_id: int,
    telemetry: TelemetryPacket,
    analysis: FrameAnalysis,
    repeat_counts: dict[str, tuple[str, int]],
    dwell_sec: int,
) -> list[AlertIncident]:
    """Combine deterministic security rule triggers with standard recommendations."""
    triggers = evaluate_security_rules(
        telemetry=telemetry,
        analysis=analysis,
        repeat_counts=repeat_counts,
        dwell_sec=dwell_sec,
    )
    incidents: list[AlertIncident] = []
    for trig in triggers:
        incidents.append(
            AlertIncident(
                mission_id=mission_id,
                frame_id=frame_id,
                clock_time=telemetry.clock_time,
                zone=telemetry.zone,
                severity=trig.severity,
                rule_id=trig.rule_id,
                title=trig.title,
                recommendation=trig.default_recommendation,
                subject=trig.subject,
            )
        )
    return incidents
