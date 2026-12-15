"""Compare ways of calling the vision model on real clips, scored against human labels.

Run `python -m experiments.evaluate_vision` with a Gemini key. It saves raw predictions, so scores can be
recalculated when labels change without calling the model again. Labels come from `label_sheet.py`.
"""
from __future__ import annotations

import json
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from app import llm
from app.config import BACKEND_ROOT, settings
from app.pipeline.runner import iter_pipeline
from app.pipeline.sampler import sample_video_keyframes
from app.pipeline.tracker import TemporalEntityTracker
from app.schemas import MissionDetail, MissionInfo, TelemetryPacket
from app.vocab import colors_clash, vehicle_type

RESULTS_PATH = Path(__file__).with_name("vision_results.json")
LABELS_DIR = Path(__file__).with_name("labels")
SEED_DIR = BACKEND_ROOT / "seed" / "car_park"
# List price in USD per million tokens, read from price aggregators on 2026-12-15. Check Google's page before relying on it.
USD_PER_M_INPUT, USD_PER_M_OUTPUT = 0.30, 2.50

CLIPS = {
    "car_park": {"path": SEED_DIR / "patrol.mp4", "name": "Car park from above", "source": "Intel sample-videos, CC BY 4.0"},
    "street": {"path": BACKEND_ROOT / "data" / "eval" / "street.mp4", "name": "Busy street CCTV", "source": "First 24 s of OpenCV samples/data/vtest.avi"},
}
METHODS = {
    "single": ("One frame per call", 1, False),
    "burst": ("6 frames per call", 6, False),
    "burst_memory": ("6 frames per call + object memory", 6, True),
}


class _ForgetfulTracker(TemporalEntityTracker):
    def memory(self) -> str:
        return "None yet."


def _kind(label: str) -> str:
    kind = vehicle_type(label) or "vehicle"
    return "car" if kind in ("car", "suv", "vehicle") else kind


def _matches(truth: list[str], predicted: list[str]) -> int:
    """Vehicles of the same kind whose colours do not contradict each other; each is used once."""
    left = list(predicted)
    hits = 0
    for label in truth:
        match = next((p for p in left if _kind(p) == _kind(label) and not colors_clash(p, label)), None)
        if match is not None:
            left.remove(match)
            hits += 1
    return hits


def score(labels: dict, run: dict) -> dict:
    """Exact scores for one run. Frames the model never answered are reported, not counted as correct."""
    truth = {f["frame_index"]: f for f in labels["frames"]}
    frames = [f for f in run["frames"] if f["frame_index"] in truth]
    answered = [f for f in frames if f["mode"] != "unavailable"]
    errors, hits, predicted_total, true_total, worst = [], 0, 0, 0, []
    for f in answered:
        t = truth[f["frame_index"]]
        found = _matches(t["vehicles"], f["vehicles"])
        people_error = abs(t["people"] - f["people"])
        errors.append(people_error)
        hits += found
        predicted_total += len(f["vehicles"])
        true_total += len(t["vehicles"])
        mistakes = people_error + len(f["vehicles"]) + len(t["vehicles"]) - 2 * found
        if mistakes:
            worst.append((mistakes, {"frame_index": f["frame_index"], "expected_people": t["people"], "found_people": f["people"],
                                     "expected_vehicles": t["vehicles"], "found_vehicles": f["vehicles"]}))
    percent = lambda part, whole: round(100 * part / whole, 1) if whole else None  # noqa: E731
    return {
        "frames_scored": len(answered), "frames_unavailable": len(frames) - len(answered),
        "people_exact_pct": percent(errors.count(0), len(errors)),
        "people_mean_error": round(statistics.mean(errors), 2) if errors else None,
        "vehicle_precision_pct": percent(hits, predicted_total), "vehicle_recall_pct": percent(hits, true_total),
        "distinct_vehicle_error": run["distinct_vehicles"] - labels["distinct_vehicles"],
        "worst_frames": [item for _, item in sorted(worst, key=lambda w: -w[0])[:3]],
    }


def vision_report() -> dict | None:
    """Saved runs plus scores for every clip that has human labels."""
    if not RESULTS_PATH.exists():
        return None
    report = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    for run in report["runs"]:
        labels = LABELS_DIR / f"{run['clip']}.json"
        run["score"] = score(json.loads(labels.read_text(encoding="utf-8")), run) if labels.exists() else None
        del run["frames"]
    return report


def clip_packets(clip: str, frames_dir: Path, mission_id: str, **sampling):
    telemetry_file = CLIPS[clip]["path"].with_name("telemetry.json")
    telemetry = [TelemetryPacket.model_validate(t) for t in json.loads(telemetry_file.read_text())] if telemetry_file.exists() else []
    options = {"motion_threshold": settings.motion_threshold, "heartbeat_sec": settings.heartbeat_sec, "min_gap_sec": settings.min_keyframe_gap_sec, **sampling}
    return sample_video_keyframes(CLIPS[clip]["path"], mission_id, telemetry, frames_dir, **options)


def _run(clip: str, method: str, calls: list[dict]) -> tuple[dict, list, list, TemporalEntityTracker]:
    _, burst_size, memory = METHODS[method]
    tracker = (TemporalEntityTracker if memory else _ForgetfulTracker)(mission_id="demo_car_park_v1")
    settings.burst_size = burst_size
    calls.clear()
    with tempfile.TemporaryDirectory() as folder:
        packets, stats = clip_packets(clip, Path(folder), tracker.mission_id)
        frames, alerts = [], []
        for block in iter_pipeline(tracker.mission_id, packets, tracker=tracker):
            frames += block.frames
            alerts += block.alerts
    vehicles = [t for t in tracker.get_tracks() if t.category == "vehicle"]
    tokens_in, tokens_out = sum(c["input"] for c in calls), sum(c["output"] for c in calls)
    usd = (tokens_in * USD_PER_M_INPUT + tokens_out * USD_PER_M_OUTPUT) / 1e6
    return {
        "clip": clip, "method": method, "method_name": METHODS[method][0],
        "frames_total": stats.total_frames, "keyframes": stats.keyframes_kept, "calls": len(calls),
        "median_call_seconds": round(statistics.median(c["seconds"] for c in calls), 1) if calls else None,
        "input_tokens": tokens_in, "output_tokens": tokens_out, "usd": round(usd, 5), "usd_per_keyframe": round(usd / stats.keyframes_kept, 6),
        "keyframes_unavailable": sum(f.analyzer_mode == "unavailable" for f in frames if f.is_keyframe),
        "distinct_vehicles": sum(t.max_count for t in vehicles), "vehicle_groups": [t.display_label for t in vehicles],
        "frames": [{
            "frame_index": f.frame_index, "mode": f.analyzer_mode, "people": sum(o.count for o in f.objects if o.category == "person"),
            "vehicles": [o.label for o in f.objects if o.category == "vehicle" for _ in range(o.count)], "hazards": f.hazards, "log_line": f.log_line,
        } for f in frames],
    }, frames, alerts, tracker


def _save_seed(run: dict, frames: list, alerts: list, tracker: TemporalEntityTracker, day: str) -> None:
    from app.pipeline.briefing import build_briefing
    title = "Car park from above (real video, read-only)"
    briefing = build_briefing(title, frames, tracker.get_tracks(), alerts)
    for index, text in briefing.recommendations.items():
        alerts[index].recommendation = text
    mission = MissionInfo(
        id=tracker.mission_id, title=title, source_type="video", one_line_summary=briefing.summary,
        video_url=f"/media/missions/{tracker.mission_id}/patrol.mp4", total_frames=len(frames), keyframes_analyzed=run["keyframes"],
        vlm_savings_pct=round(100 * (1 - run["keyframes"] / len(frames)), 1), created_at=f"{day}T00:00:00+00:00", is_demo=True,
        status_detail=f"Analysed with {settings.gemini_vlm_model} on {day} in {run['calls']} AI calls. Clock, GPS and battery are simulated.",
    )
    detail = MissionDetail(mission=mission, frames=frames, alerts=alerts, entities=tracker.get_tracks())
    (SEED_DIR / "mission.json").write_text(detail.model_dump_json(indent=1), encoding="utf-8")


def main() -> int:
    client = llm.get_client()
    if client is None:
        print("Set GEMINI_API_KEY first.")
        return 1
    calls: list[dict] = []

    def measured(contents, config):
        llm.limiter.acquire()
        started = time.perf_counter()
        response = client.models.generate_content(model=settings.gemini_vlm_model, contents=contents, config=config)
        usage = response.usage_metadata
        calls.append({"seconds": time.perf_counter() - started, "input": usage.prompt_token_count or 0,
                      "output": (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)})
        return response

    llm.generate = measured
    now = datetime.now(timezone.utc)
    runs = []
    for clip, info in CLIPS.items():
        if not info["path"].exists():
            print(f"Skipping {clip}: {info['path']} not found")
            continue
        for method in METHODS:
            run, frames, alerts, tracker = _run(clip, method, calls)
            runs.append(run)
            print({k: v for k, v in run.items() if k != "frames"}, flush=True)
            if clip == "car_park" and method == "burst_memory":
                if run["keyframes_unavailable"]:
                    print("Sample mission not updated: some frames were not analysed.")
                else:
                    _save_seed(run, frames, alerts, tracker, now.date().isoformat())
    RESULTS_PATH.write_text(json.dumps({
        "model": settings.gemini_vlm_model, "generated_at": now.isoformat(),
        "usd_per_m_input": USD_PER_M_INPUT, "usd_per_m_output": USD_PER_M_OUTPUT,
        "clips": {k: {"name": v["name"], "source": v["source"]} for k, v in CLIPS.items()}, "runs": runs,
    }, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
