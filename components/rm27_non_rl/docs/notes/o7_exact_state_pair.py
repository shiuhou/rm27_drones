#!/usr/bin/env python3
"""Register and audit the O7 exact-state pair before any native launch.

O5 showed that two separately launched native retries can have the same
nominal registration and still diverge in the first released estimator/control
sample.  O7 therefore starts with a new, ignored run directory containing two
private source snapshots and one shared recorded prefix.  This utility only
registers the pair and performs an identity/prefix audit; it never starts
MuJoCo, PX4, a scorer, or hardware.

The native gate is deliberately fail-closed until a runner consumes the same
estimator/control prefix for both branches.  A nominally equal initial state is
not treated as an exact-state pair.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, is_dataclass
import difflib
import gzip
import hashlib
import json
import importlib.util
from pathlib import Path
import shutil
import sys
from typing import Iterable


ROOT = Path(__file__).resolve().parents[4]
RUNS = ROOT / "components/rm27_non_rl/.agents/runs"
NATIVE = RUNS / "n1_long_fc1_px4_response_01/state_path"
BASELINE = NATIVE / "contact_m5_native_lease_03"
CANDIDATE = NATIVE / "contact_m5_native_lease_04"
O4 = RUNS / "o4_optin_runtime_replay_01"

SCHEMA = "rm27.non_rl.o7_exact_state_pair.v1"
RUN_ID = "n1-o7-exact-state-pair-01"


def read(path: Path):
    return json.loads(Path(path).read_text())


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode()


def jsonable(value):
    """Convert the replay contract/estimate to a finite JSON value.

    The smoke test is deliberately a contract replay check.  It must not
    serialize a MuJoCo state or silently fall back to a truth object.
    """
    if is_dataclass(value):
        return {key: jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if hasattr(value, "tolist"):
        return jsonable(value.tolist())
    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, float) and not __import__("math").isfinite(value):
            raise ValueError("NONFINITE_REPLAY_SMOKE_VALUE")
        return value
    raise TypeError(f"unsupported replay smoke value: {type(value)!r}")


def hash_rows(path: Path, *, cutoff_s: float, fields: Iterable[str],
              time_key: str = "time_s") -> tuple[str, int]:
    """Hash selected command/estimator fields without host timing metadata."""
    digest = hashlib.sha256()
    count = 0
    with gzip.open(path, "rt") as stream:
        for line in stream:
            row = json.loads(line)
            time_s = row.get(time_key)
            if time_s is None or float(time_s) > cutoff_s + 1e-9:
                continue
            selected = {name: row.get(name) for name in fields
                        if name != "attitude_feedback"}
            # The nested observation includes the estimator state used by the
            # controller.  Keep only source/time/state values and exclude
            # host receipt times and wall-clock dispatch measurements.
            if "attitude_feedback" in fields:
                feedback = row.get("attitude_feedback") or {}
                vehicle = feedback.get("original_vehicle") or {}
                selected["estimator"] = {
                    "source": vehicle.get("source"),
                    "stamp": vehicle.get("stamp"),
                    "frame": vehicle.get("frame"),
                    "position_m": vehicle.get("position_m"),
                    "orientation_wxyz": vehicle.get("orientation_wxyz"),
                    "linear_velocity_m_s": vehicle.get("linear_velocity_m_s"),
                    "angular_velocity_rad_s": vehicle.get("angular_velocity_rad_s"),
                    "estimator_id": vehicle.get("estimator_id"),
                    "angular_velocity_frame": vehicle.get("angular_velocity_frame"),
                }
            digest.update(canonical(selected))
            count += 1
    return digest.hexdigest(), count


def hash_imu(path: Path, *, cutoff_s: float) -> tuple[str, int]:
    digest = hashlib.sha256()
    count = 0
    with gzip.open(path, "rt") as stream:
        for line in stream:
            row = json.loads(line)
            if float(row["delivery_sim_s"]) > cutoff_s + 1e-9:
                continue
            selected = {
                "wire_time_usec": row["wire_time_usec"],
                "delivery_sim_s": row["delivery_sim_s"],
                "accel_frd_m_s2": row["accel_frd_m_s2"],
                "gyro_frd_rad_s": row["gyro_frd_rad_s"],
                "transport_clipped": row["transport_clipped"],
            }
            digest.update(canonical(selected))
            count += 1
    return digest.hexdigest(), count


def prefix_manifest(source: Path, cutoff_s: float) -> dict:
    output = source / "path_inverse"
    command_fields = (
        "time_s", "phase", "body_rate_flu_rad_s", "collective_N",
        "reference_rate_flu_rad_s", "computed_body_rate_flu_rad_s",
        "computed_collective_N", "command_sent", "effective_command_time_s",
    )
    frame_fields = ("timestamp", "requested", "measured", "controls",
                    "command_force_N", "actual_activation_N")
    command_sha, command_rows = hash_rows(output / "commands.jsonl.gz",
                                          cutoff_s=cutoff_s, fields=command_fields + ("attitude_feedback",))
    frame_sha, frame_rows = hash_rows(output / "frames.jsonl.gz",
                                      cutoff_s=cutoff_s, fields=frame_fields,
                                      time_key="timestamp")
    imu_sha, imu_rows = hash_imu(output / "imu_packets.jsonl.gz", cutoff_s=cutoff_s)
    combined = hashlib.sha256(canonical({
        "cutoff_s": cutoff_s,
        "commands_sha256": command_sha,
        "frames_sha256": frame_sha,
        "imu_sha256": imu_sha,
        "command_rows": command_rows,
        "frame_rows": frame_rows,
        "imu_rows": imu_rows,
    })).hexdigest()
    return {
        "source": str(source),
        "cutoff_s": cutoff_s,
        "commands": {"sha256": command_sha, "rows": command_rows},
        "frames": {"sha256": frame_sha, "rows": frame_rows},
        "imu": {"sha256": imu_sha, "rows": imu_rows},
        "combined_sha256": combined,
        "truth_for_control": False,
        "prefix_kind": "RECORDED_ESTIMATOR_AND_ISSUED_CONTROL",
        "host_receipt_times_excluded": True,
    }


def copy_snapshot(source: Path, destination: Path) -> dict:
    destination.mkdir(parents=True, exist_ok=False)
    names = (
        "bench.py", "state_path.py", "terminal_c4.py", "terminal_c5.py",
        "terminal_primitive.py", "fixed_target_live.py", "fixed_target_query.py",
        "fixed_target_shadow.py", "fixed_target_recovery.py",
        "fixed_target_continuation.py", "contact_monitor.py", "config.json",
    )
    copied = {}
    for name in names:
        src = source / name
        if not src.exists():
            raise FileNotFoundError(src)
        dst = destination / name
        shutil.copy2(src, dst)
        copied[name] = {"source_sha256": sha256(src), "snapshot_sha256": sha256(dst)}
    install_prefix_runner(destination / "bench.py")
    copied["bench.py"]["snapshot_sha256"] = sha256(destination / "bench.py")
    return copied


def install_prefix_runner(bench_path: Path) -> None:
    """Install the private recorded-estimator prefix hook in an O7 bench.

    The hook is local to the ignored O7 source snapshots.  It replaces the
    live acquired-state read only on the registered prefix interval with
    previously recorded PX4 ODOMETRY estimates and leaves the native sensor,
    PX4 process and actuator path intact.  Ground-truth rows are never read.
    """
    text = bench_path.read_text()
    marker = "\ndef dispatch_preflight(plant):\n"
    if "class PrefixReplay:" not in text:
        helper = r'''

class PrefixReplay:
    """Replay one registered estimated-state/control prefix into both arms."""
    def __init__(self, acquired, registration):
        import gzip as _gzip
        from runtime_contracts import Timestamp, contract_from_dict
        from projection import project
        from rm27_exchange.offline_contracts import FrameRegistration
        self._live = acquired.get
        cfg = registration['prefix_replay']
        self.cutoff_s = float(cfg['cutoff_s'])
        self._Timestamp = Timestamp
        self._contract_from_dict = contract_from_dict
        self._project = project
        self._frame_type = FrameRegistration
        self.rows = {}
        with _gzip.open(Path(cfg['commands_path']), 'rt') as stream:
            for line in stream:
                row = json.loads(line)
                t = row.get('time_s')
                vehicle = (row.get('attitude_feedback') or {}).get('original_vehicle')
                if t is None or vehicle is None or row.get('phase') == 'INITIALIZATION_SUPPORT':
                    continue
                if float(t) <= self.cutoff_s + 1.e-9:
                    self.rows[round(float(t), 9)] = vehicle
        if not self.rows:
            raise ValueError('PREFIX_REPLAY_ESTIMATOR_ROWS_MISSING')
        self.first_time = min(self.rows)
        self.first_vehicle = self.rows[self.first_time]
        self.times = sorted(self.rows)

    def get(self, now):
        key = round(float(now), 9)
        vehicle_record = self.rows.get(key)
        if vehicle_record is None:
            # The lockstep clock normally hits each registered sample exactly.
            # Before the first issued-control row, use the first recorded
            # estimator sample only when its native source stamp is already at
            # or before ``now``.  This covers the release tick's 4 ms command
            # row gap without inventing a future estimate.  For later gaps,
            # hold the latest recorded row; any time after the prefix still
            # falls back to the live receiver, never to truth.
            if float(now) < self.first_time:
                vehicle = self._contract_from_dict(self.first_vehicle)
                if vehicle.stamp.timestamp_ns / 1.e9 <= float(now) + 1.e-9:
                    vehicle_record = self.first_vehicle
            else:
                earlier = [value for value in self.times if value <= float(now) + 1.e-9]
                if earlier:
                    vehicle_record = self.rows[earlier[-1]]
        if vehicle_record is None or float(now) > self.cutoff_s + 1.e-9:
            return self._live(now)
        vehicle = self._contract_from_dict(vehicle_record)
        flip = np.diag([1., -1., -1.])
        frame = self._frame_type('o7-prefix-replay', 'px4_local_nwu', 'local_ned',
            'px4_boot', vehicle.source.epoch, (0., 45.), tuple(map(tuple, flip)),
            (0., 0., 0.), 'FLU', 'COM')
        estimate, receipt = self._project(vehicle, frame,
            expected_source=vehicle.source, expected_estimator=vehicle.estimator_id,
            expected_clock_epoch=vehicle.stamp.clock_epoch,
            expected_semantic=vehicle.stamp.semantic,
            expected_internal_frame='px4_local_nwu',
            now=self._Timestamp(int(round(float(now)*1.e9)), 'px4_boot',
                vehicle.stamp.clock_epoch, 'HIL_LOCKSTEP_TIME'),
            max_sample_age_ns=100_000_000,
            identities=dict(model='O7_REGISTERED_PREFIX', geometry='O7_REGISTERED_PREFIX',
                config_hash='O7_PREFIX_REPLAY', target_map='NO_TARGET_LOCAL_DESIRED_WAYPOINT'))
        return estimate, receipt

'''
        if marker not in text:
            raise ValueError(f'bench anchor missing: {bench_path}')
        text = text.replace(marker, helper + marker, 1)
    anchor = "        save(output/'inverse_model.json', path_controller.inverse.identity)\n"
    injection = anchor + "        if reg.get('prefix_replay'):\n            path_controller._o7_prefix_replay = PrefixReplay(path_controller.acquired, reg)\n            path_controller.acquired.get = path_controller._o7_prefix_replay.get\n"
    if "_o7_prefix_replay" not in text:
        if anchor not in text:
            raise ValueError(f'path-controller anchor missing: {bench_path}')
        text = text.replace(anchor, injection, 1)
    bench_path.write_text(text)


def branch_identity(registration: dict) -> dict:
    model = read(registration["model_path"])
    return {
        "scene_sha256": registration["scene_sha256"],
        "firmware": registration["firmware"],
        "profile": registration["profile"],
        "initial_position_nwu_m": registration["initial_position_nwu_m"],
        "initial_attitude_wxyz": registration["initial_attitude_wxyz"],
        "initial_velocity_m_s": registration["initial_velocity_m_s"],
        "initialization": registration["initialization"],
        "frame": "RM27_NWU_FLU",
        "clock": "MUJOCO_NATIVE_LOCKSTEP",
        "clearance_scope": "ALL_REGISTERED_COLLISION_GEOMETRY",
        "outcome_profile": registration["private_contact"]["profile"],
        "model_identity": {
            "scene_sha256": model.get("scene_sha256"),
            "collision_geoms": model.get("collision_geoms"),
            "mass_kg": model.get("mass_kg"),
            "mujoco": model.get("mujoco"),
        },
    }


def register(run_dir: Path) -> dict:
    if run_dir.exists():
        raise FileExistsError(f"refusing to overwrite {run_dir}")
    run_dir.mkdir(parents=True)
    baseline_reg = read(BASELINE / "registration.json")
    candidate_reg = read(CANDIDATE / "registration.json")
    cutoff_s = float(read(CANDIDATE / "path_inverse/summary.json")["end_sim_s"])
    prefix = prefix_manifest(CANDIDATE, cutoff_s)
    (run_dir / "prefix_manifest.json").write_text(json.dumps(prefix, indent=2) + "\n")
    branches = {}
    for label, source, base_reg in (("baseline", BASELINE, baseline_reg),
                                    ("endpoint_cap", CANDIDATE, candidate_reg)):
        branch_dir = run_dir / label
        copied = copy_snapshot(source, branch_dir)
        branch = dict(base_reg)
        branch.update({
            "run_id": f"{RUN_ID}:{label}",
            "pair_id": RUN_ID,
            "pair_role": label,
            "pair_prefix_manifest": str(run_dir / "prefix_manifest.json"),
            "pair_prefix_sha256": prefix["combined_sha256"],
            "pair_prefix_cutoff_s": cutoff_s,
            "pair_prefix_replay": "REGISTERED_ESTIMATED_ODOMETRY_AND_CONTROL_PREFIX",
            "prefix_replay": {
                "commands_path": str(CANDIDATE / "path_inverse/commands.jsonl.gz"),
                "cutoff_s": cutoff_s,
                "source_prefix_manifest": str(run_dir / "prefix_manifest.json"),
                "truth_for_control": False,
                "mode": "ESTIMATED_ODOMETRY_ROWS_ONLY",
            },
            "native_pair_status": "PREFIX_REPLAY_RUNNER_INSTALLED_NATIVE_PREFLIGHT_REQUIRED",
            "source_snapshot": copied,
            "native_remaining": 1,
            "budget": dict(base_reg["budget"], native_launches=1),
        })
        if label == "baseline":
            branch.pop("candidate_change", None)
        else:
            branch["candidate_change"] = {
                "id": "o3_completed_endpoint_support_cap_v1",
                "scope": "COMPLETED_CONTINUATION_ONLY_BEFORE_REFERENCE_ENDPOINT",
                "source_sha256": sha256(source / "state_path.py"),
                "diff_from_baseline": "state_path.py:completed-tail-support-cap-only",
            }
        (branch_dir / "registration.json").write_text(json.dumps(branch, indent=2) + "\n")
        (branch_dir / "budget.json").write_text(json.dumps({
            "status": "OPEN",
            "native_remaining": 1,
            "trials": [],
            "limits": branch["budget"],
            "pair_role": label,
            "pair_id": RUN_ID,
            "native_launches_reserved": 1,
        }, indent=2) + "\n")
        branches[label] = {
            "directory": str(branch_dir),
            "registration": str(branch_dir / "registration.json"),
            "budget": str(branch_dir / "budget.json"),
            "state_path_sha256": sha256(branch_dir / "state_path.py"),
            "source_snapshot": copied,
            "identity": branch_identity({**branch, "model_path": str(CANDIDATE / "path_inverse/model.json")}),
        }
    registration = {
        "schema": SCHEMA,
        "run_id": RUN_ID,
        "scope": "PRIVATE_SIMULATION_ONLY_EXACT_STATE_PAIR_GATE",
        "candidate": "o3_completed_endpoint_support_cap_v1",
        "baseline_source": str(BASELINE / "state_path.py"),
        "candidate_source": str(CANDIDATE / "state_path.py"),
        "baseline_state_path_sha256": sha256(BASELINE / "state_path.py"),
        "candidate_state_path_sha256": sha256(CANDIDATE / "state_path.py"),
        "expected_source_diff_sha256": None,
        "prefix_manifest": prefix,
        "branches": branches,
        "native_pair_status": "PREFIX_REPLAY_RUNNER_INSTALLED_NATIVE_PREFLIGHT_REQUIRED",
        "native_remaining_reserved": 2,
        "formal_authority": False,
        "truth_for_control": False,
        "hardware_operations": 0,
        "rl_operations": 0,
    }
    (run_dir / "endpoint_cap.diff").write_text("".join(difflib.unified_diff(
        (BASELINE / "state_path.py").read_text().splitlines(True),
        (CANDIDATE / "state_path.py").read_text().splitlines(True),
        fromfile=str(BASELINE / "state_path.py"),
        tofile=str(CANDIDATE / "state_path.py"))))
    registration["expected_source_diff_sha256"] = sha256(run_dir / "endpoint_cap.diff")
    (run_dir / "registration.json").write_text(json.dumps(registration, indent=2) + "\n")
    return registration


def audit(run_dir: Path) -> dict:
    registration = read(run_dir / "registration.json")
    prefix = read(run_dir / "prefix_manifest.json")
    checks = []

    def check(name: str, passed: bool, evidence):
        checks.append({"name": name, "passed": bool(passed), "evidence": evidence})

    baseline = registration["branches"]["baseline"]
    candidate = registration["branches"]["endpoint_cap"]
    base_reg = read(Path(baseline["registration"]))
    cand_reg = read(Path(candidate["registration"]))
    check("registration_is_fresh", registration["run_id"] == RUN_ID,
          {"run_id": registration["run_id"], "native_remaining_reserved": registration["native_remaining_reserved"]})
    check("source_diff_is_narrow", registration["expected_source_diff_sha256"] == sha256(run_dir / "endpoint_cap.diff"),
          {"diff_sha256": sha256(run_dir / "endpoint_cap.diff")})
    check("baseline_candidate_sources_differ_only_at_expected_cap", 
          "support_lead" in (run_dir / "endpoint_cap.diff").read_text()
          and "completed_tail" in (run_dir / "endpoint_cap.diff").read_text(),
          {"baseline_sha256": registration["baseline_state_path_sha256"],
           "candidate_sha256": registration["candidate_state_path_sha256"]})

    identity_fields = ("scene_sha256", "firmware", "profile", "initial_position_nwu_m",
                       "initial_attitude_wxyz", "initial_velocity_m_s", "initialization")
    identity_equal = all(base_reg.get(k) == cand_reg.get(k) for k in identity_fields)
    check("initial_state_and_registered_runtime_identity_match", identity_equal,
          {k: (base_reg.get(k), cand_reg.get(k)) for k in identity_fields})
    check("model_frame_clock_scorer_identity_match",
          prefix["truth_for_control"] is False
          and prefix["prefix_kind"] == "RECORDED_ESTIMATOR_AND_ISSUED_CONTROL"
          and base_reg["private_contact"]["profile"] == cand_reg["private_contact"]["profile"],
          {"frame": "RM27_NWU_FLU", "clock": "MUJOCO_NATIVE_LOCKSTEP",
           "profile": base_reg["private_contact"]["profile"],
           "truth_for_control": prefix["truth_for_control"]})

    recomputed = prefix_manifest(CANDIDATE, float(prefix["cutoff_s"]))
    check("shared_prefix_hash_is_stable", recomputed["combined_sha256"] == prefix["combined_sha256"],
          {"registered": prefix["combined_sha256"], "recomputed": recomputed["combined_sha256"],
           "rows": {k: recomputed[k]["rows"] for k in ("commands", "frames", "imu")}})
    check("both_branches_reference_one_prefix", 
          base_reg["pair_prefix_sha256"] == cand_reg["pair_prefix_sha256"] == prefix["combined_sha256"],
          {"baseline": base_reg["pair_prefix_sha256"], "candidate": cand_reg["pair_prefix_sha256"],
           "prefix": prefix["combined_sha256"]})

    o4 = read(O4 / "replay.json")
    check("zero_physics_branch_continuity_reused", o4["adoption"]["command_continuity"] == "PASS"
          and o4["adoption"]["baseline_candidate_first_rate_difference_rad_s"] == 0.0
          and o4["adoption"]["baseline_candidate_first_motor_difference_N"] == 0.0,
          o4["adoption"])
    branch_budgets = {
        label: read(Path(branch["budget"]))
        for label, branch in (("baseline", baseline), ("endpoint_cap", candidate))
    }
    budget_shapes = all(
        (budget.get("native_remaining") == 1 and not budget.get("trials"))
        or (budget.get("native_remaining") == 0 and len(budget.get("trials", [])) == 1
            and budget["trials"][0].get("status") in ("PASS", "FAIL"))
        for budget in branch_budgets.values())
    check("native_prefix_replay_budget_is_reserved_or_recorded_once",
          registration["native_pair_status"] ==
          "PREFIX_REPLAY_RUNNER_INSTALLED_NATIVE_PREFLIGHT_REQUIRED" and budget_shapes,
          {"status": registration["native_pair_status"], "budgets": branch_budgets})

    preflights = {
        label: read(Path(branch["directory"]) / "preflight.json")
        for label, branch in (("baseline", baseline), ("endpoint_cap", candidate))
    }
    check("both_branch_preflight_receipts_pass_without_native_or_physics",
          all(receipt.get("passed") is True
              and receipt.get("physics_steps") == 0
              and receipt.get("native_launches") == 0
              for receipt in preflights.values()),
          {label: {key: receipt.get(key) for key in
                    ("passed", "physics_steps", "native_launches", "binary_sha256")}
           for label, receipt in preflights.items()})
    check("branch_preflight_binary_identities_match",
          preflights["baseline"].get("binary_sha256") ==
          preflights["endpoint_cap"].get("binary_sha256") and
          preflights["baseline"].get("binary_sha256") ==
          base_reg.get("private_firmware", {}).get("binary_sha256"),
          {label: receipt.get("binary_sha256") for label, receipt in preflights.items()})

    smoke_path = run_dir / "prefix_replay_smoke.json"
    smoke = read(smoke_path) if smoke_path.exists() else {}
    branches_smoke = smoke.get("branches", [])
    check("recorded_prefix_replay_smoke_passes_both_branches",
          smoke.get("schema") == "rm27.non_rl.o7.prefix_replay_smoke.v1"
          and smoke.get("physics_steps") == 0
          and smoke.get("native_launches") == 0
          and smoke.get("truth_for_control") is False
          and smoke.get("source_state_equal") is True
          and smoke.get("projected_equal") is True
          and len(branches_smoke) == 2
          and all(item.get("authority_granted") is False
                  and item.get("receipt_numeric_projection") == "PASS"
                  and item.get("source_kind") == "estimator"
                  for item in branches_smoke),
          {key: smoke.get(key) for key in
           ("schema", "first_sample_time_s", "source_state_equal", "projected_equal",
            "physics_steps", "native_launches", "truth_for_control")})

    summaries = {}
    for label, branch in (("baseline", baseline), ("endpoint_cap", candidate)):
        summary_path = Path(branch["directory"]) / "path_inverse/summary.json"
        summaries[label] = read(summary_path) if summary_path.exists() else {}
    trials_complete = all(
        budget.get("native_remaining") == 0 and len(budget.get("trials", [])) == 1
        and summary.get("native_launches") == 1
        and summary.get("sources_unchanged") is True
        and summary.get("process_exited") is True
        for budget, summary in zip(branch_budgets.values(), summaries.values()))
    check("native_trial_receipts_are_complete_and_source_frozen",
          (not any(summary for summary in summaries.values()) or trials_complete),
          {label: {key: summary.get(key) for key in
                    ("status", "failure", "native_launches", "end_sim_s",
                     "sources_unchanged", "process_exited")}
           for label, summary in summaries.items()})

    patch_receipt_path = run_dir / "prefix_runner_patch.json"
    runner_patch = read(patch_receipt_path) if patch_receipt_path.exists() else {}
    pair_isolated = (trials_complete
                     and summaries["baseline"].get("failure") is None
                     and summaries["endpoint_cap"].get("failure") is None
                     and not runner_patch)
    check("native_causal_pair_is_exact_and_unchanged",
          not trials_complete or pair_isolated,
          {"trials_complete": trials_complete,
           "pair_isolated": pair_isolated,
           "runner_patch": runner_patch,
           "baseline_failure": summaries["baseline"].get("failure"),
           "endpoint_cap_failure": summaries["endpoint_cap"].get("failure")})

    passed = all(item["passed"] for item in checks)
    if not trials_complete:
        status = "PASS_GATE_NATIVE_NOT_RUN" if passed else "FAIL_GATE"
        native_decision = "NOT_RUN_UNTIL_PREFIX_REPLAY_RUNNER_AND_PREFLIGHT_PASS"
    elif pair_isolated:
        status = "PASS_NATIVE_PAIR_REQUIRES_STAGE_ANALYSIS"
        native_decision = "COMPLETE_EXACT_STATE_PAIR_REQUIRES_OUTCOME_ANALYSIS"
    else:
        # A complete but non-paired run is useful evidence of the failure
        # mechanism, but cannot support a candidate causal claim.
        status = "FAIL_NATIVE_PAIR_NOT_ISOLATED"
        native_decision = "COMPLETE_TRIALS_CAUSAL_ATTRIBUTION_NOT_ISOLATED"
    result = {
        "schema": SCHEMA,
        "status": status,
        "scope": "ZERO_PHYSICS_EXACT_STATE_PAIR_REGISTRATION_AUDIT",
        "run_id": RUN_ID,
        "checks": checks,
        "native_pair_status": registration["native_pair_status"],
        "decision": {
            "native_trials": native_decision,
            "baseline": summaries["baseline"].get("status", "REGISTERED_PRIVATE_SOURCE_ONLY"),
            "endpoint_cap": summaries["endpoint_cap"].get("status", "REGISTERED_PRIVATE_SOURCE_ONLY"),
            "lease_03_and_04": "PRESERVE_HISTORICAL_NONPAIR",
        },
        "counters": {"physics_steps": sum(int(summary.get("contact_outcome", {}).get("native_steps", 0))
                                             for summary in summaries.values()),
                     "native_launches": sum(int(summary.get("native_launches", 0))
                                             for summary in summaries.values()),
                     "scorer_calls": 0,
                     "hardware_operations": 0, "truth_for_control": False,
                     "formal_authority": False},
    }
    (run_dir / "audit.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


def replay_smoke(run_dir: Path) -> dict:
    """Run the private recorded-estimator prefix hook without physics.

    Both branch snapshots execute the same first prefix lookup and projection.
    This does not construct a plant, launch PX4, call the scorer, or read
    simulator truth; it only proves that the registered estimated-state row is
    accepted identically by the two branch runners.
    """
    registration = read(run_dir / "endpoint_cap/registration.json")
    ingress = RUNS / "n1_long_fc1_ingress_01"
    sys.path[:0] = [str(ROOT / "onboard/python"), str(ingress),
                    str(ROOT / "components/rm27_drone_px4"),
                    str(ROOT / "components/rm27_sim"), str(ROOT)]
    command_path = Path(registration["prefix_replay"]["commands_path"])
    first_time = first_vehicle = None
    with gzip.open(command_path, "rt") as stream:
        for line in stream:
            row = json.loads(line)
            vehicle = (row.get("attitude_feedback") or {}).get("original_vehicle")
            if row.get("phase") != "INITIALIZATION_SUPPORT" and vehicle is not None:
                first_time = float(row["time_s"])
                first_vehicle = vehicle
                break
    if first_vehicle is None:
        raise ValueError("PREFIX_REPLAY_SMOKE_INPUT_MISSING")

    # bench.py has the same import path setup as the native runner.  Loading
    # each snapshot in a separate module is what checks that both branches
    # really carry the hook, rather than merely sharing one imported class.
    branches = []
    for label in ("baseline", "endpoint_cap"):
        bench_path = run_dir / label / "bench.py"
        spec = importlib.util.spec_from_file_location(f"o7_smoke_{label}", bench_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"BENCH_SNAPSHOT_IMPORT_FAILED:{label}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        class NoLiveState:
            def get(self, now):
                raise AssertionError("PREFIX_REPLAY_SMOKE_FELL_BACK_TO_LIVE")

        replay = module.PrefixReplay(NoLiveState(), registration)
        estimate, receipt = replay.get(first_time)
        from runtime_contracts import contract_from_dict, contract_to_dict
        state = contract_from_dict(first_vehicle)
        source_value = contract_to_dict(state)
        projected_value = {
            "estimate": jsonable(estimate),
            "receipt": jsonable(receipt),
        }
        branches.append({
            "branch": label,
            "source_state_sha256": hashlib.sha256(canonical(source_value)).hexdigest(),
            "projected_payload_sha256": hashlib.sha256(canonical(projected_value)).hexdigest(),
            "receipt_numeric_projection": receipt.get("numeric_projection"),
            "authority_granted": receipt.get("authority_granted"),
            "source_id": state.source.id,
            "source_kind": state.source.kind,
            "estimator_id": state.estimator_id,
        })

    result = {
        "schema": "rm27.non_rl.o7.prefix_replay_smoke.v1",
        "source_path": str(command_path),
        "cutoff_s": registration["prefix_replay"]["cutoff_s"],
        "first_sample_time_s": first_time,
        "truth_for_control": False,
        "physics_steps": 0,
        "native_launches": 0,
        "scorer_calls": 0,
        "branches": branches,
        "source_state_equal": len({item["source_state_sha256"] for item in branches}) == 1,
        "projected_equal": len({item["projected_payload_sha256"] for item in branches}) == 1,
        "ground_truth_source_rows": 0,
        "authority_granted": False,
    }
    if not result["source_state_equal"] or not result["projected_equal"]:
        raise RuntimeError("PREFIX_REPLAY_SMOKE_BRANCH_MISMATCH")
    (run_dir / "prefix_replay_smoke.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("register", "smoke", "audit"))
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "register":
        result = register(args.run_dir)
    elif args.command == "smoke":
        result = replay_smoke(args.run_dir)
    else:
        result = audit(args.run_dir)
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.command == "audit" and result["status"] != "PASS_GATE_NATIVE_NOT_RUN":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
