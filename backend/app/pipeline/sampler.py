from __future__ import annotations

from dataclasses import dataclass
from bisect import bisect_right
from pathlib import Path
import cv2
import numpy as np

from ..schemas import BoundingBox, FramePacket, TelemetryPacket
from ..time_utils import clock_to_seconds, format_clock


@dataclass
class SamplingStats:
    total_frames: int
    keyframes_kept: int

    @property
    def savings_pct(self) -> float:
        if self.total_frames <= 0:
            return 0.0
        return round((1.0 - (self.keyframes_kept / self.total_frames)) * 100.0, 1)


def _compute_frame_delta_and_boxes(
    prev_gray: np.ndarray | None,
    curr_bgr: np.ndarray,
) -> tuple[float, np.ndarray, list[BoundingBox]]:
    """Return normalized motion delta [0..1], current grayscale, and active motion boxes."""
    gray = cv2.cvtColor(curr_bgr, cv2.COLOR_BGR2GRAY)
    gray_blur = cv2.GaussianBlur(gray, (9, 9), 0)
    if prev_gray is None:
        return 1.0, gray_blur, []

    diff = cv2.absdiff(prev_gray, gray_blur)
    _, thresh = cv2.threshold(diff, 22, 255, cv2.THRESH_BINARY)
    thresh = cv2.dilate(thresh, None, iterations=2)
    motion_ratio = float(np.count_nonzero(thresh)) / float(thresh.size)

    # Pixel-difference motion regions (not object detector bounding boxes).
    h, w = curr_bgr.shape[:2]
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes: list[BoundingBox] = []
    min_area = (h * w) * 0.004
    for cnt in contours:
        if cv2.contourArea(cnt) < min_area:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        boxes.append(
            BoundingBox(
                x=round(x / w, 3),
                y=round(y / h, 3),
                w=round(bw / w, 3),
                h=round(bh / h, 3),
                label="motion_region",
            )
        )
    return round(min(motion_ratio * 4.0, 1.0), 4), gray_blur, boxes


def sample_video_keyframes(
    video_path: Path,
    mission_id: str,
    telemetry_series: list[TelemetryPacket],
    frames_out_dir: Path,
    motion_threshold: float = 0.045,
    heartbeat_sec: int = 8,
    max_seconds: int | None = None,
    min_gap_sec: int = 2,
) -> tuple[list[FramePacket], SamplingStats]:
    """Decode video at 1 FPS, save thumbnails, and mark the keyframes worth an AI look.

    A keyframe needs motion (at most one every `min_gap_sec`), a new zone, or a due heartbeat.
    """
    frames_out_dir.mkdir(parents=True, exist_ok=True)
    # Every decoder thread keeps full frames in memory: 4K video needs about 250 MB with 2 threads, 410 MB with 8.
    cap = cv2.VideoCapture(str(video_path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
    if not cap.isOpened():
        raise ValueError("This file is not a readable video. Please choose an MP4 file.")
    if max(cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) > 4096:
        cap.release()
        raise ValueError("Video is larger than 4K. Please choose a smaller version.")

    fps = cap.get(cv2.CAP_PROP_FPS)
    if not np.isfinite(fps) or fps <= 0:
        cap.release()
        raise ValueError("Video has no valid frame rate.")
    duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    if max_seconds is not None and duration > max_seconds + 0.05:
        cap.release()
        raise ValueError(f"Video exceeds the {max_seconds}-second limit; choose a shorter clip.")
    telemetry_series = sorted(telemetry_series, key=lambda item: item.timestamp_sec)
    telemetry_times = [item.timestamp_sec for item in telemetry_series]
    if len(set(telemetry_times)) != len(telemetry_times):
        cap.release()
        raise ValueError("Telemetry timestamps must be unique.")

    packets: list[FramePacket] = []
    prev_kept_gray: np.ndarray | None = None
    prev_zone: str | None = None
    last_kept_sec = -heartbeat_sec
    frame_idx = 0
    sec_idx = 0

    try:
        while True:
            if not cap.grab():
                break
            if frame_idx >= round(sec_idx * fps):
                ok, frame_bgr = cap.retrieve()
                if not ok:
                    break
                if max_seconds is not None and sec_idx >= max_seconds:
                    raise ValueError(f"Video exceeds the {max_seconds}-second limit.")
                height, width = frame_bgr.shape[:2]
                if width > 960:
                    frame_bgr = cv2.resize(frame_bgr, (960, max(1, round(height * 960 / width))), interpolation=cv2.INTER_AREA)
                # Hold the latest telemetry packet at or before the sample, never future data.
                telemetry_idx = bisect_right(telemetry_times, sec_idx) - 1
                if telemetry_idx >= 0:
                    latest = telemetry_series[telemetry_idx]
                    telemetry = latest.model_copy(update={
                        "timestamp_sec": sec_idx,
                        "clock_time": format_clock(clock_to_seconds(latest.clock_time) + sec_idx - latest.timestamp_sec),
                    })
                else:
                    telemetry = TelemetryPacket(
                        timestamp_sec=sec_idx,
                        clock_time=format_clock(12 * 3600 + sec_idx),
                        zone="unassigned",
                        drone_mode="SIMULATED_TELEMETRY",
                    )

                motion_score, curr_gray, boxes = _compute_frame_delta_and_boxes(
                    prev_kept_gray, frame_bgr
                )
                zone_changed = prev_zone is not None and telemetry.zone != prev_zone
                heartbeat_due = (sec_idx - last_kept_sec) >= heartbeat_sec
                is_keyframe = (
                    prev_kept_gray is None
                    or (motion_score >= motion_threshold and sec_idx - last_kept_sec >= min_gap_sec)
                    or zone_changed
                    or heartbeat_due
                )

                thumb_name = f"frame_{sec_idx:04d}.jpg"
                thumb_path = frames_out_dir / thumb_name
                if not cv2.imwrite(str(thumb_path), frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, 86]):
                    raise ValueError("Unable to save extracted video frame.")

                if is_keyframe:
                    prev_kept_gray = curr_gray
                    prev_zone = telemetry.zone
                    last_kept_sec = sec_idx

                packets.append(
                    FramePacket(
                        frame_index=sec_idx,
                        mission_id=mission_id,
                        telemetry=telemetry,
                        image_path=str(thumb_path),
                        image_url=f"/media/missions/{mission_id}/frames/{thumb_name}",
                        motion_score=motion_score,
                        is_keyframe=is_keyframe,
                        motion_boxes=boxes,
                    )
                )
                sec_idx += 1
            frame_idx += 1
    finally:
        cap.release()

    kept = sum(1 for p in packets if p.is_keyframe)
    return packets, SamplingStats(total_frames=len(packets), keyframes_kept=kept)
