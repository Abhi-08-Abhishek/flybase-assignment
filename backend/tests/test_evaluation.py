from experiments.evaluate_vision import score

CLIP = [{"frame_index": i, "people": p, "vehicles": v, "hazards": []} for i, (p, v) in enumerate([(0, []), (1, ["white SUV"]), (2, ["blue car", "white bicycle"]), (4, [])])]


def predicted(*rows):
    return [{"frame_index": i, "mode": mode, "people": p, "vehicles": v, "hazards": []} for i, (mode, p, v) in enumerate(rows)]


def test_scores_are_exact():
    result = score({"distinct_vehicles": 3, "frames": CLIP}, {"distinct_vehicles": 4, "frames": predicted(
        ("vlm", 0, []), ("vlm", 1, ["White Car"]), ("vlm", 1, ["Red Car", "White Bicycle"]), ("unavailable", 0, []),
    )})
    assert result["frames_scored"] == 3 and result["frames_unavailable"] == 1
    assert result["people_exact_pct"] == 66.7 and result["people_mean_error"] == 0.33
    assert (result["vehicle_precision_pct"], result["vehicle_recall_pct"]) == (66.7, 66.7)
    assert result["distinct_vehicle_error"] == 1
    assert [w["frame_index"] for w in result["worst_frames"]] == [2]


def test_clip_without_vehicles_has_no_invented_percentages():
    labels = {"distinct_vehicles": 0, "frames": CLIP[:1]}
    result = score(labels, {"distinct_vehicles": 0, "frames": predicted(("vlm", 0, []))})
    assert result["vehicle_precision_pct"] is None and result["vehicle_recall_pct"] is None
    assert result["worst_frames"] == []


def test_saved_benchmarks_are_used_only_for_the_same_code(tmp_path, monkeypatch):
    import json
    import experiments.run_benchmarks as bench
    path = tmp_path / "benchmarks.json"
    monkeypatch.setattr(bench, "BENCHMARKS_PATH", path)
    fresh = bench.ExperimentsPayload(
        generated_at="now", sampling_ablation=[], vision_comparison=[], alerting_comparison=[], pytest_cases=[],
        dataset_description="computed", methodology="", scenario_results=[],
    )
    monkeypatch.setattr(bench, "_run", lambda: fresh)
    path.write_text(json.dumps({"source_sha256": bench.source_fingerprint(), "results": {**fresh.model_dump(), "dataset_description": "saved"}}), encoding="utf-8")
    assert bench.load_or_run_benchmarks().dataset_description == "saved"
    path.write_text(path.read_text(encoding="utf-8").replace(bench.source_fingerprint(), "old code"), encoding="utf-8")
    assert bench.load_or_run_benchmarks().dataset_description == "computed"
