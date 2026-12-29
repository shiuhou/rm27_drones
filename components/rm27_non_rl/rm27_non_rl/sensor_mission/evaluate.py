"""Score only an exited, sealed simulation. No stepping or control connection."""

import json
from pathlib import Path
from types import SimpleNamespace
import sys

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from rm27_sim.simulation.asm2 import ContactScorer
from rm27_non_rl.sensor_mission.assets import read, sha, workspace_root


def require(value, reason):
    if not value:
        raise ValueError(reason)


def groups(mask):
    """Half-open interval runs; a missing sample breaks a hold."""
    changes = np.diff(np.r_[0, np.asarray(mask, dtype=int), 0])
    return zip(np.flatnonzero(changes == 1), np.flatnonzero(changes == -1))


def first_hold(mask, times, duration):
    for i, j in groups(mask):
        if times[j] - times[i] >= duration - 1e-9:
            return [float(times[i]), float(times[i] + duration)]
    return None


def verify_setpoints(flight):
    """Receipt of dispatched setpoints only. Never infer motor force from receipt."""
    from pyulog import ULog

    (log,) = (flight / "px4/log").glob("*/*.ulg")
    stream = ULog(str(log), message_name_filter_list=["vehicle_rates_setpoint"])
    data = stream.get_dataset("vehicle_rates_setpoint").data
    scale = sum(json.loads((flight / "model.json").read_text())["rotor_max_N"])
    sent = confirmed = ambiguous = 0
    stamps = data["timestamp"]
    observed = np.column_stack([data[k] for k in ("roll", "pitch", "yaw", "thrust_body[2]")])
    with (flight / "commands.jsonl").open() as records:
        for i, line in enumerate(records):
            if i % 5:
                continue
            r = json.loads(line)
            stamp = round(r["time_s"] * 1e6)
            rates = r["body_rates_flu"]
            expected = np.array([rates[0], -rates[1], -rates[2], -r["collective_N"] / scale], np.float32)
            start, end = np.searchsorted(stamps, (stamp, stamp + 20000))
            matches = int(np.all(observed[start:end] == expected, axis=1).sum())
            sent += 1
            confirmed += matches == 1
            ambiguous += matches > 1
    return dict(
        sent=sent,
        matched=confirmed,
        ambiguous=ambiguous,
        ulog_dropouts=len(stream.dropouts),
        complete=sent > 0 and confirmed == sent and not stream.dropouts,
    )


def validate_trace(rows, run_id, status, times, commands):
    """The failed decision belongs to the record even when there was no send."""
    require(len(rows) > 0 and rows[-1]["terminal"] and rows[-1]["exit_status"] == status, "MISSING_TERMINAL")
    require(abs(rows[-1]["time_s"] - times[-1]) < 1e-8, "INCOMPLETE_END")
    released = []
    previous = None
    for seq, row in enumerate(rows, 1):
        require(
            row["run_id"] == run_id and row["sequence"] == seq and row["terminal"] == (seq == len(rows)),
            "DECISION_IDENTITY",
        )
        stamp = row["time_s"]
        require(previous is None or abs(stamp - previous - 0.004) < 1e-8, "DECISION_GAP")
        previous = stamp
        if stamp >= times[0] - 1e-8:
            released.append(row)
    require(released and released[0].get("released") is True, "MISSING_RELEASE")
    require(
        len(released) == len(commands) or (status == "FAIL" and len(released) == len(commands) + 1),
        "COMMAND_COUNT",
    )
    for i, (row, cmd) in enumerate(zip(released, commands)):
        require(
            row["control_tick"] == i
            and abs(row["time_s"] - cmd["time_s"]) < 1e-8
            and row["send_returned"] is (i % 5 == 0)
            and row["dispatch_due"] is (i % 5 == 0)
            and row["held_rates"] == cmd["body_rates_flu"]
            and row["held_collective_N"] == cmd["collective_N"]
            and row["motor_targets_N"] == cmd["motor_targets_N"],
            "DISPATCH_MISMATCH",
        )
    return len(released)


def final_hold(mask, times, duration):
    """A previously good window cannot cover a later excursion at shutdown."""
    if not len(mask) or not mask[-1]:
        return None
    start = list(groups(mask))[-1][0]
    if times[-1] - times[start] >= duration - 1e-9:
        return [float(times[start]), float(times[-1])]
    return None


def continuation_evidence(events, plan, settings, times, position):
    """Cross-check adoption and measured travel independently of the final hold."""
    attempts = [e for e in events if e["kind"] == "PRIVATE_CONTINUATION_ADOPT"]
    require(
        len(attempts) == 1
        and attempts[0]["passed"] is True
        and attempts[0]["plan"] == plan
        and abs(attempts[0]["time_s"] - plan["apply_s"]) <= 1e-9
        and plan["displacement_m"] == settings["displacement_m"]
        and plan["apply_s"] <= plan["departure_s"] < plan["motion_end_s"]
        and abs(plan["motion_end_s"] - plan["departure_s"] - settings["duration_s"]) < 1e-9,
        "CONTINUATION_ADOPTION_MISMATCH",
    )
    err = np.linalg.norm(position - np.asarray(plan["goal_world_m"]), axis=1)
    first, last = np.searchsorted(times, [plan["departure_s"] - 1e-9, plan["motion_end_s"] - 1e-9])
    travel = None if last >= len(times) else (position[last] - position[first]).tolist()
    reached = bool(travel is not None and np.any(err[last:] <= settings["target_tolerance_m"]))
    return err, travel, reached


def evaluate(directory):
    root = workspace_root()
    flight = directory / "flight"
    reg = read(directory / "registration.json")
    result = read(flight / "result.json")
    require(
        result["registration_sha256"] == sha(directory / "registration.json")
        and result["run_id"] == reg["run_id"],
        "MISMATCHED_FLIGHT",
    )
    require(
        result["model_at_exit"] == result["model_at_load"]
        and result["model_at_load"]["effective_mjb_sha256"] == reg["scene_sha256"],
        "MODEL_CHANGED",
    )
    store = flight / "physics"
    seal = read(store / "seal.json")
    if "physics_seal_sha256" in result:
        require(sha(store / "seal.json") == result["physics_seal_sha256"], "CHANGED_SEAL")
        for path, digest in result["evidence"].items():
            require(sha(flight / path) == digest, "CHANGED_TRACE")
    for name in ("intervals.npz", "contacts.jsonl"):
        require(sha(store / name) == seal["hashes"][name], "INVALID_SEAL")
    require(seal["count"] > 0, "NO_RELEASED_INTERVALS")
    with np.load(store / "intervals.npz", allow_pickle=False) as f:
        states, kinematics, motors, counts, warnings = (
            f[k] for k in ["inputs", "kinematics", "motors", "counts", "warnings"]
        )
    require(
        all(len(array) == seal["count"] for array in [states, kinematics, motors, counts, warnings]),
        "TRUNCATED_INTERVALS",
    )
    require(
        np.isfinite(states).all() and np.isfinite(kinematics).all() and np.isfinite(motors).all(), "NONFINITE"
    )
    snap = directory / "source"
    require(sha(snap / "hashes.json") == reg["snapshot_digest"], "SOURCE_MANIFEST_CHANGED")
    pins = read(snap / "hashes.json")

    def pinned(path):
        rel = path.relative_to(root)
        require(sha(snap / rel) == pins[str(rel)], "SOURCE_CHANGED")
        return snap / rel

    cfg = pinned(root / reg["source"] / "config.json")
    cfg = read(cfg)
    cfg["contact_outcome_profile"] = "rm27.contact_outcome.v1"
    mapping = read(pinned(Path(reg["target_mapping_path"])))
    aircraft = root / "components/rm27_sim" / cfg["aircraft"]
    metadata_pinned = str(aircraft.relative_to(root)) in pins
    if metadata_pinned:
        metadata = read(pinned(aircraft.parent / read(pinned(aircraft))["plant_metadata"]))
    else:
        metadata = read(aircraft.parent / read(aircraft)["plant_metadata"])
    scene = pinned(root / reg["source"] / "scene.mjb")
    require(sha(scene) == reg["scene_sha256"], "MODEL_SOURCE_CHANGED")
    model = mujoco.MjModel.from_binary_path(str(scene))
    scorer = ContactScorer(SimpleNamespace(model=model, body=seal["body"]), mapping, metadata, cfg)
    dt = model.opt.timestep
    data = mujoco.MjData(model)
    mujoco.mj_setState(model, data, states[0], seal["mask"])
    q, v = seal["qadr"], seal["dadr"]
    points = np.vstack([np.r_[data.time, data.qpos[q : q + 7], data.qvel[v : v + 6]], kinematics])
    times = points[:, 0]
    require(
        abs(times[0] - result["released_s"]) < 1e-8
        and abs(times[-1] - result["last_sim_s"]) < 1e-8
        and np.allclose(np.diff(times), dt, atol=1e-10, rtol=0),
        "PHYSICS_CLOCK_GAP",
    )
    commands = [json.loads(line) for line in (flight / "commands.jsonl").read_text().splitlines()]
    decisions = [json.loads(line) for line in (flight / "decision_ticks.jsonl").read_text().splitlines()]
    ticks = validate_trace(
        decisions,
        reg["run_id"],
        result["status"],
        times,
        commands,
    )
    try:
        transport = verify_setpoints(flight)
    except (OSError, KeyError, ValueError, IndexError, ImportError) as e:
        transport = dict(complete=False, status="UNKNOWN", reason=str(e))
    sent = np.array([r["time_s"] for r in commands])
    require(len(sent) > 0 and np.allclose(np.diff(sent), 0.004, atol=1e-9, rtol=0), "INCOMPLETE_DECISIONS")
    sample = np.array([r["feedback"]["source_time_s"] for r in commands])
    indices = np.searchsorted(sent, times[:-1] + 1e-9, side="right") - 1
    fresh = (indices >= 0) & (times[1:] <= sample[indices] + reg["path"]["maximum_sample_age_s"] + 1e-9)
    raw_contacts = [json.loads(line) for line in (store / "contacts.jsonl").read_text().splitlines()]
    require([i for i, _ in raw_contacts] == np.flatnonzero(counts).tolist(), "CONTACT_STREAM_GAP")
    events = read(flight / "planner_events.json")

    def score(begin, end, log, details, planner):
        # Reuse the same L1 scorer. Every native interval belongs to exactly
        # one window. Never rebase the flight envelope or the actuator clock.
        return _score_window(
            reg, cfg, scorer, model, data, seal, metadata_pinned, points[0, 1:4],
            points[begin:end + 1], states[begin:end], motors[begin:end],
            warnings[begin:end], counts[begin:end], fresh[begin:end],
            [(i - begin, raw) for i, raw in raw_contacts if begin <= i < end],
            details, planner, log, transport, ticks,
        )

    if "private_repeat" not in reg:
        return score(0, len(states), decisions, result, events)
    from .reentry import POLICY

    require(reg["private_repeat"] == POLICY, "UNKNOWN_REPEAT_PROFILE")
    split = repeat_boundary(events, decisions, times)
    if split is None:
        require(result["status"] != "SENSOR_INFERRED_COMPLETE", "MISSING_SECOND_CYCLE")
        return dict(run_id=reg["run_id"], L2="FAIL", second="NOT_REACHED",
                    first=score(0, len(states), decisions, result, events), transport=transport)
    index, event, hold = split
    stamp = event["time_s"]
    first = score(
        0, index, [r for r in decisions if r["time_s"] < stamp],
        dict(result, continuation=hold["continuation"], status="SENSOR_INFERRED_COMPLETE", reason=None),
        [e for e in events if e["time_s"] < stamp],
    )
    second = score(
        index, len(states), [r for r in decisions if r["time_s"] >= stamp], result,
        [e for e in events if e["time_s"] >= stamp],
    )
    passed = first["L1"] == second["L1"] == "PASS"
    return dict(
        run_id=reg["run_id"], first=first, second=second, boundary_s=stamp,
        first_hold_detected_s=hold["time_s"], transport=transport,
        native_intervals=len(states), L2="PASS" if passed else "FAIL",
    )


def repeat_boundary(events, decisions, times):
    """Bind the second parent, new sensor support and dispatch to one unbroken trace."""
    from .reentry import WAIT_S, supported_after

    starts = [e for e in events if e["kind"] == "PRIVATE_REENTRY"]
    holds = [e for e in events if e["kind"] == "PRIVATE_FIRST_HOLD"]
    markers = [r for r in decisions if r.get("cycle_handoff")]
    require(len(starts) == len(markers) <= 1 and len(holds) <= 1, "REENTRY_COUNT")
    if not starts:
        return None
    require(len(holds) == 1, "MISSING_FIRST_HOLD")
    event, row, hold = starts[0], markers[0], holds[0]
    stamp = event["time_s"]
    index = int(np.searchsorted(times, stamp - 1e-9))
    require(0 < index < len(times) - 1 and abs(times[index] - stamp) < 1e-8, "REENTRY_CLOCK")
    prior = [r for r in decisions if hold["time_s"] <= r["time_s"] < stamp]
    info = row["measurements"]
    require(
        event["passed"] and hold["passed"] and hold["time_s"] == event["previous_hold_s"] == row["previous_hold_s"]
        and 0 < stamp - hold["time_s"] <= WAIT_S + 1e-9
        and prior and prior[0]["time_s"] == hold["time_s"] and all(r["stable"] is True for r in prior)
        and row["time_s"] == stamp and row["send_returned"] is True
        and row["control_tick"] == event["control_tick"] and row["control_tick"] % 5 == 0
        and row["terminal_adopted_before"] and not row["terminal_adopted_after"]
        and abs(stamp - event["last_send_s"] - 0.020) < 1e-8
        and abs(stamp - event["motor_endpoint_s"] - 0.004) < 1e-8
        and np.all(np.abs(event["command_delta_rad_s_N"]) <= 1e-5)
        and event["terminal_source"]["informative_times"] == info
        and supported_after(hold["time_s"], stamp, info),
        "REENTRY_SUPPORT",
    )
    plans = [e for e in events if e["kind"] == "PRIVATE_TERMINAL_PLAN" and e["time_s"] >= stamp]
    if plans:
        require(len(plans) == 1 and plans[0]["time_s"] > stamp, "SECOND_QUERY_CLOCK")
    adopted = [e for e in events if e["kind"] == "PRIVATE_TERMINAL_ADOPT"
               and e["passed"] and e["time_s"] >= stamp]
    if adopted:
        require(
            len(adopted) == len(plans) == 1 and plans[0]["private_execution_eligible"]
            and not plans[0]["result"]["future_measurements_used"]
            and abs(adopted[0]["time_s"] - plans[0]["apply_s"]) < 1e-8
            and adopted[0]["reference"] == plans[0]["result"]["reference"]
            and adopted[0]["model_steps_before"] > event["history_steps"],
            "SECOND_ADOPTION_MISMATCH",
        )
    return index, event, hold


def _score_window(
    reg, cfg, scorer, model, data, seal, metadata_pinned, origin, points, states, motors,
    warnings, counts, fresh, raw_contacts, result, events, decisions, transport, ticks,
):
    times, dt = points[:, 0], model.opt.timestep
    p = points[:, 1:4]
    vel = points[:, 8:11]
    omega = points[:, 11:14]
    rot = Rotation.from_quat(points[:, 4:8], scalar_first=True).as_matrix()
    speed = np.linalg.norm(vel, axis=1)
    rate = np.linalg.norm(omega, axis=1)
    tilt = np.degrees(np.arccos(np.clip(rot[:, 2, 2], -1, 1)))
    plane = (p - scorer.center) @ scorer.normal - scorer.pad_height
    first = None
    forbidden = None
    active = np.zeros(len(states), bool)
    contacts = []
    vector_impulse = np.zeros(3)
    expected = iter(np.flatnonzero(counts))
    from rm27_non_rl.sensor_mission.native_record import solver_contacts

    for i, raw in raw_contacts:
        require(i == next(expected, None) and counts[i] == len(raw), "CONTACT_STREAM_GAP")
        # Reconstruct the solver query at the pre-interval state, without integrating.
        mujoco.mj_setState(model, data, states[i], seal["mask"])
        data.ctrl[seal["rotors"]] = motors[i, :4]
        mujoco.mj_forward(model, data)
        actual = solver_contacts(model, data)
        require(
            len(actual) == len(raw) and np.allclose(raw, actual, rtol=1e-9, atol=1e-9),
            "CONTACT_RECONSTRUCTION_MISMATCH",
        )
        before = SimpleNamespace(
            timestamp=times[i], position=p[i], rotation=rot[i], velocity=vel[i], omega_body=omega[i]
        )
        data.time = times[i + 1]
        records = scorer.active(data, before)
        if not records:
            continue
        active[i] = True
        # Project the resultant in one frame. The scalar sum of per-mesh
        # normals double counts opposing constraints in the same interval.
        for r in records:
            if "WRONG_SURFACE" in r["rejected"]:
                continue
            j = r["solver_contact_index"]
            c = data.contact[j]
            sign = 1 if model.geom_bodyid[c.geom[1]] == seal["body"] else -1
            force = np.zeros(6)
            mujoco.mj_contactForce(model, data, j, force)
            vector_impulse += dt * sign * (c.frame.reshape(3, 3).T @ force[:3])
        if first is None:
            first = i
        if forbidden is None and scorer.policy.forbidden(records):
            forbidden = i
        contacts.append(dict(index=i, records=records))
    require(next(expected, None) is None, "INCOMPLETE_CONTACT_STREAM")
    adoptions = [e for e in events if e["kind"] == "PRIVATE_TERMINAL_ADOPT" and e["passed"]]
    adoption = adoptions[0] if len(adoptions) == 1 else None
    adopted_at = adoption["time_s"] if adoption else np.inf
    before_adoption = times[:-1] < adopted_at - 1e-9
    box = np.asarray(cfg["flight_box_relative_m"]) + scorer.center
    abs_pos = np.all((p >= box[0]) & (p <= box[1]), axis=1)
    init = p - origin
    rel_pos = (np.abs(init[:, 2]) <= 0.5) & (np.linalg.norm(init[:, :2], axis=1) <= 2.0)

    def both(check):
        return check[1:] & check[:-1]

    envelope = both((speed <= cfg["maximum_speed_m_s"]) & (rate <= cfg["maximum_rate_rad_s"])) & ~warnings
    envelope &= np.where(
        before_adoption, both(rel_pos & (tilt <= 25.0)), both(abs_pos & (tilt <= cfg["maximum_tilt_deg"]))
    )
    out = dict(
        run_id=reg["run_id"],
        profile=scorer.policy.profile,
        scope="OFFLINE_PHYSICAL_DEVELOPMENT_NO_FORMAL_AUTHORITY",
        native_intervals=len(states),
        start_s=times[0],
        stop_s=times[-1],
        Q_contact="NOT_REACHED",
        Q_clearance="PASS" if forbidden is None else "FAIL",
        Q_separation="NOT_REACHED",
        Q_stable="NOT_REACHED",
        Q_complete="FAIL",
        continuation="NOT_REACHED",
        hold="NOT_REACHED",
        L1="FAIL",
        speed_peak_m_s=float(speed.max()),
        rate_peak_rad_s=float(rate.max()),
        tilt_peak_deg=float(tilt.max()),
        envelope="PASS" if envelope.all() else "FAIL",
        first_envelope_failure_s=None if envelope.all() else float(times[1:][~envelope][0]),
        minimum_plane_proxy_m=float(plane.min()),
        sensor_result=result["status"],
        reason=result.get("reason"),
    )
    out.update(
        transport=transport,
        completed_and_terminal_ticks=ticks,
        metadata_pinned=metadata_pinned,
        clearance_scope="OBSERVED_NATIVE_INTERVALS_ONLY",
        sealed_evidence="evidence" in result,
    )
    if first is None:
        return out
    rec = contacts[0]["records"]
    qualified = bool(
        adoption
        and adopted_at <= times[first] + 1e-9
        and times[first] <= adoption["reference"]["end_s"] + 1e-9
        and envelope[first]
        and scorer.policy.qualified(rec)
    )
    spans = list(groups(active))
    normal = (p - p[first]) @ scorer.normal
    out.update(
        Q_contact="PASS" if qualified else "FAIL",
        first_contact_s=times[first + 1],
        first_records=rec,
        contact_segments=len(spans),
        first_continuous_contact_ms=(spans[0][1] - first) * dt * 1000,
        active_contact_ms=int(active.sum()) * dt * 1000,
        last_contact_s=times[spans[-1][1]],
        diagnostic_target_normal_impulse_Ns=float(vector_impulse @ scorer.normal),
        peak_retreat_from_first_m=float(normal[first:].max()),
        final_retreat_from_first_m=float(normal[-1]),
        minimum_height_delta_m=float(p[first:, 2].min() - p[first, 2]),
        peak_post_rate_rad_s=float(rate[first:].max()),
    )
    last = np.maximum.accumulate(np.where(active, times[1:], -np.inf))
    quiet = (last > 0) & ~active
    eligible = quiet & (times[1:] - last >= 0.03 - 1e-9) & (plane[1:] >= cfg["separation_m"])
    separation = float(times[1:][eligible][0]) if np.any(eligible) else None
    good = both(
        (plane >= cfg["separation_m"])
        & (tilt <= cfg["recovery_tilt_deg"])
        & (rate <= cfg["recovery_rate_rad_s"])
        & (speed <= cfg["recovery_speed_m_s"])
        & (p[:, 2] >= p[first, 2] - cfg["recovery_altitude_loss_m"])
    )
    stable = quiet & (times[:-1] - last >= 0.03 - 1e-9) & fresh & good
    if separation is None:
        stable[:] = False
    else:
        stable &= times[:-1] >= separation - 1e-9
    held = first_hold(stable, times, cfg["recovery_hold_s"])
    recovered = bool(held and held[0] - times[first + 1] <= cfg["recovery_deadline_s"] + 1e-9)
    complete = bool(recovered and qualified and envelope.all() and forbidden is None)
    out.update(
        separation_s=separation,
        stable_s=held,
        Q_separation="PASS" if separation is not None else "FAIL",
        Q_stable=("NOT_REACHED" if separation is None else "PASS" if recovered else "FAIL"),
        Q_complete="PASS" if complete else "FAIL",
    )
    if held:
        out["recovery_distance_m"] = float(normal[np.searchsorted(times, held[0])])
    plan = result.get("continuation")
    if plan:
        settings = reg["private_continuation"]
        err, travel, reached = continuation_evidence(events, plan, settings, times, p)
        stable_ticks = [r.get("stable") is True for r in decisions]
        sensor_window = final_hold(
            np.asarray(stable_ticks[:-1]) & np.asarray(stable_ticks[1:]),
            np.array([r["time_s"] for r in decisions]),
            2.0,
        )
        passed = final_hold(
            stable
            & both(err <= settings["target_tolerance_m"])
            & (times[:-1] >= plan["motion_end_s"] - 1e-9),
            times,
            settings["hold_s"],
        )
        out.update(
            continuation="PASS" if reached else "FAIL",
            continuation_measured_delta_m=travel,
            sensor_final_stable_s=sensor_window,
            hold="PASS" if passed else "FAIL",
            hold_s=passed,
            final_error_m=float(err[-1]),
        )
        if (
            complete
            and reached
            and passed
            and sensor_window
            and transport["complete"]
            and metadata_pinned
            and "evidence" in result
            and held[1] <= plan["departure_s"] + 1e-9
            and result["status"] == "SENSOR_INFERRED_COMPLETE"
        ):
            out["L1"] = "PASS"
    return out


if __name__ == "__main__":
    print(json.dumps(evaluate(Path(sys.argv[1])), allow_nan=False, indent=2))
