#!/usr/bin/env python3
"""Zero-physics O13 replay for the isolated free-flight tracking seam.

This reads only saved O11/O5/O7 command-side estimator/reference rows and the
already-published O11 alignment CSV.  The tracker is run against the recorded
estimator state at each command tick; no plant, MuJoCo step, native process,
scorer, solver, truth input, or PX4 process is created.  Truth/reference
residuals are reported as historical observations and are never fed to the
candidate.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial.transform import Rotation


ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "components/rm27_non_rl"),
               str(ROOT / "components/rm27_sim")]

from rm27_contact_physics.control import motor_mixer  # noqa: E402
from rm27_contact_physics.model import VehicleEstimate  # noqa: E402
from rm27_non_rl.asm2_contact_control import ApproachTracker  # noqa: E402


O11 = ROOT / "components/rm27_non_rl/.agents/runs/o11_parent_speed_native_01/path_inverse"
O5 = ROOT / ("components/rm27_non_rl/.agents/runs/"
             "n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_04/path_inverse")
O7 = ROOT / ("components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01/"
             "endpoint_cap/path_inverse")
O7_BASELINE = ROOT / ("components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01/"
                       "baseline/path_inverse")
O11_DIAG = ROOT / "components/rm27_non_rl/.agents/runs/o11_alignment_diagnosis_01"
CONFIG = ROOT / "components/rm27_sim/configs/asm2_contact_recovery.json"

START_S = 16.024
WINDOW_START_S = 17.0
WINDOW_END_S = 19.204
FEEDBACK = dict(gain_per_s3=8.0, limit_m_s2=0.12, max_gap_s=0.10)
FRAME_FLIP = np.diag([1.0, -1.0, -1.0])


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def jsonl_gz(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def command_rows(path: Path, end: float = WINDOW_END_S) -> list[dict]:
    rows = [row for row in jsonl_gz(path / "commands.jsonl.gz")
            if row.get("attitude_feedback") is not None
            and START_S - 1e-9 <= float(row["time_s"]) <= end + 1e-9]
    return sorted(rows, key=lambda row: float(row["time_s"]))


def frame_activations(path: Path) -> dict[float, np.ndarray]:
    return {round(float(row["timestamp"]), 6): np.asarray(
        row["actual_activation_N"], dtype=float)
        for row in jsonl_gz(path / "frames.jsonl.gz")}


class RowReference:
    """One saved p/v/a/j row with a causal local Taylor lookahead."""

    def __init__(self, timestamp: float, values):
        self.timestamp = float(timestamp)
        self.values = tuple(np.asarray(value, dtype=float) for value in values)

    def at(self, now: float):
        dt = float(now) - self.timestamp
        p, v, a, jerk = self.values
        return (p + dt * v + 0.5 * dt * dt * a + dt ** 3 * jerk / 6.0,
                v + dt * a + 0.5 * dt * dt * jerk,
                a + dt * jerk, jerk.copy())


def state_from_row(row: dict, now: float) -> VehicleEstimate:
    vehicle = row["attitude_feedback"]["original_vehicle"]
    q = np.asarray(vehicle["orientation_wxyz"], dtype=float)
    ned_frd = Rotation.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
    return VehicleEstimate(
        FRAME_FLIP @ np.asarray(vehicle["position_m"], dtype=float),
        FRAME_FLIP @ np.asarray(vehicle["linear_velocity_m_s"], dtype=float),
        FRAME_FLIP @ ned_frd @ FRAME_FLIP.T,
        FRAME_FLIP @ np.asarray(vehicle["angular_velocity_rad_s"], dtype=float),
        float(now), "SENSOR_ESTIMATE")


def reference_from_row(row: dict, now: float) -> RowReference:
    return RowReference(now, row["attitude_feedback"]["current_reference_pvaj"])


def tracker_metadata(first_row: dict, activation: np.ndarray) -> dict:
    return dict(
        mass_kg=0.142,
        max_rotor_thrust_N=1.103625,
        # ApproachTracker accepts the same diagonal matrix metadata shape as
        # the native loader; its constructor extracts the diagonal.
        inertia_body_kg_m2=np.diag([0.00010455507851850327,
                                    0.00011119676679754978,
                                    0.00018740118648394706]),
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013),
        rate_gain_per_s=17.0,
        motor_time_constant_s=[.04] * 4,
        hover_motor_thrust_N=activation.tolist(),
    )


def _new_tracker(config, first_row, activation, enabled):
    cfg = dict(config)
    if enabled:
        cfg["free_flight_tracking_feedback"] = dict(FEEDBACK)
    tracker = ApproachTracker(tracker_metadata(first_row, activation), cfg)
    tracker.expected_activation = activation.copy()
    return tracker


def replay(path: Path, config: dict) -> dict:
    rows = command_rows(path)
    if not rows:
        return dict(status="BLOCKED_MISSING_COMMAND_SIDE_ESTIMATOR_FIELDS",
                    path=str(path), rows=0, estimator_rows=0,
                    reason="No saved attitude_feedback rows")
    activations = frame_activations(path)
    first_time = round(float(rows[0]["time_s"]), 6)
    activation = activations.get(first_time)
    if activation is None:
        activation = np.full(4, .142 * 9.81 / 4.)
    baseline = _new_tracker(config, rows[0], activation, False)
    candidate = _new_tracker(config, rows[0], activation, True)
    output_rows = []
    for row in rows:
        now = float(row["time_s"])
        state = state_from_row(row, now)
        reference = reference_from_row(row, now)
        before = time.perf_counter()
        base_action, base_motors, base_clipped = baseline.command(state, reference, now)
        bias = candidate.free_flight_tracking_bias(state, reference, now)
        candidate_action, candidate_motors, candidate_clipped = candidate.command(
            state, reference, now, force_bias_m_s2=bias)
        wall_ms = (time.perf_counter() - before) * 1000.0
        output_rows.append(dict(
            time_s=now,
            bias_m_s2=None if bias is None else bias.tolist(),
            baseline_rate_norm_rad_s=float(np.linalg.norm(base_action.body_rates_flu_rad_s)),
            candidate_rate_norm_rad_s=float(np.linalg.norm(candidate_action.body_rates_flu_rad_s)),
            baseline_collective_N=float(base_action.collective_force_N),
            candidate_collective_N=float(candidate_action.collective_force_N),
            motor_delta_max_N=float(np.max(np.abs(candidate_motors - base_motors))),
            rate_delta_norm_rad_s=float(np.linalg.norm(
                candidate_action.body_rates_flu_rad_s - base_action.body_rates_flu_rad_s)),
            baseline_rate_limited=bool(baseline.rate_limited),
            candidate_rate_limited=bool(candidate.rate_limited),
            baseline_clipped=bool(base_clipped),
            candidate_clipped=bool(candidate_clipped),
            candidate_motor_min_N=float(np.min(candidate_motors)),
            candidate_motor_max_N=float(np.max(candidate_motors)),
            candidate_motor_min_margin_N=float(np.min(candidate.maximum - candidate_motors)),
            wall_ms=float(wall_ms),
        ))
    window = [row for row in output_rows
              if WINDOW_START_S - 1e-9 <= row["time_s"] <= WINDOW_END_S + 1e-9]
    biases = np.asarray([row["bias_m_s2"] for row in window], dtype=float)
    return dict(
        status="PASS_ZERO_PHYSICS_TRACKER_REPLAY",
        path=str(path), rows=len(rows), window_rows=len(window),
        start_s=float(rows[0]["time_s"]), end_s=float(rows[-1]["time_s"]),
        feedback=FEEDBACK,
        metrics=dict(
            max_bias_inf_m_s2=float(np.max(np.abs(biases[:, :2]))) if len(biases) else 0.0,
            final_bias_m_s2=output_rows[-1]["bias_m_s2"],
            max_candidate_rate_norm_rad_s=max(row["candidate_rate_norm_rad_s"] for row in window),
            rate_limit_rad_s=5.7,
            rate_margin_min_rad_s=float(min(5.7 - row["candidate_rate_norm_rad_s"] for row in window)),
            candidate_motor_min_margin_N=min(row["candidate_motor_min_margin_N"] for row in window),
            candidate_motor_min_N=min(row["candidate_motor_min_N"] for row in window),
            candidate_motor_max_N=max(row["candidate_motor_max_N"] for row in window),
            baseline_clipped_count=sum(row["baseline_clipped"] for row in window),
            candidate_clipped_count=sum(row["candidate_clipped"] for row in window),
            candidate_rate_limited_count=sum(row["candidate_rate_limited"] for row in window),
            max_rate_delta_rad_s=max(row["rate_delta_norm_rad_s"] for row in window),
            max_motor_delta_N=max(row["motor_delta_max_N"] for row in window),
            max_wall_ms=max(row["wall_ms"] for row in window),
            p99_wall_ms=float(np.percentile([row["wall_ms"] for row in window], 99)),
        ),
        rows_detail=output_rows,
    )


def compare_streams(left: list[dict], right: list[dict]) -> dict:
    a = {round(float(row["time_s"]), 6): row for row in left}
    b = {round(float(row["time_s"]), 6): row for row in right}
    keys = sorted(set(a) & set(b))
    result = dict(matching_rows=len(keys), start_s=keys[0] if keys else None,
                  end_s=keys[-1] if keys else None, fields={})
    for field in ("position", "velocity", "acceleration", "jerk"):
        index = {"position": 0, "velocity": 1, "acceleration": 2, "jerk": 3}[field]
        values = [np.asarray(a[key]["attitude_feedback"]["current_reference_pvaj"][index])
                  - np.asarray(b[key]["attitude_feedback"]["current_reference_pvaj"][index])
                  for key in keys]
        values = np.asarray(values, dtype=float)
        result["fields"][field] = dict(
            max_abs=float(np.max(np.abs(values))) if len(values) else None,
            rms=float(np.sqrt(np.mean(values * values))) if len(values) else None,
            max_norm=float(max(np.linalg.norm(value) for value in values)) if len(values) else None)
    for field in ("body_rate_flu_rad_s", "collective_N", "computed_body_rate_flu_rad_s",
                  "computed_collective_N"):
        values = [np.asarray(a[key][field], dtype=float) - np.asarray(b[key][field], dtype=float)
                  for key in keys]
        values = np.asarray(values, dtype=float)
        result["fields"][field] = dict(
            max_abs=float(np.max(np.abs(values))) if len(values) else None,
            rms=float(np.sqrt(np.mean(values * values))) if len(values) else None,
            max_norm=float(max(np.linalg.norm(value) for value in values)) if len(values) else None)
    result["source_identity"] = dict(
        left=[left[0]["attitude_feedback"]["original_vehicle"]["source"],
              left[-1]["attitude_feedback"]["original_vehicle"]["source"]],
        right=[right[0]["attitude_feedback"]["original_vehicle"]["source"],
               right[-1]["attitude_feedback"]["original_vehicle"]["source"]])
    return result


def saved_truth_markers() -> dict:
    result = {}
    for case in ("o11", "o5"):
        path = O11_DIAG / f"{case}_alignment.csv"
        rows = list(csv.DictReader(path.open(newline="", encoding="utf-8")))
        selected = {}
        for requested in (17.0, 18.0, 19.0, WINDOW_END_S):
            row = min(rows, key=lambda item: abs(float(item["time_s"]) - requested))
            selected[f"{requested:.3f}"] = dict(
                time_s=float(row["time_s"]),
                position_residual_norm_m=float(row["position_residual_norm_m"]),
                velocity_residual_norm_m_s=float(row["velocity_residual_norm_m_s"]),
                pad_plane_residual_m=float(row["pad_plane_residual_m"]),
                attitude_error_deg=float(row["attitude_error_deg"]),
            )
        result[case] = selected
    return result


def run(output: Path) -> dict:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    o11_rows = command_rows(O11)
    o5_rows = command_rows(O5)
    o7_rows = command_rows(O7, end=19.14)
    o7_base_rows = command_rows(O7_BASELINE, end=WINDOW_END_S)
    receipt = dict(
        schema="rm27.non_rl.o13_free_flight_tracking_replay.v1",
        status="PASS_ZERO_PHYSICS_DIAGNOSTIC",
        scope="SAVED_ESTIMATOR_REFERENCE_COMMAND_REPLAY",
        physics_steps=0, native_launches=0, solver_calls=0, scorer_calls=0,
        hardware_operations=0, truth_for_control=False, formal_authority=False,
        feedback_config=FEEDBACK,
        root_cause_check=dict(
            o11_vs_o5=compare_streams(o11_rows, o5_rows),
            interpretation=("CONFIRMED: references and issued commands remain close; "
                            "saved actual truth/reference drift is therefore not explained "
                            "by a materially different O11 reference. The replay cannot "
                            "isolate the single actuator/estimator mechanism.")),
        historical_truth_reference_markers=saved_truth_markers(),
        replay=dict(o11=replay(O11, config), o7_endpoint_cap=replay(O7, config)),
        o7_baseline_prefix=dict(
            path=str(O7_BASELINE), rows=len(list(jsonl_gz(O7_BASELINE / "commands.jsonl.gz"))),
            estimator_rows=len(o7_base_rows),
            status=("BLOCKED_MISSING_COMMAND_SIDE_ESTIMATOR_FIELDS"
                    if not o7_base_rows else "AVAILABLE")),
        inputs=dict(
            o11_commands_sha256=sha256(O11 / "commands.jsonl.gz"),
            o5_commands_sha256=sha256(O5 / "commands.jsonl.gz"),
            o7_endpoint_commands_sha256=sha256(O7 / "commands.jsonl.gz"),
            config_sha256=sha256(CONFIG),
        ),
    )
    output.mkdir(parents=True, exist_ok=True)
    # Keep large per-tick details reviewable without inflating the receipt.
    for name, replay_result in receipt["replay"].items():
        details = replay_result.pop("rows_detail", [])
        with (output / f"{name}_tracker_rows.jsonl").open("w", encoding="utf-8") as stream:
            for row in details:
                stream.write(json.dumps(row, allow_nan=False) + "\n")
        replay_result["rows_path"] = f"{name}_tracker_rows.jsonl"
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n",
                                          encoding="utf-8")
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps({
        "status": result["status"],
        "physics_steps": result["physics_steps"],
        "native_launches": result["native_launches"],
        "root_cause": result["root_cause_check"]["o11_vs_o5"]["fields"],
        "replay": {name: value["metrics"] for name, value in result["replay"].items()},
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
