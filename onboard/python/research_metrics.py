"""Bounded, offline measurements from the simulation owner's original logs."""
import json
import math
from pathlib import Path

MAX_RECORDS = 10000
MAX_LINE_BYTES = 1024 * 1024
MAX_FILE_BYTES = 32 * 1024 * 1024


def _records(path):
    if not path.is_file():
        return []
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"Research evidence exceeds byte limit: {path}")
    records = []
    with path.open("rb") as source:
        while line := source.readline(MAX_LINE_BYTES + 1):
            if len(line) > MAX_LINE_BYTES or len(records) >= MAX_RECORDS:
                raise ValueError(f"Research evidence exceeds record limit: {path}")
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError(f"Research evidence record must be an object: {path}")
            records.append(record)
    return records


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _distribution(values):
    ordered = sorted(value for value in values if _finite(value))
    if not ordered:
        return {"count": 0, "p50": None, "p95": None, "p99": None,
                "reason": "No recorded finite samples"}
    result = {"count": len(ordered), "reason": None}
    for name, probability in (("p50", .5), ("p95", .95), ("p99", .99)):
        rank = (len(ordered) - 1) * probability
        lower = math.floor(rank)
        upper = math.ceil(rank)
        result[name] = ordered[lower] + (ordered[upper] - ordered[lower]) * (rank - lower)
    return result


def _differences(records, end, start, scale):
    return [(row[end] - row[start]) / scale for row in records
            if _finite(row.get(end)) and _finite(row.get(start)) and row[end] >= row[start]]


def _rate(records, timestamp):
    times = [row[timestamp] for row in records if _finite(row.get(timestamp))]
    if len(times) < 2 or times[-1] <= times[0]:
        return {"fps": None, "interval_s": None, "samples": len(times),
                "reason": "At least two advancing timestamps required"}
    duration = (times[-1] - times[0]) / 1e9
    return {"fps": (len(times) - 1) / duration, "interval_s": duration,
            "samples": len(times), "reason": None}


def _ratio(rows, key):
    values = [row[key] for row in rows if isinstance(row.get(key), bool)]
    return {"valid": sum(values), "samples": len(values),
            "ratio": sum(values) / len(values) if values else None,
            "reason": None if values else "Validity flag was not recorded"}


def analyze_run(run_directory):
    """Return JSON-compatible metrics, without changing the owner's evidence.

    FPS uses intervals between recorded samples, excluding initialization and
    automatic replay. Simulation-time age and host-monotonic stage durations
    remain separate. No exposure-to-output latency is inferred.
    """
    directory = Path(run_directory)
    summary_path = directory / "summary.json"
    if summary_path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Research summary exceeds byte limit")
    summary = json.loads(summary_path.read_text())
    frames = _records(directory / "flight/camera/recording/frames.jsonl")
    results = _records(directory / "vision/results.jsonl")
    events = _records(directory / "observations.jsonl")
    observations = [row for row in events if row.get("event") == "observation"]
    commands = [row for row in events if row.get("event") == "setpoint"]
    scores = [row for row in events if row.get("event") == "independent_score"]
    fresh_command_times = {row.get("simulation_s") for row in commands
                           if row.get("observation_fresh") is True
                           and row.get("current_estimator_valid") is True}
    sends = [row for row in events if row.get("event") == "setpoint_send_completed"
             and _finite(row.get("host_render_complete_to_send_ns"))
             and row["host_render_complete_to_send_ns"] >= 0]
    fresh_send_ms = [row["host_render_complete_to_send_ns"] / 1e6 for row in sends
                     if row.get("simulation_s") in fresh_command_times]
    held_reference_ms = [row["host_render_complete_to_send_ns"] / 1e6 for row in sends
                         if row.get("simulation_s") not in fresh_command_times]
    pixels = [row["pixel"] for row in observations if row.get("accepted") is True
              and isinstance(row.get("pixel"), list) and len(row["pixel"]) == 2]
    metadata = [row["metadata"] for row in results if isinstance(row.get("metadata"), dict)]
    estimates = [row["estimate"] for row in results if isinstance(row.get("estimate"), dict)]
    flight = summary.get("flight", {})
    visual = flight.get("visual_experiment", {})
    stages = {
        "render": _distribution(_differences(frames, "host_render_ended_monotonic_ns",
                                             "host_render_started_monotonic_ns", 1e6)),
        "detector_request_including_pipe_io": _distribution(_differences(
            results, "host_processing_completed_monotonic_ns", "host_processing_started_monotonic_ns", 1e6)),
        "render_complete_to_worker_start": _distribution([
            (row["host_processing_started_monotonic_ns"] - row["metadata"]["received_monotonic_ns"]) / 1e6
            for row in results if _finite(row.get("host_processing_started_monotonic_ns"))
            and isinstance(row.get("metadata"), dict)
            and _finite(row["metadata"].get("received_monotonic_ns"))
            and row["host_processing_started_monotonic_ns"] >= row["metadata"]["received_monotonic_ns"]]),
        "classical_detection": _distribution([row.get("classical_detection_ms") for row in estimates]),
        "render_complete_to_local_udp_send_fresh_command": _distribution(fresh_send_ms),
        "held_reference_render_to_send_age": _distribution(held_reference_ms),
        "record_payload_write": _distribution([row.get("payload_write_ns", -1) / 1e6
            for row in frames if _finite(row.get("payload_write_ns")) and row["payload_write_ns"] >= 0]),
        "preprocessing": {"count": 0, "p50": None, "p95": None, "p99": None,
                          "reason": "Owner does not separately record preprocessing duration"},
    }
    ages = [(row["simulation_s"] * 1e9 - row["source_timestamp_ns"]) / 1e6
            for row in observations if _finite(row.get("simulation_s"))
            and _finite(row.get("source_timestamp_ns"))]
    observer = summary.get("observer", {})
    queue_keys = ("submitted", "completed", "replaced_frames", "replaced_results", "requests_failed",
                  "max_pending_frames", "max_pending_results", "pending_frames", "pending_results",
                  "shutdown_uncompleted_frames")
    return {
        "schema_version": 1,
        "scope": "PC simulation original logs; interval throughput, host stage durations and simulation-clock age",
        "status": summary.get("status"),
        "capture_wall": _rate(frames, "host_render_ended_monotonic_ns"),
        "capture_simulation": _rate(frames, "timestamp_ns"),
        "processed_wall": _rate(results, "host_processing_completed_monotonic_ns"),
        "processed_source_simulation": _rate(metadata, "timestamp_ns"),
        "stages_ms": stages,
        "frame_age_at_observation_simulation_ms": _distribution(ages),
        "sensor_exposure_to_output_latency_ms": None,
        "sensor_latency_reason": "Simulation-state timestamps and host-monotonic durations have different clocks; no exposure timestamp",
        "queue": {key: observer.get(key) for key in queue_keys},
        "source_skipped_schedule_slots": flight.get("camera", {}).get("skipped_schedule_slots"),
        "visual_detector_validity": _ratio([row.get("pixel_measurement", {}) for row in estimates], "valid"),
        "observation_admission": _ratio(observations, "accepted"),
        "current_estimator_validity": _ratio(commands, "current_estimator_valid"),
        "command_observation_freshness": _ratio(commands, "observation_fresh"),
        "rejection_reasons": visual.get("rejection_reasons", {}),
        "image_motion": {
            "distinct_recorded_rgb_hashes": len({row["sha256"] for row in frames if row.get("sha256")}),
            "distinct_recorded_camera_rotations": len({json.dumps(row["camera"]["R_world_from_camera"])
                for row in frames if isinstance(row.get("camera"), dict)
                and "R_world_from_camera" in row["camera"]}),
            "first_accepted_pixel": pixels[0] if pixels else None,
            "last_accepted_pixel": pixels[-1] if pixels else None,
            "scope": "Offline camera-pose evaluation and pixel evidence, outside controller inputs",
        },
        "task": {
            "bearing_absolute_error_deg": _distribution([abs(row["bearing_error_deg"]) for row in scores
                if _finite(row.get("bearing_error_deg"))]),
            "position_error_norm_m": _distribution([math.sqrt(sum(value * value for value in row["position_error_m"]))
                for row in scores if isinstance(row.get("position_error_m"), list)
                and len(row["position_error_m"]) == 3 and all(_finite(value) for value in row["position_error_m"])]),
            "last_bearing_error_deg": visual.get("last_bearing_error_deg"),
            "continuous_hold_s": visual.get("continuous_duration_s"),
            "segment_duration_s": visual.get("segment_duration_s"),
            "tracking_stress": visual.get("tracking_stress"),
        },
        "resources": {
            "live_parent": visual.get("parent_resources"),
            "parent_rss_mib_samples": _distribution([row.get("parent_rss_mib") for row in scores]),
            "whole_command_parent_cpu_s": summary.get("parent_cpu_s"),
            "whole_command_child_cpu_s": summary.get("child_cpu_s"),
            "whole_command_elapsed_wall_s": summary.get("elapsed_wall_s"),
            "whole_command_parent_peak_rss_mib": summary.get("parent_peak_rss_mib"),
            "whole_command_scope": "Includes automatic offline replay after live simulation",
            "temperature_c": None,
            "temperature_reason": "Owner logs do not contain PC thermal samples",
            "child_rss_mib": None,
            "child_rss_reason": "Owner logs do not sample detector/PX4 RSS",
        },
    }
