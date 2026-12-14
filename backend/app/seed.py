from __future__ import annotations

from pathlib import Path
import cv2
import numpy as np

from .config import settings
from .index.store import SecurityIndexStore
from .pipeline.runner import generate_mission_summary, run_packets_through_pipeline
from .pipeline.sampler import sample_video_keyframes
from .schemas import (
    DetectedObject,
    FrameAnalysis,
    FramePacket,
    MissionInfo,
    TelemetryPacket,
)


def _draw_hud(
    frame: np.ndarray,
    mission_title: str,
    clock_time: str,
    zone: str,
    alt_m: float,
    battery: int,
    night: bool = False,
) -> np.ndarray:
    h, w = frame.shape[:2]
    accent = (90, 235, 130) if night else (255, 210, 80)
    # Top telemetry bar
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, 34), (15, 20, 28), -1)
    cv2.addWeighted(overlay, 0.72, frame, 0.28, 0, frame)
    cv2.putText(
        frame,
        f"FLYTBASE DRONE-01  |  {clock_time}  |  ZONE: {zone.upper()}  |  ALT: {alt_m:.1f}m  |  BAT: {battery}%",
        (14, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        accent,
        1,
        cv2.LINE_AA,
    )
    # Crosshair reticle
    cx, cy = w // 2, h // 2
    cv2.line(frame, (cx - 14, cy), (cx + 14, cy), accent, 1)
    cv2.line(frame, (cx, cy - 14), (cx, cy + 14), accent, 1)
    return frame


def _draw_property_base(night: bool = False) -> np.ndarray:
    w, h = 640, 360
    img = np.zeros((h, w, 3), dtype=np.uint8)
    # Ground
    img[:, :] = (22, 34, 28) if night else (58, 92, 58)
    # Driveway & garage apron
    road_col = (38, 44, 52) if night else (88, 92, 98)
    cv2.rectangle(img, (0, 140), (w, 230), road_col, -1)
    cv2.rectangle(img, (440, 60), (610, 290), (45, 52, 60) if night else (112, 118, 126), -1)
    # Garage roof structure
    cv2.rectangle(img, (470, 42), (615, 130), (35, 42, 54) if night else (142, 146, 152), -1)
    cv2.putText(img, "GARAGE", (505, 92), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 235, 240), 1)
    # Main gate pillars
    cv2.rectangle(img, (65, 115), (85, 142), (170, 175, 185), -1)
    cv2.rectangle(img, (65, 228), (85, 255), (170, 175, 185), -1)
    cv2.line(img, (75, 142), (75, 228), (70, 190, 240), 2)
    cv2.putText(img, "MAIN GATE", (22, 106), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (210, 220, 230), 1)
    return img


def _draw_truck(img: np.ndarray, x: int, y: int, label: str = "Blue Ford F150") -> None:
    # Truck body (blue pickup in BGR)
    cv2.rectangle(img, (x, y), (x + 68, y + 32), (195, 95, 25), -1)
    cv2.rectangle(img, (x + 42, y + 3), (x + 64, y + 29), (225, 140, 55), -1)
    # Windshield & bed
    cv2.rectangle(img, (x + 48, y + 6), (x + 58, y + 26), (40, 48, 56), -1)
    cv2.rectangle(img, (x + 4, y + 4), (x + 38, y + 28), (150, 70, 18), -1)
    # Detection box overlay
    cv2.rectangle(img, (x - 4, y - 4), (x + 72, y + 36), (255, 195, 40), 1)
    cv2.putText(img, label, (x - 4, y - 9), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 225, 120), 1)


def _draw_person(img: np.ndarray, x: int, y: int, label: str = "Person") -> None:
    cv2.circle(img, (x, y), 7, (110, 235, 255), -1)
    cv2.circle(img, (x, y), 13, (60, 80, 255), 1)
    cv2.putText(img, label, (x - 18, y - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (110, 130, 255), 1)


def _write_video(path: Path, frames_bgr: list[np.ndarray], fps: float = 4.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames_bgr[0].shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (w, h))
    try:
        for f in frames_bgr:
            # Repeat 4 subframes per 1-second step so 1 FPS sampling reads cleanly
            for _ in range(int(fps)):
                writer.write(f)
    finally:
        writer.release()


def _build_daytime_vehicle_mission(store: SecurityIndexStore, missions_dir: Path) -> None:
    mission_id = "daytime_vehicle_patrol"
    mdir = missions_dir / mission_id
    video_path = mdir / "patrol.mp4"

    # 16 seconds of patrol:
    # sec 0-2: Blue Ford F150 enters Main Gate (08:14)
    # sec 3-9: Static empty perimeter (should be skipped by Keyframe Gatekeeper!)
    # sec 10-13: Blue Ford F150 returns and parks at Garage (12:00)
    # sec 14-15: Static garage scene
    raw_frames: list[np.ndarray] = []
    telemetry_list: list[TelemetryPacket] = []
    clock_map = [
        "08:14", "08:14", "08:15",
        "09:30", "09:30", "09:30", "09:30", "09:30", "09:30", "09:30",
        "12:00", "12:00", "12:01", "12:01",
        "12:05", "12:05",
    ]
    zone_map = [
        "main_gate", "main_gate", "main_gate",
        "perimeter_north", "perimeter_north", "perimeter_north", "perimeter_north", "perimeter_north", "perimeter_north", "perimeter_north",
        "garage", "garage", "garage", "garage",
        "garage", "garage",
    ]
    precomputed: dict[int, FrameAnalysis] = {}

    for sec in range(16):
        img = _draw_property_base(night=False)
        zone = zone_map[sec]
        clock = clock_map[sec]
        if sec in (0, 1, 2):
            tx = 85 + sec * 52
            _draw_truck(img, tx, 168)
            precomputed[sec] = FrameAnalysis(
                caption=f"A blue Ford F150 pickup truck enters through the main gate at {clock}.",
                objects=[DetectedObject(category="vehicle", color="Blue", label="Blue Ford F150", count=1, confidence=0.96)],
                activity="vehicle_entering",
                log_line=f"Blue Ford F150 spotted at main gate, {clock}.",
                analyzer_mode="cached",
            )
        elif sec in (10, 11, 12, 13):
            tx = 320 + (sec - 10) * 38
            _draw_truck(img, tx, 168)
            precomputed[sec] = FrameAnalysis(
                caption=f"The blue Ford F150 returns along the driveway and stops at the garage at {clock}.",
                objects=[DetectedObject(category="vehicle", color="Blue", label="Blue Ford F150", count=1, confidence=0.97)],
                activity="vehicle_parked" if sec >= 12 else "vehicle_entering",
                log_line=f"Blue Ford F150 spotted at garage, {clock}.",
                analyzer_mode="cached",
            )
        else:
            precomputed[sec] = FrameAnalysis(
                caption=f"Clear perimeter view over {zone.replace('_', ' ')} with no vehicles or people.",
                objects=[],
                activity="clear_patrol",
                log_line=f"Perimeter clear at {zone.replace('_', ' ')}, {clock}.",
                analyzer_mode="cached",
            )

        _draw_hud(img, "Daytime Vehicle Patrol", clock, zone, 18.5, 92 - sec, night=False)
        raw_frames.append(img)
        telemetry_list.append(
            TelemetryPacket(
                timestamp_sec=sec,
                clock_time=clock,
                zone=zone,
                lat=18.5204 + sec * 0.00005,
                lon=73.8567 + sec * 0.00004,
                altitude_m=18.5,
                battery_pct=92 - sec,
                drone_mode="PATROL",
            )
        )

    _write_video(video_path, raw_frames, fps=4.0)
    packets, stats = sample_video_keyframes(
        video_path=video_path,
        mission_id=mission_id,
        telemetry_series=telemetry_list,
        frames_out_dir=mdir / "frames",
        motion_threshold=settings.motion_threshold,
        heartbeat_sec=settings.heartbeat_sec,
    )
    frames, alerts, entities = run_packets_through_pipeline(
        mission_id=mission_id,
        packets=packets,
        precomputed_analyses=precomputed,
        use_vlm=False,
    )
    summary = generate_mission_summary(
        "Daytime Vehicle Patrol — Repeat Entry Tracking",
        frames,
        entities,
        alerts,
        use_llm=False,
    )
    store.save_mission(
        mission=MissionInfo(
            id=mission_id,
            title="Daytime Vehicle Patrol — Repeat Entry Tracking",
            source_type="video",
            one_line_summary=summary,
            video_url=f"/media/missions/{mission_id}/patrol.mp4",
            total_frames=stats.total_frames,
            keyframes_analyzed=stats.keyframes_kept,
            vlm_savings_pct=stats.savings_pct,
            alert_count=len(alerts),
            created_at="2026-12-14T12:05:00+00:00",
        ),
        frames=frames,
        alerts=alerts,
        entities=entities,
    )


def _build_midnight_loiter_mission(store: SecurityIndexStore, missions_dir: Path) -> None:
    mission_id = "midnight_gate_loiter"
    mdir = missions_dir / mission_id
    video_path = mdir / "patrol.mp4"

    # 12 seconds of night patrol:
    # sec 0-3: Clear perimeter at east fence (00:00)
    # sec 4-9: Person loitering near main_gate (00:01 - 00:04) -> triggers NIGHT_PERIMETER_PERSON + ZONE_LOITERING!
    # sec 10-11: Person leaves / clear
    raw_frames: list[np.ndarray] = []
    telemetry_list: list[TelemetryPacket] = []
    precomputed: dict[int, FrameAnalysis] = {}

    for sec in range(12):
        img = _draw_property_base(night=True)
        if sec < 4:
            zone = "east_fence"
            clock = "00:00"
            precomputed[sec] = FrameAnalysis(
                caption="Empty east fence perimeter under low-light night surveillance.",
                objects=[],
                activity="clear_patrol",
                log_line=f"East fence clear, {clock}.",
                analyzer_mode="cached",
            )
        elif sec <= 9:
            zone = "main_gate"
            clock = f"00:0{sec - 3}"
            px = 100 + ((sec % 3) * 14)
            py = 178 + (((sec + 1) % 2) * 16)
            _draw_person(img, px, py, "Person (Loitering)")
            precomputed[sec] = FrameAnalysis(
                caption=f"Unidentified person pacing and loitering outside the main gate at {clock}.",
                objects=[DetectedObject(category="person", label="Person", count=1, confidence=0.95)],
                activity="loitering",
                log_line=f"Person loitering at main gate, {clock}.",
                analyzer_mode="cached",
            )
        else:
            zone = "main_gate"
            clock = "00:07"
            precomputed[sec] = FrameAnalysis(
                caption="Main gate area cleared after security deterrent activation.",
                objects=[],
                activity="clear_patrol",
                log_line=f"Main gate clear, {clock}.",
                analyzer_mode="cached",
            )

        _draw_hud(img, "Midnight Perimeter Patrol", clock, zone, 15.0, 79 - sec, night=True)
        raw_frames.append(img)
        telemetry_list.append(
            TelemetryPacket(
                timestamp_sec=sec,
                clock_time=clock,
                zone=zone,
                lat=18.5210,
                lon=73.8562,
                altitude_m=15.0,
                battery_pct=79 - sec,
                drone_mode="NIGHT_GUARD",
            )
        )

    _write_video(video_path, raw_frames, fps=4.0)
    packets, stats = sample_video_keyframes(
        video_path=video_path,
        mission_id=mission_id,
        telemetry_series=telemetry_list,
        frames_out_dir=mdir / "frames",
        motion_threshold=settings.motion_threshold,
        heartbeat_sec=settings.heartbeat_sec,
    )
    frames, alerts, entities = run_packets_through_pipeline(
        mission_id=mission_id,
        packets=packets,
        precomputed_analyses=precomputed,
        use_vlm=False,
    )
    summary = generate_mission_summary(
        "Midnight Perimeter Patrol — Gate Loitering Alert",
        frames,
        entities,
        alerts,
        use_llm=False,
    )
    store.save_mission(
        mission=MissionInfo(
            id=mission_id,
            title="Midnight Perimeter Patrol — Gate Loitering Alert",
            source_type="video",
            one_line_summary=summary,
            video_url=f"/media/missions/{mission_id}/patrol.mp4",
            total_frames=stats.total_frames,
            keyframes_analyzed=stats.keyframes_kept,
            vlm_savings_pct=stats.savings_pct,
            alert_count=len(alerts),
            created_at="2026-12-14T00:07:00+00:00",
        ),
        frames=frames,
        alerts=alerts,
        entities=entities,
    )


def _build_simulator_sandbox_mission(store: SecurityIndexStore) -> None:
    mission_id = "simulator_sandbox"
    sim_steps = [
        ("08:00", "main_gate", "Frame 1: Blue Ford F150 entering main gate", 18.0, 95),
        ("09:15", "loading_bay", "Frame 2: white delivery van unloading package at loading bay", 20.0, 91),
        ("12:00", "garage", "Frame 3: Blue Ford F150 spotted at garage", 16.0, 86),
        ("00:01", "main_gate", "Frame 4: Person loitering near main gate at midnight", 15.0, 74),
    ]
    packets = [
        FramePacket(
            frame_index=i,
            mission_id=mission_id,
            telemetry=TelemetryPacket(
                timestamp_sec=i * 30,
                clock_time=clk,
                zone=zn,
                altitude_m=alt,
                battery_pct=bat,
                drone_mode="SIMULATOR",
            ),
            raw_text=desc,
            motion_score=0.25,
            is_keyframe=True,
        )
        for i, (clk, zn, desc, alt, bat) in enumerate(sim_steps)
    ]
    frames, alerts, entities = run_packets_through_pipeline(
        mission_id=mission_id, packets=packets, use_vlm=False
    )
    summary = generate_mission_summary(
        "Interactive Telemetry & Text Simulator",
        frames,
        entities,
        alerts,
        use_llm=False,
    )
    store.save_mission(
        mission=MissionInfo(
            id=mission_id,
            title="Interactive Telemetry & Text Simulator",
            source_type="simulator",
            one_line_summary=summary,
            video_url=None,
            total_frames=len(frames),
            keyframes_analyzed=len(frames),
            vlm_savings_pct=0.0,
            alert_count=len(alerts),
            created_at="2026-12-14T00:01:00+00:00",
        ),
        frames=frames,
        alerts=alerts,
        entities=entities,
    )


def seed_default_missions(store: SecurityIndexStore, missions_dir: Path | None = None) -> None:
    """Seed realistic patrol missions on first boot so dashboard and Q&A work out-of-the-box."""
    if store.list_missions():
        return
    mdir = missions_dir or settings.resolved_missions_dir
    mdir.mkdir(parents=True, exist_ok=True)
    _build_daytime_vehicle_mission(store, mdir)
    _build_midnight_loiter_mission(store, mdir)
    _build_simulator_sandbox_mission(store)
