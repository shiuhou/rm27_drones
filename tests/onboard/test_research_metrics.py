"""Metrics preserve clock domains and explicitly report absent measurements."""
import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "research_metrics", Path(__file__).resolve().parents[2] / "onboard/python/research_metrics.py")
metrics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(metrics)


def write_records(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def test_interval_throughput_and_separate_clocks(tmp_path):
    (tmp_path / "summary.json").write_text(json.dumps({"status": "PASS", "elapsed_wall_s": 100,
        "observer": {"replaced_frames": 2, "replaced_results": 1},
        "flight": {"visual_experiment": {"last_bearing_error_deg": .5}}}))
    frames = [{"timestamp_ns": index * 100_000_000,
               "host_render_started_monotonic_ns": 5_000_000_000 + index * 200_000_000,
               "host_render_ended_monotonic_ns": 5_010_000_000 + index * 200_000_000,
               "received_monotonic_ns": 5_010_000_000 + index * 200_000_000}
              for index in range(3)]
    write_records(tmp_path / "flight/camera/recording/frames.jsonl", frames)
    write_records(tmp_path / "vision/results.jsonl", [
        {"metadata": frame, "host_processing_started_monotonic_ns": frame["received_monotonic_ns"] + 2_000_000,
         "host_processing_completed_monotonic_ns": frame["received_monotonic_ns"] + 7_000_000,
         "estimate": {"classical_detection_ms": 3, "pixel_measurement": {"valid": True}}}
        for frame in frames])
    write_records(tmp_path / "observations.jsonl", [
        {"event": "observation", "simulation_s": .25, "source_timestamp_ns": 200_000_000, "accepted": True},
        {"event": "setpoint", "current_estimator_valid": False, "observation_fresh": True}])
    result = metrics.analyze_run(tmp_path)
    assert result["capture_wall"]["fps"] == 5
    assert result["capture_simulation"]["fps"] == 10
    assert result["processed_wall"]["fps"] == 5
    assert result["stages_ms"]["render"]["p95"] == 10
    assert result["stages_ms"]["render_complete_to_worker_start"]["p50"] == 2
    assert result["frame_age_at_observation_simulation_ms"]["p50"] == 50
    assert result["queue"]["replaced_frames"] == 2
    assert result["visual_detector_validity"]["ratio"] == 1
    assert result["current_estimator_validity"]["ratio"] == 0
    assert result["sensor_exposure_to_output_latency_ms"] is None
    assert result["resources"]["temperature_c"] is None
    json.dumps(result, allow_nan=False)


def test_missing_logs_are_explicit(tmp_path):
    (tmp_path / "summary.json").write_text('{}')
    result = metrics.analyze_run(tmp_path)
    assert result["capture_wall"]["fps"] is None
    assert result["stages_ms"]["render"]["reason"]
    assert result["current_estimator_validity"]["ratio"] is None


def test_evidence_limit_rejects_without_truncation(tmp_path, monkeypatch):
    (tmp_path / "summary.json").write_text('{}')
    write_records(tmp_path / "observations.jsonl", [{}, {}])
    monkeypatch.setattr(metrics, "MAX_RECORDS", 1)
    with pytest.raises(ValueError, match="record limit"):
        metrics.analyze_run(tmp_path)


def test_hold_reference_age_is_separate_from_fresh_command_duration(tmp_path):
    (tmp_path / "summary.json").write_text('{}')
    write_records(tmp_path / "observations.jsonl", [
        {"event": "setpoint", "simulation_s": 1., "observation_fresh": True, "current_estimator_valid": True},
        {"event": "setpoint_send_completed", "simulation_s": 1., "host_render_complete_to_send_ns": 10_000_000},
        {"event": "setpoint", "simulation_s": 2., "observation_fresh": False, "current_estimator_valid": True},
        {"event": "setpoint_send_completed", "simulation_s": 2., "host_render_complete_to_send_ns": 1_000_000_000}])
    result = metrics.analyze_run(tmp_path)
    stages = result["stages_ms"]
    assert stages["render_complete_to_local_udp_send_fresh_command"]["p99"] == 10.
    assert stages["held_reference_render_to_send_age"]["p99"] == 1000.
