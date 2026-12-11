#!/usr/bin/env python3
"""Read-only O12 consolidation preflight for saved O5/lease-03/O11 data.

This module reads JSON, JSONL-gzip and CSV artifacts only.  It deliberately
does not import MuJoCo, PX4, solver, scorer or controller code.  The
``physics_steps``/``native_launches`` fields in the receipt are accounting
assertions for this diagnostic process, not measurements from a new run.

The position estimate is the saved ``commands[*].observation.local_position``
from the private PX4 ODOMETRY telemetry path.  It is mapped with the saved
release translation and NED->NWU matrix and compared with the saved truth pose
only offline.  It is never returned to a controller.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[4]
RUNS = ROOT / "components/rm27_non_rl/.agents/runs"
DIAGNOSTIC_RUN = RUNS / "o11_alignment_diagnosis_01"
TARGETS = (16.024, 17.0, 18.0, 19.0, 19.204)

CASES = {
    "o11": RUNS / "o11_parent_speed_native_01/path_inverse",
    "o5": RUNS / "n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_04/path_inverse",
    "lease03": RUNS / "n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_03/path_inverse",
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl_gz(path: Path) -> Iterable[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def vector(value: Any) -> list[float]:
    return [float(item) for item in value]


def norm(value: Iterable[float]) -> float:
    return math.sqrt(sum(float(item) ** 2 for item in value))


def mat_vec(matrix: list[list[float]], value: list[float]) -> list[float]:
    return [sum(float(matrix[i][j]) * value[j] for j in range(3)) for i in range(3)]


def add(a: list[float], b: list[float]) -> list[float]:
    return [a[i] + b[i] for i in range(3)]


def sub(a: list[float], b: list[float]) -> list[float]:
    return [a[i] - b[i] for i in range(3)]


def nearest(rows: list[dict[str, Any]], key: str, target: float) -> dict[str, Any]:
    return min(rows, key=lambda row: abs(float(row[key]) - target))


def load_case(case_id: str, path: Path) -> dict[str, Any]:
    release = read_json(path / "release.json")
    path_release = read_json(path / "path_release.json")
    frame_registration = read_json(path / "frame_registration.json")
    snapshot = read_json(path / "receiver_snapshot.json")
    summary = read_json(path / "summary.json")
    acquired = path_release["acquired"]["original_vehicle"]
    private_terminal = path_release["private_terminal"]
    release_time = float(release["time_s"])

    frames = list(read_jsonl_gz(path / "frames.jsonl.gz"))
    commands = list(read_jsonl_gz(path / "commands.jsonl.gz"))
    if not frames or not commands:
        raise ValueError(f"empty saved stream for {case_id}")

    first_frame = frames[0]
    first_command = commands[0]
    first_recorded_command = next(
        (row for row in commands if float(row["time_s"]) >= float(first_frame["timestamp"]) - 1e-9),
        commands[-1],
    )
    translation = vector(private_terminal["translation_m"])
    rotation = frame_registration_from_path(path_release)
    rows: list[dict[str, Any]] = []
    alignment_csv = DIAGNOSTIC_RUN / f"{case_id}_alignment.csv"
    tracking_rows = []
    if alignment_csv.exists():
        with alignment_csv.open(newline="", encoding="utf-8") as handle:
            tracking_rows = list(csv.DictReader(handle))

    for target in TARGETS:
        frame = nearest(frames, "timestamp", target)
        command = nearest(commands, "time_s", float(frame["timestamp"]))
        observation = command.get("observation") or {}
        local_position = observation.get("local_position")
        actual = vector(frame["truth"]["position_nwu"])
        estimate = None
        estimator_error = None
        if local_position is not None:
            estimate = add(translation, mat_vec(rotation, vector(local_position)))
            estimator_error = sub(estimate, actual)
        tracking = nearest(tracking_rows, "time_s", float(frame["timestamp"])) if tracking_rows else {}
        row = {
            "target_time_s": target,
            "frame_time_s": float(frame["timestamp"]),
            "command_time_s": float(command["time_s"]),
            "actual_position_nwu_m": actual,
            "tracking_error_norm_m": None if not tracking else float(tracking["position_residual_norm_m"]),
            "tracking_error_vector_m": None if not tracking else json.loads(tracking["position_residual_nwu_m"])
            if "position_residual_nwu_m" in tracking else None,
            "estimator_error_vector_m": estimator_error,
            "estimator_error_norm_m": None if estimator_error is None else norm(estimator_error),
            "observation_local_time_s": observation.get("local_time"),
            "observation_age_s": None if observation.get("local_time") is None else
            float(frame["timestamp"]) - float(observation["local_time"]),
            "source_time_s": command.get("attitude_feedback", {}).get("source_time_s"),
            "source_sample_age_s": command.get("attitude_feedback", {}).get("sample_age_s"),
            "command_body_rate_flu_rad_s": vector(command["body_rate_flu_rad_s"]),
            "command_collective_N": float(command["collective_N"]),
        }
        rows.append(row)

    source_timing = {
        key: {
            "source_epoch": value.get("source_epoch"),
            "source_timestamp": value.get("source_timestamp"),
            "receipt_sim_time": value.get("receipt_sim_time"),
        }
        for key, value in (release.get("telemetry", {}).get("source_timing", {}) or {}).items()
    }
    return {
        "case_id": case_id,
        "path": str(path),
        "run_id": snapshot.get("source", {}).get("run_id"),
        "status": summary.get("status"),
        "failure": summary.get("failure"),
        "scope": summary.get("scope"),
        "profile": summary.get("profile"),
        "scene_sha256": summary.get("model", {}).get("scene_sha256"),
        "px4_binary_sha256": summary.get("binary_sha256"),
        "release_time_s": release_time,
        "first_frame_time_s": float(first_frame["timestamp"]),
        "release_to_first_frame_s": float(first_frame["timestamp"]) - release_time,
        "first_command_time_s": float(first_command["time_s"]),
        "first_command": {
            "body_rate_flu_rad_s": vector(first_command["body_rate_flu_rad_s"]),
            "collective_N": float(first_command["collective_N"]),
        },
        "first_recorded_command_time_s": float(first_recorded_command["time_s"]),
        "first_recorded_command": {
            "body_rate_flu_rad_s": vector(first_recorded_command["body_rate_flu_rad_s"]),
            "collective_N": float(first_recorded_command["collective_N"]),
        },
        "source_identity": {
            "id": acquired["source"]["id"],
            "epoch": acquired["source"]["epoch"],
            "sequence": acquired["source"]["sequence"],
            "kind": acquired["source"]["kind"],
            "timestamp_ns": acquired["stamp"]["timestamp_ns"],
            "clock_epoch": acquired["stamp"]["clock_epoch"],
            "original_state_time_s": path_release["path"]["original_state_time_s"],
            "canonical_frame_epoch": frame_registration["epoch"],
        },
        "initial_source_state": {
            "position_local_ned_m": vector(acquired["position_m"]),
            "velocity_local_ned_m_s": vector(acquired["linear_velocity_m_s"]),
            "orientation_wxyz": vector(acquired["orientation_wxyz"]),
        },
        "source_timing": source_timing,
        "receiver_snapshot": {
            "snapshot_id": snapshot.get("snapshot_id"),
            "source_artifact_sha256": snapshot.get("source", {}).get("artifact", {}).get("sha256"),
            "record_locator": snapshot.get("source", {}).get("record_locator"),
            "state_time_s": snapshot.get("state", {}).get("record", {}).get("state_time_s"),
            "reset_epoch": snapshot.get("state", {}).get("record", {}).get("metadata", {}).get("reset_epoch"),
        },
        "frames_have_explicit_estimate": "estimate" in first_frame,
        "commands_have_saved_px4_observation": bool(first_command.get("observation", {}).get("local_position")),
        "raw_sha256": {
            name: sha256(path / name) for name in
            ("release.json", "path_release.json", "frame_registration.json", "frames.jsonl.gz", "commands.jsonl.gz")
        },
        "rows": rows,
    }


def frame_registration_from_path(path_release: dict[str, Any]) -> list[list[float]]:
    matrix = path_release["acquired"]["frame_registration"]["rotation_ned_native"]
    return [[float(item) for item in row] for row in matrix]


def compare_first_commands(cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    base = cases["o11"]["first_recorded_command"]
    result = {}
    for case_id, case in cases.items():
        rates = sub(case["first_recorded_command"]["body_rate_flu_rad_s"], base["body_rate_flu_rad_s"])
        result[case_id] = {
            "body_rate_delta_vs_o11_rad_s": rates,
            "collective_delta_vs_o11_N": case["first_recorded_command"]["collective_N"] - base["collective_N"],
        }
    return result


def compare_source_rows(cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    base = cases["o11"]["source_identity"]
    base_state = cases["o11"]["initial_source_state"]
    result = {}
    for case_id, case in cases.items():
        source = case["source_identity"]
        state = case["initial_source_state"]
        result[case_id] = {
            "original_state_time_delta_vs_o11_s": source["original_state_time_s"] - base["original_state_time_s"],
            "source_timestamp_delta_vs_o11_ns": source["timestamp_ns"] - base["timestamp_ns"],
            "source_sequence_delta_vs_o11": source["sequence"] - base["sequence"],
            "same_source_id": source["id"] == base["id"],
            "same_source_epoch": source["epoch"] == base["epoch"],
            "same_canonical_frame_epoch": source["canonical_frame_epoch"] == base["canonical_frame_epoch"],
            "position_delta_vs_o11_local_ned_m": sub(
                state["position_local_ned_m"], base_state["position_local_ned_m"]),
            "velocity_delta_vs_o11_local_ned_m_s": sub(
                state["velocity_local_ned_m_s"], base_state["velocity_local_ned_m_s"]),
        }
    return result


def run(output: Path) -> dict[str, Any]:
    cases = {case_id: load_case(case_id, path) for case_id, path in CASES.items()}
    result = {
        "schema": "rm27.non_rl.o12_consolidation_preflight.v1",
        "status": "PASS_OFFLINE_CONSOLIDATION_PREFLIGHT",
        "scope": "SAVED_SOURCE_EPOCH_COMMAND_ESTIMATOR_ALIGNMENT",
        "physics_steps": 0,
        "native_launches": 0,
        "solver_calls": 0,
        "scorer_calls": 0,
        "hardware_operations": 0,
        "truth_for_control": False,
        "formal_authority": False,
        "targets_s": list(TARGETS),
        "source_deltas_vs_o11": compare_source_rows(cases),
        "first_command_deltas_vs_o11": compare_first_commands(cases),
        "cases": cases,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "preflight.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    receipt = {key: result[key] for key in (
        "schema", "status", "scope", "physics_steps", "native_launches", "solver_calls",
        "scorer_calls", "hardware_operations", "truth_for_control", "formal_authority",
    )}
    receipt["source_streams"] = {
        case_id: case["raw_sha256"] for case_id, case in cases.items()
    }
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps({
        "status": result["status"],
        "physics_steps": result["physics_steps"],
        "native_launches": result["native_launches"],
        "source_deltas_vs_o11": result["source_deltas_vs_o11"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
