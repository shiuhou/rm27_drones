"""Offline audit of saved M20 sensor/command attribution. Never infers contact success."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from rm27_exchange.validation import loads_json


def ns(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("invalid timestamp")
    return round(value * 1e9)


def require(valid, field):
    if not valid:
        raise ValueError("inconsistent M20 evidence: " + field)


def verify_cycle_link(decisions, observations, first, second):
    """Check continuity only. Does not classify contact, recovery, or mission success.

    Pass the release-to-exit slice. Event ticks refer to closed IMU windows.
    The cycle annotations and exposure must carry their originating run ID.
    A held camera observation is not evidence of reacquisition. A new plate
    exposure after hold can be used even when the plate never left view.
    """
    keys = ("cycle_id", "event_id")
    require(all(isinstance(c.get(k), str) and c[k].strip() for c in (first, second) for k in keys)
            and all(first[k] != second[k] for k in keys), "distinct cycles and events")
    a, b, entry, c, d = (first["event_tick"], first["hold_end_tick"], second["entry_tick"],
                         second["event_tick"], second["hold_end_tick"])
    require(all(type(x) is int for x in (a, b, entry, c, d)) and 0 <= a < b < entry < c < d,
            "cycle order")
    require(bool(decisions), "missing decision history")
    origin = decisions[0]
    run = origin["run_id"]
    require(isinstance(run, str) and bool(run.strip()) and run == first["run_id"] == second["run_id"],
            "different flights")
    start = ns(origin["time_s"])
    previous = -1
    require(len(decisions) > d and origin.get("released") is True, "missing release or tail")
    for i, row in enumerate(decisions):
        v = row["source"]
        stamp, source = v["stamp"], v["source"]
        require(row["run_id"] == run and type(row["control_tick"]) is int and row["control_tick"] == i
                and ns(row["time_s"]) == start + i * 4_000_000 == stamp["timestamp_ns"]
                and stamp["clock_epoch"] == run and stamp["clock_domain"] == "px4_boot"
                and source["id"] == run + ":sensor-fusion"
                and type(source["epoch"]) is int and source["epoch"] == 0
                and type(source["sequence"]) is int and source["sequence"] > previous
                and source["kind"] == "estimator" and v["validity"] == "VALID"
                and row.get("armed") is True and row.get("mode") == "OFFBOARD"
                and row["owner"] == "SensorPathController" and (not i or not row.get("released"))
                and row["terminal"] is (i == len(decisions)-1) and row.get("exception") is None
                and row.get("exit_status") != "FAIL",
                "broken flight history")
        previous = source["sequence"]

    def event_bounds(at):
        event = decisions[at]["event"]
        require(event is not None and event.get("integral_valid") is True
                and event.get("classification") == "CONTACT_CONSISTENT_IMU_EVENT"
                and start <= ns(event["first_window_start_s"]) < ns(event["last_residual_s"])
                <= ns(event.get("closed_s")) <= ns(decisions[at]["time_s"]), "event evidence")
        return ns(event["first_window_start_s"]), ns(event["closed_s"])

    _, end = event_bounds(a)
    following, _ = event_bounds(c)
    hold = ns(decisions[b]["time_s"])
    entering = ns(decisions[entry]["time_s"])
    exposure = ns(decisions[entry]["measurements"]["plate_observation_s"])
    frames = [r for r in observations if ns(r["exposure_s"]) == exposure]
    require(end < hold < exposure <= entering < following and len(frames) == 1
            and frames[0].get("run_id") == run and entering - exposure <= 500_000_000
            and frames[0]["plate_observation"]["valid"] is True
            and ns(frames[0]["plate_observation"]["exposure_s"]) == exposure
            and exposure <= ns(frames[0]["delivered_s"]) <= entering, "fresh second observation")
    return {"scope": "recorded continuity only", "run_id": run, "second_exposure_ns": exposure,
            "physical_outcome": "UNKNOWN"}


def verify_tick(state, command, cameras, run_id):
    """Reconcile control-time estimates with camera delivery and sensor-state records."""
    now = ns(state["time_s"])
    feedback = command["feedback"]
    vehicle = feedback["original_vehicle"]
    stamp = vehicle["stamp"]
    require(now == ns(command["time_s"]) == ns(feedback["source_time_s"]) == stamp["timestamp_ns"],
            "decision clock")
    require(vehicle["source"]["id"] == run_id + ":sensor-fusion" and vehicle["source"]["epoch"] == 0
            and stamp["clock_domain"] == "px4_boot" and stamp["clock_epoch"] == run_id
            and stamp["semantic"] == "SENSOR_PROPAGATED_CONTROL_TICK"
            and vehicle["validity"] == "VALID" and vehicle["frame"] == "local_ned"
            and vehicle["angular_velocity_frame"] == "body_frd", "source identity")
    flip = np.diag([1, -1, -1])
    for name, key in (("position", "position_m"), ("velocity", "linear_velocity_m_s"),
                      ("body_rates", "angular_velocity_rad_s")):
        require(np.array_equal(flip @ vehicle[key], state[name]) and np.isfinite(state[name]).all(), name)
    quaternion = np.asarray(vehicle["orientation_wxyz"])
    require(abs(np.linalg.norm(quaternion) - 1) < 1e-9, "quaternion")
    rotation = Rotation.from_quat(quaternion[[1, 2, 3, 0]]).as_matrix()
    require(np.allclose(flip @ rotation @ flip, state["attitude"], rtol=0, atol=1e-9), "attitude")
    times = state["informative_times"]
    require(feedback.get("informative_measurement_times") in (None, times), "conflicting source times")
    camera = ns(times["vio_exposure_s"])
    plate = ns(times["plate_observation_s"])
    for stamp_ns in (camera, plate):
        require(stamp_ns in cameras and stamp_ns <= ns(cameras[stamp_ns]["delivered_s"]) <= now,
                "exposure/delivery")
    require(plate <= camera and cameras[plate]["plate_observation"]["valid"] is True, "plate anchor")
    active = times["vio_active"]
    require(type(active) is bool and times["mode"] == ("VIO_PLATE_FLOW" if active else "PLATE_FLOW_BOOTSTRAP"),
            "sensor mode")
    if active:
        require(cameras[camera]["initialized"] is True
                and ns(times["visual_update_s"]) <= camera
                and ns(times["visual_update_s"]) == ns(cameras[camera]["last_visual_update_s"]),
                "VIO progress")
    # Existing SensorFusion.get bounds, expressed in integer ns.
    ages = {}
    for field, bound in (("vio_exposure_s", 100), ("plate_observation_s", 500),
                         ("visual_update_s", 200), ("attitude_s", 100)):
        age = now - ns(times[field])
        require(0 <= age <= bound * 1_000_000, field)
        ages[field] = age / 1e6
    if times["flow_s"] is not None:
        end = ns(times["flow_s"])
        require(ns(times["flow_window_start_s"]) < end <= now and now - end <= 40_000_000,
                "flow window")
        ages["flow_s"] = (now - end) / 1e6
    else:
        require(times["flow_window_start_s"] is None, "missing flow")
    return ages


def _same_tick_estimates(sample, feedback, index):
    # AcquiredSensors.get assigns a new sequence to every read. Each flight
    # starts with origin and release, then reads once for evidence and once
    # for the controller. Those are two reads of the same estimate.
    source, other = sample.get("source", {}), feedback.get("source", {})
    a, b = source.get("sequence"), other.get("sequence")
    return (type(a) is int and type(b) is int and a == 3 + 2*index and b == a + 1
            and dict(sample, source=dict(source, sequence=b)) == feedback)


def verify_recording(rows, run_id, result, commands, states):
    """Validate the private recorder's release-to-exit slice, including failed calls.

    A missing send result means the caller stopped before recording a return.
    It never proves that the receiver did or did not apply a command.
    """
    require(rows and len(states) == len(commands), "empty recording or mismatched streams")
    require([i for i, r in enumerate(rows) if r.get("released") is True] == [0], "release")
    start = ns(result["released_s"])
    last = rows[-1]
    require(last.get("exit_status") == result["status"] and
            ns(last["time_s"]) == ns(result["last_sim_s"]), "exit mismatch")
    failure = result["status"] == "FAIL"
    if failure:
        require(bool(result["reason"]) and last.get("exception") == result["reason"], "exception")
    else:
        require(result["status"] == "SENSOR_INFERRED_COMPLETE" and last.get("stable") is True
                and ns(result["stable_end_s"]) == ns(last["time_s"]), "workflow result")
        first = len(rows) - 1
        while first and rows[first - 1].get("stable") is True:
            first -= 1
        since = ns(rows[first]["time_s"])
        require(since == ns(result["stable_since_s"]) and ns(last["time_s"]) - since >= 2_000_000_000,
                "continuous estimated recovery window")
    require(len(rows) == len(commands) or (failure and len(rows) == len(commands) + 1),
            "recording length")
    for i, row in enumerate(rows):
        final = i == len(rows) - 1
        t = start + 4_000_000 * i
        require(row["run_id"] == run_id and ns(row["time_s"]) == t and row["terminal"] is final
                and (not row.get("exception") or (final and failure)), "broken recording")
        if i == len(commands):
            # The command may have been computed, but the last tick has no paired stream row.
            break
        state, command = states[i], commands[i]
        feedback = command["feedback"]
        require(ns(command["time_s"]) == ns(state["time_s"]) == t and row["control_tick"] == i
                and row["owner"] == "SensorPathController" and row.get("armed") is True
                and row["mode"] == "OFFBOARD"
                and _same_tick_estimates(row["source"], feedback["original_vehicle"], i)
                and row["measurements"] == state["informative_times"] == feedback["informative_measurement_times"],
                "decision input")
        require(row["dispatch_due"] is (i % 5 == 0) and row["send_returned"] is row["dispatch_due"]
                and row["held_rates"] == command["body_rates_flu"]
                and row["held_collective_N"] == command["collective_N"]
                and row["computed_collective_N"] == command["computed_collective_N"]
                and row["motor_targets_N"] == command["motor_targets_N"]
                and row["stable"] is state["stable"], "decision output")
        if row["dispatch_due"]:
            require(row["computed_rates"] == row["held_rates"]
                    and row["computed_collective_N"] == row["held_collective_N"], "dispatch")
        else:
            require(all(row[k] == rows[i-1][k] for k in ("held_rates", "held_collective_N")), "hold")
    return dict(terminal_recorded=True, terminal_source_present=bool(last.get("source")),
                terminal_paired=len(rows) == len(commands),
                paired_commands=len(commands), terminal_computed="computed_rates" in last,
                terminal_send_returned=last["send_returned"], receiver_evidence="UNKNOWN",
                workflow=result["status"], physical_contact="UNKNOWN", full_task="NOT_ASSESSED")


def audit(directory):
    directory = Path(directory)
    hashes = {}

    def load(name):
        raw = (directory / name).read_bytes()
        hashes[name] = hashlib.sha256(raw).hexdigest()
        return ([loads_json(r) for r in raw.splitlines()] if name.endswith(".jsonl") else loads_json(raw))

    result = load("result.json")
    require(all(result[k] is False for k in ("truth_for_control", "truth_for_scoring",
                                             "external_odometry", "formal_authority")), "declared scope")
    vio, plates = load("vio.jsonl"), load("plate.jsonl")
    cameras = {}
    for frame, observation in zip(vio, plates, strict=True):
        stamp = ns(frame["exposure_s"])
        require(frame["plate_observation"] == observation and ns(observation["exposure_s"]) == stamp
                and (not cameras or stamp > previous), "camera order or paired plate")
        cameras[stamp] = frame
        previous = stamp
    imu = load("imu.jsonl")
    imu_ticks = {r["timestamp_us"] * 1000 for r in imu}
    require(len(imu_ticks) == len(imu) and all(a["timestamp_us"] < b["timestamp_us"]
            for a, b in zip(imu, imu[1:])), "IMU order")
    states, commands = load("sensor_state.jsonl"), load("commands.jsonl")
    require(bool(states), "empty episode")
    release = ns(result["released_s"])
    event = result.get("first_contact_evidence")
    event_ns = ns(event["time_s"]) if event else None
    counts, maxima = Counter(), {}
    previous_sequence = -1
    last_flow_use = None
    at_event = None
    for index, (state, command) in enumerate(zip(states, commands, strict=True)):
        now = ns(state["time_s"])
        require(now == release + index * 4_000_000 and now in imu_ticks, "tick grid or IMU")
        ages = verify_tick(state, command, cameras, directory.name)
        if index % 5:
            require(all(command[k] == commands[index - 1][k] for k in ("collective_N", "body_rates_flu")),
                    "held setpoint")
        feedback = command["feedback"]
        sequence = feedback["original_vehicle"]["source"]["sequence"]
        require(type(sequence) is int and sequence > previous_sequence, "source sequence")
        previous_sequence = sequence
        counts["feedback_missing_measurement_times"] += feedback.get("informative_measurement_times") is None
        times = state["informative_times"]
        counts["vio_active" if times["vio_active"] else "bootstrap"] += 1
        counts["same_exposure_reanchor"] += (times["vio_active"] and
            ns(times["vio_exposure_s"]) == ns(times["plate_observation_s"]))
        for key, age in ages.items():
            maxima[key] = max(maxima.get(key, 0), age)
        if "flow_s" in ages:
            counts["flow_used"] += 1
            last_flow_use = now
        if now == event_ns:
            at_event = dict(time_s=now/1e9, ages_ms=ages, flow_used="flow_s" in ages,
                            since_flow_use_ms=None if last_flow_use is None else (now-last_flow_use)/1e6)
    require(event is None or at_event is not None, "event not supported by state")
    require(ns(result["last_sim_s"]) >= now, "exit before last command")
    recording = dict(terminal_recorded=False, full_task="NOT_ASSESSED")
    if (directory / "decision_ticks.jsonl").is_file():
        rows = load("decision_ticks.jsonl")
        released = [i for i, r in enumerate(rows) if r.get("released") is True]
        require(len(released) == 1, "ambiguous release")
        recording = verify_recording(rows[released[0]:], directory.name, result, commands, states)
    return dict(run=directory.name, rows=len(states), **counts, maximum_age_ms=maxima, detection=at_event,
                recording=recording,
                exit_after_last_row_ms=(ns(result["last_sim_s"]) - now) / 1e6, reported_status=result["status"],
                scope="recorded estimate equality and sensor timestamps only", raw_flow_reconstruction="UNKNOWN",
                transport_delivery="UNKNOWN", physical_contact="UNKNOWN", inputs_sha256=hashes,
                reader_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    for run in parser.parse_args().runs:
        print(json.dumps(audit(run), allow_nan=False))
