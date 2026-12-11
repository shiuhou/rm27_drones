#!/usr/bin/env python3
"""Offline alignment diagnosis for the O11 native failure.

The O11 run reached a nearby collision geometry before the intended rear pad
could reach the registered target plane.  This script turns that observation
into a reproducible, evaluator-side timeline for O11, O5 and lease-03.  It
decodes the saved reference tree, aligns it with the recorded native frames,
commands and completed contact intervals, and transforms the compiled
``contact_rear_000`` mesh through the recorded body pose.

The script never starts MuJoCo stepping, PX4, a solver or a scorer.  The
``truth`` values are read only after the run for diagnosis and are never passed
to a controller.  The residual thresholds used for the ``earliest_loss``
markers are diagnostic labels, not new acceptance gates.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any, Iterable

import mujoco
import numpy as np


ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [
    str(ROOT),
    str(ROOT / "components/rm27_non_rl"),
    str(ROOT / "components/rm27_sim"),
]

from rm27_non_rl.asm2_contact_control import _reference_attitude_and_rate  # noqa: E402
from rm27_non_rl.reference_codec import reference_from_record  # noqa: E402


RUNS = ROOT / "components/rm27_non_rl/.agents/runs"
SCENE = RUNS / "n1_long_fc1_ingress_01/native_direct/scene.mjb"
MAPPING = ROOT / "components/rm27_sim/configs/base_target.json"

CASES: dict[str, Path] = {
    "o11": RUNS / "o11_parent_speed_native_01/path_inverse",
    "o5": RUNS / "n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_04/path_inverse",
    "lease03": RUNS / "n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_03/path_inverse",
}

# These are deliberately diagnostic markers.  They do not alter the scorer or
# claim that a residual at this size is a formal failure.
DIAGNOSTIC_THRESHOLDS = {
    "position_norm_m": 0.005,
    "pad_plane_residual_m": 0.005,
    "attitude_error_deg": 5.0,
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


def _mujoco_rotation(quaternion_wxyz: Iterable[float]) -> np.ndarray:
    matrix = np.empty(9, dtype=float)
    mujoco.mju_quat2Mat(matrix, np.asarray(tuple(quaternion_wxyz), dtype=float))
    return matrix.reshape(3, 3)


def _rotation_error_deg(actual: np.ndarray, reference: np.ndarray) -> float:
    relative = reference.T @ actual
    cosine = np.clip((float(np.trace(relative)) - 1.0) * 0.5, -1.0, 1.0)
    return float(np.degrees(np.arccos(cosine)))


def _compiled_pad_vertices(scene: Path, name: str = "contact_rear_000") -> tuple[np.ndarray, dict[str, Any]]:
    model = mujoco.MjModel.from_binary_path(str(scene))
    geom_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, name)
    if geom_id < 0:
        raise ValueError(f"compiled scene has no {name} geometry")
    if model.geom_type[geom_id] != mujoco.mjtGeom.mjGEOM_MESH:
        raise ValueError(f"{name} is not a mesh geometry")
    mesh_id = int(model.geom_dataid[geom_id])
    start = int(model.mesh_vertadr[mesh_id])
    length = int(model.mesh_vertnum[mesh_id])
    mesh_rotation = _mujoco_rotation(model.geom_quat[geom_id])
    local = model.mesh_vert[start:start + length] @ mesh_rotation.T
    local = local + model.geom_pos[geom_id]
    identity = {
        "geom_name": name,
        "geom_id": geom_id,
        "mesh_id": mesh_id,
        "vertex_count": length,
        "scene_sha256": sha256(scene),
        "mujoco_version": mujoco.__version__,
    }
    return np.asarray(local, dtype=float), identity


def _adopted_reference(path: Path):
    rows = read_json(path / "replan.json")
    adopted = [row for row in rows if row.get("kind") == "PRIVATE_TERMINAL_ADOPT"]
    if not adopted:
        raise ValueError(f"no PRIVATE_TERMINAL_ADOPT in {path / 'replan.json'}")
    row = adopted[-1]
    return reference_from_record(row["reference"]), row


def _load_commands(path: Path) -> list[dict[str, Any]]:
    return sorted(read_jsonl_gz(path / "commands.jsonl.gz"), key=lambda row: float(row["time_s"]))


def _load_intervals(path: Path) -> dict[str, Any]:
    # Keep only the scalar columns needed for frame alignment.  This avoids
    # retaining hundreds of thousands of full JSON dictionaries in memory.
    ends: list[float] = []
    starts: list[float] = []
    active: list[bool] = []
    clearances: list[float | None] = []
    classifications: list[str] = []
    forbidden: list[str] = []
    count = 0
    for row in read_jsonl_gz(path / "contact_intervals.jsonl.gz"):
        starts.append(float(row["interval_start_s"]))
        ends.append(float(row["interval_end_s"]))
        active.append(bool(row.get("active_contact", False)))
        value = row.get("registered_target_clearance_m")
        clearances.append(None if value is None else float(value))
        classifications.append(",".join(row.get("contact_classifications", [])))
        forbidden.append(",".join(row.get("forbidden_classifications", [])))
        count += 1
    if not ends:
        raise ValueError(f"empty contact interval stream: {path}")
    return dict(starts=starts, ends=ends, active=active, clearances=clearances,
                classifications=classifications, forbidden=forbidden, count=count)


def _interval_at(intervals: dict[str, Any], timestamp: float) -> tuple[int, dict[str, Any]]:
    ends = intervals["ends"]
    index = bisect.bisect_left(ends, timestamp - 1e-9)
    if index >= len(ends):
        index = len(ends) - 1
    if timestamp < intervals["starts"][index] - 1e-7 and index:
        index -= 1
    return index, {
        "active": intervals["active"][index],
        "clearance_m": intervals["clearances"][index],
        "classifications": intervals["classifications"][index],
        "forbidden": intervals["forbidden"][index],
    }


def _command_at(commands: list[dict[str, Any]], timestamp: float) -> tuple[int | None, dict[str, Any]]:
    if not commands:
        return None, {}
    times = [float(row["time_s"]) for row in commands]
    index = bisect.bisect_right(times, timestamp + 1e-9) - 1
    if index < 0:
        return None, {}
    row = commands[index]
    return index, {
        "time_s": float(row["time_s"]),
        "phase": row.get("phase"),
        "collective_N": float(row.get("collective_N", float("nan"))),
        "body_rate_flu_rad_s": row.get("body_rate_flu_rad_s"),
        "age_s": timestamp - float(row["time_s"]),
    }


def _contact_summary(path: Path) -> dict[str, Any]:
    contacts = read_json(path / "contacts.json")
    events: list[dict[str, Any]] = []
    for event in contacts:
        records = event.get("records", [])
        if records:
            events.append({
                "time_s": float(event["time_s"]),
                "interval_start_s": float(event.get("interval_start_s", event["time_s"])),
                "aircraft": records[0].get("aircraft"),
                "surface": records[0].get("surface"),
                "point_world_m": records[0].get("point_world_m"),
                "normal_speed_m_s": records[0].get("normal_speed_m_s"),
                "tangent_speed_m_s": records[0].get("tangent_speed_m_s"),
                "rejected": records[0].get("rejected", []),
                "record_count": len(records),
            })
    return {"event_count": len(events), "first": min(events, key=lambda row: row["time_s"]) if events else None,
            "events": events}


def _native_identity(path: Path) -> dict[str, Any]:
    """Return the saved native run identity without consulting live state."""
    summary = read_json(path / "summary.json")
    registration_path = path / "executed_registration.json"
    registration = read_json(registration_path) if registration_path.exists() else {}
    model = read_json(path / "model.json") if (path / "model.json").exists() else {}
    scene = read_json(path / "scene_provenance.json") if (path / "scene_provenance.json").exists() else {}
    firmware = registration.get("private_firmware") or {}
    outcome = summary.get("contact_outcome") or {}
    interval_stream = summary.get("contact_interval_stream") or {}
    return {
        "status": summary.get("status"),
        "passed": summary.get("passed"),
        "failure": summary.get("failure"),
        "scene_sha256": registration.get("scene_sha256") or model.get("scene_sha256"),
        "compiled_scene_sha256": scene.get("compiled_sha256"),
        "px4_binary_sha256": summary.get("binary_sha256") or firmware.get("binary_sha256"),
        "profile": summary.get("profile") or registration.get("profile"),
        "run_id": registration.get("run_id"),
        "scope": summary.get("scope") or registration.get("scope"),
        "native_launches": summary.get("native_launches"),
        "native_steps": summary.get("native_steps") or outcome.get("native_steps") or interval_stream.get("native_steps"),
        "released_at_s": summary.get("released_at_s"),
        "end_sim_s": summary.get("end_sim_s"),
        "samples": summary.get("samples"),
        "registration_path": str(registration_path),
    }


def _flatten_vector(value: np.ndarray) -> list[float]:
    return [float(item) for item in np.asarray(value, dtype=float)]


def _case(case_id: str, path: Path, local_pad: np.ndarray, mapping: dict[str, Any]) -> dict[str, Any]:
    reference, adoption = _adopted_reference(path)
    commands = _load_commands(path)
    intervals = _load_intervals(path)
    contact = _contact_summary(path)
    center = np.asarray(mapping["armor_surface_center_m"], dtype=float)
    normal = np.asarray(mapping["armor_normal"], dtype=float)
    normal /= np.linalg.norm(normal)
    across_axis = np.asarray(mapping["across_axis"], dtype=float)
    slope_axis = np.asarray(mapping["slope_axis"], dtype=float)
    half_slope, half_across = map(float, mapping["contact_region_halfsize_slope_across_m"])

    rows: list[dict[str, Any]] = []
    command_cursor = 0
    interval_cursor = 0
    del command_cursor, interval_cursor  # cursors are implicit in bisect helpers
    for frame in read_jsonl_gz(path / "frames.jsonl.gz"):
        timestamp = float(frame["timestamp"])
        truth = frame.get("truth") or {}
        position = np.asarray(truth["position_nwu"], dtype=float)
        velocity = np.asarray(truth["velocity_nwu"], dtype=float)
        actual_rotation = _mujoco_rotation(truth["quaternion_flu_to_nwu"])
        ref_position, ref_velocity, ref_acceleration, ref_jerk = reference.at(timestamp)
        reference_rotation, _ = _reference_attitude_and_rate(ref_acceleration, ref_jerk)

        actual_pad = local_pad @ actual_rotation.T + position
        reference_pad = local_pad @ reference_rotation.T + ref_position
        actual_plane = (actual_pad - center) @ normal
        reference_plane = (reference_pad - center) @ normal
        actual_across = (actual_pad - center) @ across_axis
        reference_across = (reference_pad - center) @ across_axis
        actual_slope = (actual_pad - center) @ slope_axis
        reference_slope = (reference_pad - center) @ slope_axis
        actual_pad_center = actual_pad.mean(axis=0)
        reference_pad_center = reference_pad.mean(axis=0)

        command_index, command = _command_at(commands, timestamp)
        interval_index, interval = _interval_at(intervals, timestamp)
        position_error = position - ref_position
        velocity_error = velocity - ref_velocity
        pad_center_error = actual_pad_center - reference_pad_center
        position_norm = float(np.linalg.norm(position_error))
        pad_plane_error = float(actual_plane.mean() - reference_plane.mean())
        attitude_error = _rotation_error_deg(actual_rotation, reference_rotation)
        command_force = np.asarray(frame.get("command_force_N", []), dtype=float)
        activation = np.asarray(frame.get("actual_activation_N", []), dtype=float)
        activation_error = float(np.max(np.abs(activation - command_force))) if len(command_force) else float("nan")

        diagnostic_reasons = []
        if position_norm > DIAGNOSTIC_THRESHOLDS["position_norm_m"]:
            diagnostic_reasons.append("POSITION_NORM_GT_5MM")
        if abs(pad_plane_error) > DIAGNOSTIC_THRESHOLDS["pad_plane_residual_m"]:
            diagnostic_reasons.append("PAD_PLANE_RESIDUAL_GT_5MM")
        if attitude_error > DIAGNOSTIC_THRESHOLDS["attitude_error_deg"]:
            diagnostic_reasons.append("ATTITUDE_RESIDUAL_GT_5DEG")

        rows.append({
            "time_s": timestamp,
            "position_nwu_m": _flatten_vector(position),
            "reference_position_nwu_m": _flatten_vector(ref_position),
            "velocity_nwu_m_s": _flatten_vector(velocity),
            "reference_velocity_nwu_m_s": _flatten_vector(ref_velocity),
            "position_residual_nwu_m": _flatten_vector(position_error),
            "position_residual_norm_m": position_norm,
            "velocity_residual_nwu_m_s": _flatten_vector(velocity_error),
            "velocity_residual_norm_m_s": float(np.linalg.norm(velocity_error)),
            "attitude_error_deg": attitude_error,
            "pad_plane_distance_min_m": float(actual_plane.min()),
            "pad_plane_distance_mean_m": float(actual_plane.mean()),
            "pad_plane_distance_max_m": float(actual_plane.max()),
            "reference_pad_plane_distance_mean_m": float(reference_plane.mean()),
            "pad_plane_residual_m": pad_plane_error,
            "pad_plane_closest_abs_m": float(np.min(np.abs(actual_plane))),
            "reference_pad_plane_closest_abs_m": float(np.min(np.abs(reference_plane))),
            "pad_across_min_m": float(actual_across.min()),
            "pad_across_max_m": float(actual_across.max()),
            "pad_across_center_m": float(actual_across.mean()),
            "reference_pad_across_center_m": float(reference_across.mean()),
            "pad_across_residual_m": float(actual_across.mean() - reference_across.mean()),
            "pad_slope_min_m": float(actual_slope.min()),
            "pad_slope_max_m": float(actual_slope.max()),
            "pad_slope_center_m": float(actual_slope.mean()),
            "reference_pad_slope_center_m": float(reference_slope.mean()),
            "pad_slope_residual_m": float(actual_slope.mean() - reference_slope.mean()),
            "pad_slope_edge_margin_m": float(half_slope - np.max(np.abs(actual_slope))),
            "pad_across_edge_margin_m": float(half_across - np.max(np.abs(actual_across))),
            "actual_pad_center_world_m": _flatten_vector(actual_pad_center),
            "reference_pad_center_world_m": _flatten_vector(reference_pad_center),
            "pad_center_residual_nwu_m": _flatten_vector(pad_center_error),
            "active_contact": interval["active"],
            "registered_target_clearance_m": interval["clearance_m"],
            "contact_classifications": interval["classifications"],
            "forbidden_classifications": interval["forbidden"],
            "interval_index": interval_index,
            "command_index": command_index,
            "command_time_s": command.get("time_s"),
            "command_age_s": command.get("age_s"),
            "command_phase": command.get("phase"),
            "command_collective_N": command.get("collective_N"),
            "command_body_rate_flu_rad_s": command.get("body_rate_flu_rad_s"),
            "frame_command_force_max_error_N": activation_error,
            "actual_controls": frame.get("controls"),
            "diagnostic_reasons": ",".join(diagnostic_reasons),
        })

    if not rows:
        raise ValueError(f"empty frame stream: {path}")

    def first_where(predicate):
        for row in rows:
            if predicate(row):
                return {"time_s": row["time_s"], "reasons": row["diagnostic_reasons"],
                        "position_residual_norm_m": row["position_residual_norm_m"],
                        "pad_plane_residual_m": row["pad_plane_residual_m"],
                        "attitude_error_deg": row["attitude_error_deg"]}
        return None

    earliest_primary = first_where(lambda row: bool(row["diagnostic_reasons"]))
    earliest_position = first_where(lambda row: row["position_residual_norm_m"] > DIAGNOSTIC_THRESHOLDS["position_norm_m"])
    earliest_pad = first_where(lambda row: abs(row["pad_plane_residual_m"]) > DIAGNOSTIC_THRESHOLDS["pad_plane_residual_m"])
    earliest_attitude = first_where(lambda row: row["attitude_error_deg"] > DIAGNOSTIC_THRESHOLDS["attitude_error_deg"])

    adoption_time = float(adoption["time_s"])
    adoption_row = min(rows, key=lambda row: abs(row["time_s"] - adoption_time))
    first_contact_time = None if contact["first"] is None else contact["first"]["time_s"]
    first_contact_row = (
        None if first_contact_time is None else min(rows, key=lambda row: abs(row["time_s"] - first_contact_time))
    )
    precontact = [row for row in rows if first_contact_time is None or row["time_s"] <= first_contact_time + 1e-9]
    peak = max(precontact, key=lambda row: row["position_residual_norm_m"])
    first_contact_snapshot = None
    if first_contact_row is not None:
        first_contact_snapshot = {
            "frame_time_s": first_contact_row["time_s"],
            "contact_time_s": first_contact_time,
            "frame_offset_s": first_contact_row["time_s"] - first_contact_time,
            "position_nwu_m": first_contact_row["position_nwu_m"],
            "reference_position_nwu_m": first_contact_row["reference_position_nwu_m"],
            "position_residual_nwu_m": first_contact_row["position_residual_nwu_m"],
            "position_residual_norm_m": first_contact_row["position_residual_norm_m"],
            "velocity_nwu_m_s": first_contact_row["velocity_nwu_m_s"],
            "reference_velocity_nwu_m_s": first_contact_row["reference_velocity_nwu_m_s"],
            "velocity_residual_nwu_m_s": first_contact_row["velocity_residual_nwu_m_s"],
            "attitude_error_deg": first_contact_row["attitude_error_deg"],
            "pad_plane_distance_mean_m": first_contact_row["pad_plane_distance_mean_m"],
            "reference_pad_plane_distance_mean_m": first_contact_row["reference_pad_plane_distance_mean_m"],
            "pad_plane_residual_m": first_contact_row["pad_plane_residual_m"],
            "pad_across_center_m": first_contact_row["pad_across_center_m"],
            "pad_slope_center_m": first_contact_row["pad_slope_center_m"],
            "active_contact": first_contact_row["active_contact"],
            "contact_classifications": first_contact_row["contact_classifications"],
            "forbidden_classifications": first_contact_row["forbidden_classifications"],
            "command_phase": first_contact_row["command_phase"],
            "command_age_s": first_contact_row["command_age_s"],
            "frame_command_force_max_error_N": first_contact_row["frame_command_force_max_error_N"],
        }
    return {
        "case_id": case_id,
        "path": str(path),
        "native_identity": _native_identity(path),
        "source_hashes": {
            name: sha256(path / name) for name in (
                "frames.jsonl.gz", "commands.jsonl.gz", "contact_intervals.jsonl.gz", "replan.json",
            )
        },
        "reference": {
            "adoption_time_s": adoption_time,
            "start_s": float(reference.start),
            "departure_s": float(reference.departure),
            "end_s": float(reference.end),
            "reference_type": type(reference).__name__,
        },
        "stream_counts": {
            "frames": len(rows), "commands": len(commands), "contact_intervals": intervals["count"],
        },
        "contact": contact,
        "diagnostic_thresholds": DIAGNOSTIC_THRESHOLDS,
        "earliest_loss": {
            "primary_marker": earliest_primary,
            "position_norm_gt_5mm": earliest_position,
            "pad_plane_residual_gt_5mm": earliest_pad,
            "attitude_gt_5deg": earliest_attitude,
            "meaning": "diagnostic residual marker; not a scorer or new gate",
        },
        "at_adoption": {
            "time_s": adoption_row["time_s"],
            "position_residual_nwu_m": adoption_row["position_residual_nwu_m"],
            "position_residual_norm_m": adoption_row["position_residual_norm_m"],
            "velocity_residual_nwu_m_s": adoption_row["velocity_residual_nwu_m_s"],
            "pad_plane_distance_mean_m": adoption_row["pad_plane_distance_mean_m"],
            "reference_pad_plane_distance_mean_m": adoption_row["reference_pad_plane_distance_mean_m"],
            "pad_plane_residual_m": adoption_row["pad_plane_residual_m"],
            "attitude_error_deg": adoption_row["attitude_error_deg"],
        },
        "at_first_contact_frame": first_contact_snapshot,
        "precontact_peak_position_residual": {
            "time_s": peak["time_s"],
            "position_residual_norm_m": peak["position_residual_norm_m"],
            "pad_plane_residual_m": peak["pad_plane_residual_m"],
        },
        "rows": rows,
        "commands": commands,
    }


def _write_case_csv(case: dict[str, Any], path: Path) -> None:
    rows = case["rows"]
    output = path / f"{case['case_id']}_alignment.csv"
    fields = [
        "time_s", "position_residual_norm_m", "velocity_residual_norm_m_s", "attitude_error_deg",
        "pad_plane_distance_min_m", "pad_plane_distance_mean_m", "pad_plane_distance_max_m",
        "reference_pad_plane_distance_mean_m", "pad_plane_residual_m", "pad_plane_closest_abs_m",
        "pad_across_center_m", "reference_pad_across_center_m", "pad_across_residual_m",
        "pad_slope_center_m", "reference_pad_slope_center_m", "pad_slope_residual_m",
        "pad_slope_edge_margin_m", "pad_across_edge_margin_m", "active_contact",
        "registered_target_clearance_m", "contact_classifications", "forbidden_classifications",
        "command_time_s", "command_age_s", "command_phase", "command_collective_N",
        "frame_command_force_max_error_N", "diagnostic_reasons",
    ]
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fields})


def _plot(cases: list[dict[str, Any]], output: Path) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return False
    figure, axes = plt.subplots(len(cases), 2, figsize=(13, 3.5 * len(cases)), squeeze=False)
    for row_index, case in enumerate(cases):
        rows = case["rows"]
        time = np.asarray([row["time_s"] for row in rows])
        plane = np.asarray([row["pad_plane_distance_mean_m"] for row in rows]) * 1000.
        ref_plane = np.asarray([row["reference_pad_plane_distance_mean_m"] for row in rows]) * 1000.
        residual = np.asarray([row["position_residual_norm_m"] for row in rows]) * 1000.
        ax = axes[row_index, 0]
        ax.plot(time, plane, label="actual pad plane")
        ax.plot(time, ref_plane, "--", label="reference pad plane")
        ax.axhline(0., color="k", linewidth=.6)
        ax.axhline(5., color="tab:red", linestyle=":", linewidth=.8, label="5 mm diagnostic")
        if case["contact"]["first"]:
            ax.axvline(case["contact"]["first"]["time_s"], color="tab:orange", linewidth=.8, label="first contact")
        ax.set_ylabel("pad plane distance (mm)")
        ax.set_title(f"{case['case_id']}: target-normal pad alignment")
        ax.grid(alpha=.25)
        ax.legend(fontsize=8, loc="best")
        ax = axes[row_index, 1]
        ax.plot(time, residual, label="COM position residual")
        ax.axhline(5., color="tab:red", linestyle=":", linewidth=.8, label="5 mm diagnostic")
        ax.axvline(case["reference"]["adoption_time_s"], color="tab:purple", linewidth=.8, label="terminal adoption")
        if case["contact"]["first"]:
            ax.axvline(case["contact"]["first"]["time_s"], color="tab:orange", linewidth=.8, label="first contact")
        ax.set_ylabel("position residual norm (mm)")
        ax.set_xlabel("native simulation time (s)")
        ax.grid(alpha=.25)
        ax.legend(fontsize=8, loc="best")
    figure.tight_layout()
    figure.savefig(output / "alignment_timeline.png", dpi=150)
    plt.close(figure)
    return True


def run(output: Path, cases: dict[str, Path] = CASES) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    mapping = read_json(MAPPING)
    local_pad, pad_identity = _compiled_pad_vertices(SCENE)
    results = []
    plot_cases = []
    for case_id, path in cases.items():
        result = _case(case_id, path, local_pad, mapping)
        plot_cases.append(result)
        # Keep the large timeline in CSV; JSON contains the run identity and
        # key snapshots so a reviewer need not decode gzip streams.  The plot
        # reuses this in-memory result instead of parsing
        # the three native streams a second time.
        _write_case_csv(result, output)
        json_result = {key: value for key, value in result.items() if key not in ("rows", "commands")}
        json_result["timeline_csv"] = f"{case_id}_alignment.csv"
        (output / f"{case_id}_summary.json").write_text(
            json.dumps(json_result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        results.append(json_result)
    plot_written = _plot(plot_cases, output)
    receipt = {
        "schema": "rm27.non_rl.o11_native_alignment_diagnosis.v1",
        "status": "PASS_OFFLINE_DIAGNOSTIC",
        "scope": "SAVED_REFERENCE_NATIVE_FRAME_COMMAND_INTERVAL_ALIGNMENT",
        "physics_steps": 0,
        "native_launches": 0,
        "solver_calls": 0,
        "scorer_calls": 0,
        "hardware_operations": 0,
        "truth_for_control": False,
        "formal_authority": False,
        "scene": pad_identity,
        "target_mapping_sha256": sha256(MAPPING),
        "cases": results,
        "plot_written": plot_written,
    }
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    receipt = run(args.output)
    print(json.dumps({
        "status": receipt["status"],
        "cases": [
            {
                "case_id": case["case_id"],
                "contact": None if case["contact"]["first"] is None else {
                    "time_s": case["contact"]["first"]["time_s"],
                    "aircraft": case["contact"]["first"]["aircraft"],
                    "surface": case["contact"]["first"]["surface"],
                },
                "earliest_loss": case["earliest_loss"]["primary_marker"],
            }
            for case in receipt["cases"]
        ],
        "physics_steps": receipt["physics_steps"],
        "native_launches": receipt["native_launches"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
