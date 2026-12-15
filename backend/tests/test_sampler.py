import cv2
import numpy as np
import pytest

from app.pipeline.sampler import sample_video_keyframes
from app.schemas import TelemetryPacket


@pytest.fixture
def clip(tmp_path):
    def make(moving: bool, seconds: int = 24):
        path = tmp_path / "clip.mp4"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 2, (160, 90))
        for i in range(seconds * 2):
            image = np.zeros((90, 160, 3), dtype=np.uint8)
            if moving:
                image[:, (i * 23) % 160:(i * 23) % 160 + 60] = 255
            writer.write(image)
        writer.release()
        return path
    return make


def kept(path, tmp_path, telemetry=(), **options):
    packets, _ = sample_video_keyframes(path, "t", list(telemetry), tmp_path / "frames", **options)
    return [p.frame_index for p in packets if p.is_keyframe]


def test_constant_motion_is_capped_to_one_keyframe_every_two_seconds(clip, tmp_path):
    assert kept(clip(moving=True), tmp_path) == list(range(0, 24, 2))


def test_zone_change_inside_the_gap_is_still_kept(clip, tmp_path):
    telemetry = [TelemetryPacket(timestamp_sec=0, clock_time="12:00", zone="garage"), TelemetryPacket(timestamp_sec=3, clock_time="12:00:03", zone="main_gate")]
    assert kept(clip(moving=True), tmp_path, telemetry)[:4] == [0, 2, 3, 5]


def test_static_clip_keeps_only_the_heartbeat(clip, tmp_path):
    assert kept(clip(moving=False), tmp_path) == [0, 8, 16]


def test_gap_can_be_changed(clip, tmp_path):
    assert kept(clip(moving=True), tmp_path, min_gap_sec=4) == list(range(0, 24, 4))
