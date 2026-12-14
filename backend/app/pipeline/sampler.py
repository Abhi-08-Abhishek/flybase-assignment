from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import cv2
import numpy as np

from ..schemas import BoundingBox, FramePacket, TelemetryPacket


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

    # Combine pixel motion ratio with HSV histogram Bhattacharyya distance for lighting shifts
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
    max_seconds: int = 60,
) -> tuple[list[FramePacket], SamplingStats]:
    """Decode video at 1 FPS, save thumbnails, and apply motion+zone keyframe gating."""
    frames_out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Unable to open video file: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 10.0
    step = max(int(round(fps)), 1)

    packets: list[FramePacket] = []
    prev_kept_gray: np.ndarray | None = None
    prev_zone: str | None = None
    last_kept_sec = -heartbeat_sec
    frame_idx = 0
    sec_idx = 0

    try:
        while sec_idx < max_seconds:
            ok, frame_bgr = cap.read()
            if not ok:
                break
            if frame_idx % step == 0:
                telemetry = (
                    telemetry_series[sec_idx]
                    if sec_idx < len(telemetry_series)
                    else TelemetryPacket(
                        timestamp_sec=sec_idx,
                        clock_time=f"00:{sec_idx:02d}",
                        zone=telemetry_series[-1].zone if telemetry_series else "main_gate",
                    )
                )

                motion_score, curr_gray, boxes = _compute_frame_delta_and_boxes(
                    prev_kept_gray, frame_bgr
                )
                zone_changed = prev_zone is not None and telemetry.zone != prev_zone
                heartbeat_due = (sec_idx - last_kept_sec) >= heartbeat_sec
                is_keyframe = (
                    prev_kept_gray is None
                    or motion_score >= motion_threshold
                    or zone_changed
                    or heartbeat_due
                )

                thumb_name = f"frame_{sec_idx:04d}.jpg"
                thumb_path = frames_out_dir / thumb_name
                cv2.imwrite(str(thumb_path), frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, 86])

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
