"""Offline comparison of recorded PX4 estimates and the frozen Non-RL reference.

No link, simulated vehicle or control authority. Only recorded reference ticks
can enter the tracker. The original hardware-independent packet is a comparator.
"""
import argparse
import gzip
import json
from pathlib import Path
import time

import mission_log as log
from reference_tracking import SavedReferenceTracker, load_candidate, prepare_rate_adapter
from runtime_contracts import VehicleState, contract_from_dict


def identity(receipt):
    """A frozen archive may be mounted elsewhere. Preserve every digest and logical source."""
    if isinstance(receipt, dict):
        return {key: identity(value) for key, value in receipt.items()
                if key != "path" or "sha256" not in receipt}
    return receipt


def selected_state(row):
    """Preserve the selected sample, its clock proof and the original decision time."""
    state, obs = row["state"], row["reference_observation"]
    if (row["phase"] != "REFERENCE" or row["identity_status"] != "PASS"
            or state["mode"] != "OFFBOARD" or state["landed"] is not False
            or not all(state[k] is True for k in ("armed", "navigation_valid", "rc_ok", "system_ok"))
            or obs["rate_handover_status"] != "RELEASED" or obs["native_error"] is not None):
        raise ValueError("missing recorded authority, release or estimator health")
    vehicle = contract_from_dict(obs["native_selected_state"])
    if (type(vehicle) is not VehicleState or vehicle.source.kind != "estimator"
            or vehicle.stamp.timestamp_ns != obs["native_selected_timestamp_ns"]):
        raise ValueError("invalid selected state or acquisition time")
    return vehicle, contract_from_dict(obs["decision_stamp"]), tuple(obs["native_age_bounds_s"])


def compare_reference(rows, summary, tracker, adapter, out):
    """Compare all decisions and FLU to FRD conversions without dispatch."""
    ref = summary["reference"]
    start, end = ref["route_started_monotonic_s"], ref["route_finished_monotonic_s"]
    period = tracker.receipt["control_dt_s"]
    if (tracker.receipt != ref["registration"] or start != tracker.start_host_s
            or not tracker.candidate.duration_s <= end - start < tracker.candidate.duration_s + 2*period):
        raise ValueError("reference registration or duration mismatch")
    previous, count, max_age, worst_ns = None, 0, 0., 0
    closed = False
    for row in rows:
        if row["phase"] != "REFERENCE":
            if previous is not None and not closed:
                if row["phase"] != "SETTLE" or row["evaluated_monotonic_s"] != end:
                    raise ValueError("reference did not reach the recorded settling boundary")
                closed = True
            continue
        now = row["evaluated_monotonic_s"]
        if closed or (previous is None and now != start) or (
                previous is not None and not 0 < now - previous < 2 * period):
            raise ValueError("discontinuous reference decisions")
        vehicle, stamp, bounds = selected_state(row)
        before = time.perf_counter_ns()
        action = tracker.command(vehicle, now, decision_stamp=stamp, native_age_bounds_s=bounds)
        packet = adapter.packet(action, vehicle.stamp.timestamp_ns / 1e9)
        elapsed_ns = time.perf_counter_ns() - before
        expected = [{"kind": "body_rates", "issued_s": now, "expires_s": now + 2 * period, "packet": packet}]
        if tracker.last_diagnostic != row["reference_observation"]["tracking"] or expected != row["actions"]:
            raise ValueError(f"tracking diagnostic or packet mismatch at decision {count + 1}")
        previous, count = now, count + 1
        worst_ns, max_age = max(worst_ns, elapsed_ns), max(max_age, bounds[1])
        record = dict(t=now-start, phase="SHADOW", output_sent=False, calculation_ns=elapsed_ns,
                      input=vehicle.source.id, epoch=vehicle.source.epoch, stamp_ns=vehicle.stamp.timestamp_ns,
                      decision_ns=stamp.timestamp_ns, age_bounds_s=bounds, pos_ned=vehicle.position_m,
                      target_ned=tracker.last_diagnostic["reference_ned_m"],
                      rates_flu_rad_s=action.body_rates_flu_rad_s.tolist(), collective_N=action.collective_force_N)
        out.write(json.dumps(record, allow_nan=False) + "\n")
    if (not closed or count != ref["body_rate_commands"] or not 0 < end - previous < 2 * period):
        raise ValueError("incomplete shadow recording")
    return dict(compared_decisions=count, max_age_s=max_age, max_compute_ms=worst_ns/1e6)


def run(recording, output, candidate_dir=None):
    from rm27_px4_sitl import control

    trace = recording/"trace.jsonl.gz"
    if not trace.is_file():
        trace = recording/"trace.jsonl"
    meta = recording/"summary.json"
    inputs = {p.name: log.sha256(p) for p in (trace, meta)}
    summary = json.loads(meta.read_text())
    ref = summary["reference"]
    config = dict(recording=str(recording.resolve()), inputs=inputs, reference=ref,
                  execution_enabled=False)
    log.save_inputs(output, config, __file__, "runtime_contracts.py", "reference_tracking.py", control.__file__)
    result = dict(verification="recorded-input Non-RL shadow", passed=False, output_sent=False,
                  hardware_execution=False, original_run_passed=summary["passed"])
    try:
        candidate = load_candidate(candidate_dir) if candidate_dir else load_candidate()
        reg, spec = ref["registration"], ref["rate_adapter"]
        if (identity(candidate.receipt) != identity(ref["candidate"])
                or log.sha256(control.__file__) != ref["px4_control_source"]["sha256"]
                or ref["sources_unchanged"] is not True or summary["sources_unchanged"] is not True):
            raise ValueError("incompatible reference or adapter source")
        prepared = prepare_rate_adapter(candidate, profile=spec["profile"], expected_model_sha256=spec["model_sha256"])
        if spec["model_identity"] != json.loads(prepared.identity_json):
            raise ValueError("incompatible rate adapter model identity")
        tracker = SavedReferenceTracker(candidate, hover_goal_ned_m=reg["hover_goal_ned_m"],
            initial_yaw_rad=reg["initial_yaw_rad"], start_host_s=reg["start_host_s"],
            rate_hz=50., prepared_adapter=prepared)
        adapter = control.PX4Adapter(control.ForceMapping(candidate.maximum_collective_N),
                                     target_system=summary["config"]["link"]["system"])
        reader = gzip.open if trace.suffix == ".gz" else open
        with reader(trace, "rt") as source, (output/"trace.jsonl").open("x") as out:
            result.update(compare_reference(map(json.loads, source), summary, tracker, adapter, out))
        if inputs != {p.name: log.sha256(p) for p in (trace, meta)}:
            raise ValueError("shadow inputs changed during replay")
        result["passed"] = True
    except (ValueError, KeyError, TypeError, OSError, EOFError, ImportError) as error:
        result["reason"] = str(error)
    log.finish(output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate-dir", type=Path)
    args = parser.parse_args()
    try:
        summary = run(args.recording, args.output, args.candidate_dir)
    except (OSError, ImportError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"shadow input unavailable: {error}\n")
    print(json.dumps(summary))
    return int(not summary["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
