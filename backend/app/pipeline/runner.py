from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterator

from ..config import settings
from ..schemas import EntityTrack, FrameAnalysis, FramePacket, IndexedFrame, AlertIncident
from .alerts import build_alerts_for_frame
from .analyzer import analyze_burst, parse_text_heuristically
from .tracker import TemporalEntityTracker


@dataclass
class ProcessedBlock:
    frames: list[IndexedFrame]
    alerts: list[AlertIncident]
    entities: list[EntityTrack]


def _blocks(packets: list[FramePacket], keyframes_per_block: int) -> Iterator[list[FramePacket]]:
    """Split packets so each block holds one burst of keyframes plus the skipped frames that follow them."""
    block: list[FramePacket] = []
    for packet in packets:
        if packet.is_keyframe and sum(p.is_keyframe for p in block) == keyframes_per_block:
            yield block
            block = []
        block.append(packet)
    if block:
        yield block


def _reuse_last_scene(packet: FramePacket, last: FrameAnalysis) -> FrameAnalysis:
    """A skipped frame keeps the last scene but is clearly marked as not analysed."""
    where = f"{packet.telemetry.zone.replace('_', ' ')}, {packet.telemetry.clock_time}"
    if last.analyzer_mode == "unavailable":
        return last.model_copy(update={"log_line": f"Visual analysis unavailable at {where}."})
    return last.model_copy(update={
        "activity": "static_continuation", "analyzer_mode": "cached",
        "log_line": f"Last observed scene reused at {where}; not re-analyzed.",
    })


def to_indexed_frame(packet: FramePacket, analysis: FrameAnalysis, frame_id: int) -> IndexedFrame:
    """Combine telemetry and analysis into the frame that is stored and shown."""
    return IndexedFrame(
        id=frame_id,
        mission_id=packet.mission_id,
        frame_index=packet.frame_index,
        **packet.telemetry.model_dump(),
        caption=analysis.caption,
        log_line=analysis.log_line,
        activity=analysis.activity,
        objects=analysis.objects,
        hazards=analysis.hazards,
        image_url=packet.image_url,
        motion_score=packet.motion_score,
        is_keyframe=packet.is_keyframe,
        analyzer_mode=analysis.analyzer_mode,
    )


def run_packets_through_pipeline(
    mission_id: str, packets: list[FramePacket], use_vlm: bool = True,
) -> tuple[list[IndexedFrame], list[AlertIncident], list[EntityTrack]]:
    """Process everything and return the combined result."""
    frames: list[IndexedFrame] = []
    alerts: list[AlertIncident] = []
    entities: list[EntityTrack] = []
    for block in iter_pipeline(mission_id, packets, use_vlm):
        frames += block.frames
        alerts += block.alerts
        entities = block.entities
    return frames, alerts, entities


def iter_pipeline(
    mission_id: str,
    packets: list[FramePacket],
    use_vlm: bool = True,
    tracker: TemporalEntityTracker | None = None,
    on_busy: Callable[[], bool] | None = None,
) -> Iterator[ProcessedBlock]:
    """Analyser -> object memory -> alert rules, one burst at a time so results can be shown immediately."""
    tracker = tracker or TemporalEntityTracker(mission_id=mission_id)
    last_analysis: FrameAnalysis | None = None
    frame_id = 0
    for block in _blocks(packets, max(1, settings.burst_size)):
        images = [p for p in block if p.is_keyframe and not p.raw_text]
        analyses = analyze_burst(images, tracker.memory(), on_busy) if use_vlm and images else {}
        indexed_frames: list[IndexedFrame] = []
        all_alerts: list[AlertIncident] = []
        for packet in block:
            if packet.is_keyframe or last_analysis is None:
                analysis = analyses.get(packet.frame_index) or parse_text_heuristically(packet)
                last_analysis = analysis
            else:
                analysis = _reuse_last_scene(packet, last_analysis)

            visual_observation = packet.is_keyframe and analysis.analyzer_mode != "unavailable"
            repeat_counts, dwell_sec = tracker.update(
                frame_index=packet.frame_index,
                telemetry=packet.telemetry,
                objects=analysis.objects,
                observed=visual_observation,
                behavior=analysis.person_behavior,
                movement=analysis.activity if analysis.analyzer_mode == "simulator" else "",
            )

            frame_id += 1
            indexed_frames.append(to_indexed_frame(packet, analysis, frame_id))

            # Telemetry safety runs even when expensive visual analysis is skipped.
            rule_analysis = analysis if visual_observation else FrameAnalysis(caption="", activity="unknown")
            frame_alerts = build_alerts_for_frame(
                mission_id=mission_id,
                frame_id=frame_id,
                telemetry=packet.telemetry,
                analysis=rule_analysis,
                repeat_counts=repeat_counts,
                dwell_sec=dwell_sec,
            )
            all_alerts.extend(tracker.new_incidents(frame_alerts, visual_observation))
        yield ProcessedBlock(indexed_frames, all_alerts, tracker.get_tracks())
