from __future__ import annotations

from google import genai
from google.genai import types

from ..config import settings
from ..schemas import EntityTrack, FrameAnalysis, FramePacket, IndexedFrame, AlertIncident
from .alerts import build_alerts_for_frame
from .analyzer import analyze_frame_packet
from .tracker import TemporalEntityTracker


def summarize_mission_deterministic(
    title: str,
    frames: list[IndexedFrame],
    entities: list[EntityTrack],
    alerts: list[AlertIncident],
) -> str:
    """Create a factual 1-sentence mission summary when LLM summary is skipped or offline."""
    if not frames:
        return f"{title}: No frames recorded yet."
    zones = sorted({f.zone.replace("_", " ") for f in frames})
    critical_count = sum(1 for a in alerts if a.severity == "CRITICAL")
    entity_bits = [
        f"{e.display_label} ({e.seen_count}x)" for e in entities[:3]
    ]
    entity_str = ", ".join(entity_bits) if entity_bits else "no vehicles or intruders"
    alert_str = (
        f"{critical_count} critical security alert(s) raised"
        if critical_count
        else f"{len(alerts)} operational notice(s)"
    )
    return (
        f"Patrol covered {', '.join(zones)} across {len(frames)} frames, detecting "
        f"{entity_str} with {alert_str}."
    )


def generate_mission_summary(
    title: str,
    frames: list[IndexedFrame],
    entities: list[EntityTrack],
    alerts: list[AlertIncident],
    use_llm: bool = True,
) -> str:
    """Produce a one-sentence AI summary grounded in indexed frames, entities, and alerts."""
    fallback = summarize_mission_deterministic(title, frames, entities, alerts)
    if not use_llm or not settings.gemini_api_key.strip() or not frames:
        return fallback

    try:
        client = genai.Client(api_key=settings.gemini_api_key.strip())
        logs = "\n".join(f"- [{f.clock_time}] {f.log_line}" for f in frames[:25])
        alert_lines = "\n".join(f"- [{a.severity}] {a.title}" for a in alerts[:10]) or "None"
        resp = client.models.generate_content(
            model=settings.gemini_vlm_model,
            contents=(
                "Write exactly ONE concise sentence summarizing this drone security patrol.\n"
                f"Mission: {title}\nLogs:\n{logs}\nAlerts:\n{alert_lines}"
            ),
            config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=90),
        )
        text = (resp.text or "").strip().replace("\n", " ")
        return text if len(text) > 15 else fallback
    except Exception:
        return fallback


def run_packets_through_pipeline(
    mission_id: str,
    packets: list[FramePacket],
    precomputed_analyses: dict[int, FrameAnalysis] | None = None,
    use_vlm: bool = True,
) -> tuple[list[IndexedFrame], list[AlertIncident], list[EntityTrack]]:
    """Run FramePackets through analyzer -> temporal tracker -> hybrid alert engine."""
    tracker = TemporalEntityTracker(mission_id=mission_id)
    indexed_frames: list[IndexedFrame] = []
    all_alerts: list[AlertIncident] = []
    last_analysis: FrameAnalysis | None = None

    for idx, packet in enumerate(packets):
        if precomputed_analyses and packet.frame_index in precomputed_analyses:
            analysis = precomputed_analyses[packet.frame_index]
        elif packet.is_keyframe or last_analysis is None:
            analysis = analyze_frame_packet(packet, use_vlm=use_vlm)
            last_analysis = analysis
        else:
            # Non-keyframe inherits static scene caption with current telemetry timestamp
            zone_human = packet.telemetry.zone.replace("_", " ")
            analysis = FrameAnalysis(
                caption=last_analysis.caption,
                objects=last_analysis.objects,
                activity="static_continuation",
                log_line=f"Static scene continued at {zone_human}, {packet.telemetry.clock_time}.",
                analyzer_mode="cached",
            )

        repeat_counts, consec_person = tracker.update(
            frame_index=packet.frame_index,
            telemetry=packet.telemetry,
            objects=analysis.objects,
        )

        frame_id = idx + 1
        frame_obj = IndexedFrame(
            id=frame_id,
            mission_id=mission_id,
            frame_index=packet.frame_index,
            timestamp_sec=packet.telemetry.timestamp_sec,
            clock_time=packet.telemetry.clock_time,
            zone=packet.telemetry.zone,
            lat=packet.telemetry.lat,
            lon=packet.telemetry.lon,
            altitude_m=packet.telemetry.altitude_m,
            battery_pct=packet.telemetry.battery_pct,
            drone_mode=packet.telemetry.drone_mode,
            caption=analysis.caption,
            log_line=analysis.log_line,
            activity=analysis.activity,
            objects=analysis.objects,
            image_url=packet.image_url,
            motion_score=packet.motion_score,
            is_keyframe=packet.is_keyframe,
            analyzer_mode=analysis.analyzer_mode,
        )
        indexed_frames.append(frame_obj)

        if packet.is_keyframe:
            ctx = "; ".join(f"{t.display_label} ({t.seen_count}x)" for t in tracker.get_tracks()[:4])
            frame_alerts = build_alerts_for_frame(
                mission_id=mission_id,
                frame_id=frame_id,
                telemetry=packet.telemetry,
                analysis=analysis,
                repeat_counts=repeat_counts,
                consecutive_person_frames=consec_person,
                context_summary=ctx,
                use_llm_sop=False,
            )
            all_alerts.extend(frame_alerts)

    return indexed_frames, all_alerts, tracker.get_tracks()
