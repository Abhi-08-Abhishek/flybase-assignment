from __future__ import annotations

from google import genai
from google.genai import types

from ..config import settings
from ..rules import evaluate_security_rules
from ..schemas import AlertIncident, FrameAnalysis, TelemetryPacket


def _enrich_recommendation_with_llm(
    trigger_title: str,
    default_rec: str,
    telemetry: TelemetryPacket,
    context_summary: str,
    client: genai.Client | None,
) -> str:
    """Optionally refine drone operator recommendation using LLM context; never blocks on failure."""
    if client is None:
        return default_rec
    try:
        resp = client.models.generate_content(
            model=settings.gemini_vlm_model,
            contents=(
                "Write a concise 1-sentence drone security operator recommendation (max 24 words).\n"
                f"Alert: {trigger_title}\n"
                f"Telemetry: zone={telemetry.zone}, altitude={telemetry.altitude_m}m, battery={telemetry.battery_pct}%.\n"
                f"Cross-frame context: {context_summary}\n"
                f"Baseline SOP: {default_rec}"
            ),
            config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=80),
        )
        text = (resp.text or "").strip()
        return text if len(text) > 10 else default_rec
    except Exception:
        return default_rec


def build_alerts_for_frame(
    mission_id: str,
    frame_id: int,
    telemetry: TelemetryPacket,
    analysis: FrameAnalysis,
    repeat_counts: dict[str, int],
    consecutive_person_frames: int,
    context_summary: str = "",
    client: genai.Client | None = None,
    use_llm_sop: bool = False,
) -> list[AlertIncident]:
    """Combine deterministic security rule triggers with contextual drone recommendations."""
    triggers = evaluate_security_rules(
        telemetry=telemetry,
        objects=analysis.objects,
        activity=analysis.activity,
        repeat_counts=repeat_counts,
        consecutive_person_frames=consecutive_person_frames,
        loiter_threshold=settings.loiter_consecutive_frames,
    )
    incidents: list[AlertIncident] = []
    for trig in triggers:
        rec = (
            _enrich_recommendation_with_llm(
                trig.title,
                trig.default_recommendation,
                telemetry,
                context_summary,
                client,
            )
            if use_llm_sop
            else trig.default_recommendation
        )
        incidents.append(
            AlertIncident(
                mission_id=mission_id,
                frame_id=frame_id,
                clock_time=telemetry.clock_time,
                zone=telemetry.zone,
                severity=trig.severity,
                rule_id=trig.rule_id,
                title=trig.title,
                recommendation=rec,
            )
        )
    return incidents
