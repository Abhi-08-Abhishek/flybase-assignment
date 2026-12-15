"""Local measurements and saved AI runs; never invented scores."""
from __future__ import annotations

import hashlib
import json
import math
import tempfile
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from app.config import BACKEND_ROOT, settings
from app.pipeline.analyzer import parse_text_heuristically
from app.pipeline.runner import run_packets_through_pipeline
from app.schemas import AlertBenchmarkRow, ExperimentMetricRow, ExperimentsPayload, FramePacket, TelemetryPacket

from .evaluate_vision import METHODS, clip_packets, vision_report

VERIFICATION_PATH = Path(__file__).with_name("verification.json")
BENCHMARKS_PATH = Path(__file__).with_name("benchmarks.json")


def source_fingerprint() -> str:
    digest = hashlib.sha256()
    for folder in ("app", "tests", "experiments"):
        for path in sorted((BACKEND_ROOT / folder).rglob("*.py")):
            digest.update(path.relative_to(BACKEND_ROOT).as_posix().encode())
            digest.update(path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").encode("utf-8"))
    return digest.hexdigest()


def verified_tests() -> list[dict[str, str]]:
    try:
        report = json.loads(VERIFICATION_PATH.read_text(encoding="utf-8"))
        if report["source_sha256"] != source_fingerprint():
            return []
        return [{**case, "coverage": f"pytest run {report['generated_at']}"} for case in report["cases"]]
    except (OSError, ValueError, KeyError):
        return []


def _benchmark_sampling(usd: dict[str, float]) -> list[ExperimentMetricRow]:
    """Run the real sampler on the bundled car-park clip with different settings."""
    adaptive = {"motion_threshold": settings.motion_threshold, "heartbeat_sec": settings.heartbeat_sec}
    policies = [
        ("Every second, 1 frame per call", {"motion_threshold": 0.0, "min_gap_sec": 1}, "single"),
        ("Every second, 6 frames per call", {"motion_threshold": 0.0, "min_gap_sec": 1}, "burst_memory"),
        ("Motion gate, 1 s gap", {**adaptive, "min_gap_sec": 1}, "burst_memory"),
        (f"Motion gate, {settings.min_keyframe_gap_sec} s gap (used)", {**adaptive, "min_gap_sec": settings.min_keyframe_gap_sec}, "burst_memory"),
        ("Motion gate, 4 s gap", {**adaptive, "min_gap_sec": 4}, "burst_memory"),
    ]
    rows = []
    for name, options, method in policies:
        started = time.perf_counter()
        with tempfile.TemporaryDirectory() as folder:
            _, stats = clip_packets("car_park", Path(folder), "bench", **options)
        elapsed_ms = (time.perf_counter() - started) * 1000
        rows.append(ExperimentMetricRow(
            strategy=name, frames_processed=stats.total_frames, keyframes=stats.keyframes_kept,
            vlm_calls=math.ceil(stats.keyframes_kept / METHODS[method][1]), savings_pct=stats.savings_pct,
            avg_latency_ms=round(elapsed_ms / stats.total_frames, 2),
            est_cost_per_drone_hour_usd=round(3600 * stats.keyframes_kept / stats.total_frames * usd.get(method, 0), 2),
            evidence="Frames and calls measured on the clip. Cost = measured tokens per frame x list price.",
        ))
    return rows


def _packet(i: int, text: str, clock: str = "12:00", zone: str = "main_gate", **telemetry) -> FramePacket:
    return FramePacket(frame_index=i, mission_id="benchmark", raw_text=text, telemetry=TelemetryPacket(
        timestamp_sec=i * 15, clock_time=clock, zone=zone, **telemetry,
    ))


def _text_parser_measurement() -> list[ExperimentMetricRow]:
    samples = [
        ("Blue Ford F150 entering main gate", {"vehicle"}),
        ("Person walking at garage", {"person"}),
        ("No person or vehicle visible", set()),
        ("Empty perimeter", set()),
        ("A deer crossing the fence", {"animal"}),
        ("An unattended package near gate", {"package"}),
        ("White van and person near garage", {"vehicle", "person"}),
        ("A scarlet wall at garage", set()),
        ("No vehicle visible but a person is walking", {"person"}),
        ("A dog near a parcel", {"animal", "package"}),
    ]
    started = time.perf_counter()
    found = expected = 0
    for i, (text, categories) in enumerate(samples):
        result = parse_text_heuristically(_packet(i, text))
        actual = {obj.category for obj in result.objects}
        found += len(actual & categories)
        expected += len(categories)
    elapsed = (time.perf_counter() - started) * 1000
    return [ExperimentMetricRow(
        strategy="Text simulator: 10 labeled descriptions", frames_processed=len(samples), keyframes=0, vlm_calls=0,
        savings_pct=100.0, avg_latency_ms=round(elapsed / len(samples), 3),
        event_recall_pct=round(100 * found / max(expected, 1), 1), est_cost_per_drone_hour_usd=0,
        evidence="Measured category recall on ten authored text descriptions only; not video perception accuracy.",
    )]


def _benchmark_alerting_suite() -> tuple[list[AlertBenchmarkRow], list[dict]]:
    scenarios = [
        ("normal delivery", [_packet(0, "White van entering gate")], set()),
        ("vehicle moves between zones", [_packet(i, "Blue Ford F150 parked", zone=z) for i, z in enumerate(["main_gate", "garage", "main_gate", "main_gate"])], set()),
        ("vehicle returns after observed absence", [_packet(0, "Blue Ford F150 entering"), _packet(1, "Empty perimeter"), _packet(2, "Empty perimeter"), _packet(3, "Blue Ford F150 entering")], {"REPEAT_VEHICLE_REENTRY"}),
        ("midnight person", [_packet(0, "Person walking", "00:01")], {"NIGHT_PERIMETER_PERSON"}),
        ("midnight loiter", [_packet(0, "Person loitering", "00:01")], {"ZONE_LOITERING"}),
        ("negated midnight observation", [_packet(0, "No person or vehicle visible", "00:01")], set()),
        ("night animal", [_packet(0, "Deer crossing", "01:00")], set()),
        ("daytime pedestrian", [_packet(0, "Person walking", "14:00")], set()),
        ("daytime loiter", [_packet(0, "Person loitering", "14:00")], {"ZONE_LOITERING"}),
        ("battery on static frame", [_packet(0, "Empty perimeter"), _packet(1, "Empty perimeter", battery_pct=10).model_copy(update={"is_keyframe": False})], {"LOW_BATTERY_RTH"}),
        ("altitude on static frame", [_packet(0, "Empty perimeter"), _packet(1, "Empty perimeter", altitude_m=2).model_copy(update={"is_keyframe": False})], {"ALTITUDE_ANOMALY"}),
        ("fire in daytime", [_packet(0, "Smoke and fire at garage", "14:00", "garage")], {"FIRE_SMOKE"}),
        ("armed person", [_packet(0, "Man with a gun at gate", "14:00")], {"WEAPON_VISIBLE"}),
        ("fence climbing at night", [_packet(0, "Three people climbing the fence", "23:30", "east_fence")], {"PERIMETER_BREACH"}),
        ("injured person", [_packet(0, "Person lying on the ground", "14:00")], {"PERSON_DOWN"}),
        ("fire truck visit", [_packet(0, "Fire truck at gate", "14:00")], set()),
        ("reported no fire", [_packet(0, "No fire visible", "14:00")], set()),
        ("people walking past by day", [_packet(i, "Person walking", "14:00") for i in range(6)], set()),
        ("quiet patrol", [_packet(0, "Empty perimeter", "03:00")], set()),
    ]
    baseline = []
    implemented = []
    outcomes = []
    critical_rules = {"NIGHT_PERIMETER_PERSON", "ZONE_LOITERING", "FIRE_SMOKE", "WEAPON_VISIBLE", "PERIMETER_BREACH", "PERSON_DOWN"}
    for name, packets, expected in scenarios:
        _, alerts, _ = run_packets_through_pipeline("benchmark", packets, use_vlm=False)
        actual = {alert.rule_id for alert in alerts}
        naive = any(parse_text_heuristically(packet).objects for packet in packets)
        baseline.append((naive, bool(expected), bool(expected & critical_rules)))
        implemented.append((bool(actual), bool(expected), bool(expected & critical_rules)))
        outcomes.append({"scenario": name, "expected_rules": sorted(expected), "actual_rules": sorted(actual), "passed": actual == expected})

    def metric(name, predictions):
        tp = sum(pred and expected for pred, expected, _ in predictions)
        fp = sum(pred and not expected for pred, expected, _ in predictions)
        fn = sum(not pred and expected for pred, expected, _ in predictions)
        return AlertBenchmarkRow(
            strategy=name, scenarios_tested=len(scenarios), precision_pct=round(100 * tp / max(tp + fp, 1), 1),
            recall_pct=round(100 * tp / max(tp + fn, 1), 1), false_positives=fp,
            missed_criticals=sum(not pred and critical for pred, _, critical in predictions), missed_events=fn,
        )
    return [metric("Any detected object (baseline)", baseline), metric("Implemented text-to-alert pipeline", implemented)], outcomes


@lru_cache(maxsize=1)
def _run() -> ExperimentsPayload:
    alerting, outcomes = _benchmark_alerting_suite()
    vision = vision_report()
    usd = {run["method"]: run["usd_per_keyframe"] for run in (vision or {}).get("runs", []) if run["clip"] == "car_park"}
    return ExperimentsPayload(
        generated_at=datetime.now(timezone.utc).isoformat(), sampling_ablation=_benchmark_sampling(usd),
        vision_comparison=_text_parser_measurement(), alerting_comparison=alerting, pytest_cases=[], vision_runs=vision,
        dataset_description="Real clips: a 54-second car park seen from above (Intel sample-videos, CC BY 4.0) and 24 seconds of busy street CCTV (OpenCV sample). Neither is drone footage.",
        methodology=f"AI runs were recorded once and saved with their token counts. Sampling and the {len(outcomes)} authored text-to-alert scenarios were measured with the saved test run, without AI. Two short clips cannot prove accuracy in other places, weather or light.",
        scenario_results=outcomes,
    )


def _saved() -> ExperimentsPayload | None:
    """Results saved by experiments.verify for exactly this code; a small server would need a minute to repeat them."""
    try:
        report = json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8"))
        return ExperimentsPayload.model_validate(report["results"]) if report["source_sha256"] == source_fingerprint() else None
    except (OSError, ValueError, KeyError):
        return None


def load_or_run_benchmarks(store=None, force: bool = False) -> ExperimentsPayload:
    if force:
        _run.cache_clear()
    payload = (None if force else _saved()) or _run().model_copy(deep=True)
    payload.pytest_cases = verified_tests()
    return payload
