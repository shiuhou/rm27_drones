"""Local ASM2/PX4 integration of the board position lifecycle, including uORB polling."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import math
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

from onboard.python import actions, mission_log as log, mission_replay, mission_steps
from onboard.python.mission_sitl import mapped_observation
from onboard.python.simple_hover import Hover, validate_config
from .sih_review import armed_interval, check_flight_modes, residence
from .sih_roundtrip import lockstep_cpu, require_idle

ROOT = Path(__file__).resolve().parents[2]
INSTANCE = 66
# At rest during AUTO.LAND the Z loop needs about 0.63 m/s of internal
# velocity demand to reach low thrust without clipping. LAND still requests 0.10 m/s.
ASM2_MAX_DOWN_M_S = 0.7
# Independent truth samples at the two ends of [start, stop) cannot be extrapolated.
CONFIRM_S = 2 * mission_steps.MAX_STEP_S


def truth_sample(stamp, actual):
    """Simulator FLU in NWU to local NED, with clockwise heading in radians."""
    n, west, up = actual["position_nwu"]
    w, x, y, z = actual["quaternion_flu_to_nwu"]
    yaw = -math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z))
    return [stamp, n, -west, -up, actual["ground_contact"], yaw]


def _configure_simulator(runtime, output, ground):
    """Apply and verify the two model-specific settings before creating Hover."""
    command = [runtime.binary.parent/"px4-param", "--instance", str(INSTANCE)]
    with (output/"parameters.txt").open("x") as report:
        def param(*args):
            subprocess.run([*command, *args], check=True, stdout=report, stderr=report, timeout=10)

        for key, value in (("EKF2_MIN_RNG", ground), ("MPC_Z_VEL_MAX_DN", ASM2_MAX_DOWN_M_S)):
            param("set", key, str(value))
            param("compare", key, str(value))
        param("show", "-a")


def _drive(runtime, cfg, output, ground):
    """Time comes from HIL. Only inbound PX4 messages can enter Hover.receive."""
    from pymavlink.dialects.v20 import common as mav
    mission = output/"mission"
    # The simulation GCS and onboard identity must not share a source system.
    link = SimpleNamespace(mav=mav.MAVLink(runtime.mav.file, srcSystem=245, srcComponent=191))
    future = flight = summary = None
    finish_at = math.inf
    next_heartbeat = next_tick = 0.
    deadline = time.monotonic() + 180.
    with (ThreadPoolExecutor(max_workers=1) as setup,
          (mission/"trace.jsonl").open("x", buffering=1) as trace,
          (output/"truth.jsonl").open("x") as truth):
        while time.monotonic() < deadline:
            frame = runtime.step()
            now = frame["timestamp"]
            stamp = round(now * 1e6)
            # Keep simulator truth out of the controller. It is read only by assess().
            truth.write(json.dumps(truth_sample(stamp, frame["truth"]), allow_nan=False) + "\n")
            for msg in runtime.receive():
                if flight is not None and summary is None:
                    flight.receive(msg, now)
            if now >= next_heartbeat:
                runtime.heartbeat()
                next_heartbeat += .5
            if future is None and now >= 2:
                future = setup.submit(_configure_simulator, runtime, output, ground)
            if flight is None and now >= 12 and future.done():
                future.result()
                flight = Hover(link, dict(cfg, execution_enabled=True), now, True)
                next_tick = now
            if flight and summary is None and now >= next_tick:
                next_tick += .05
                if cfg.get("recipe") == "green_standoff":
                    pos = flight.get("pos_ned", now)
                    flight.visual_observation = mapped_observation(cfg["target"], pos, now) if pos else None
                flight.last_output = None
                flight.tick(now)
                row = flight.trace_row(now)
                row.update(sim_time_us=stamp, control_sink="px4_loopback")
                trace.write(json.dumps(row, allow_nan=False) + "\n")
                if flight.phase in ("DONE", "TAKEOVER", "ABORT"):
                    summary = dict(flight.summary(now), hardware_execution=False)
                    finish_at = now + 2.1
            if now >= finish_at:
                break
            if now > cfg["mission_timeout_s"] + 45:
                raise TimeoutError("incomplete ASM2 lifecycle")
        else:
            raise TimeoutError("ASM2 wall clock timeout")
    log.finish(mission, summary)


def holds(cfg, rows, samples, start, stop):
    """Independent truth windows. Never count an adjacent action or an unobserved endpoint."""
    required = {name: step.seconds for name, step in mission_steps.validate(cfg).steps
                if isinstance(step, actions.Hold)}
    seen, active = {}, None
    previous = -1
    for row in rows:
        stamp = row["sim_time_us"]
        if type(stamp) is not int or stamp <= previous:
            raise ValueError("invalid HIL trace clock")
        previous = stamp
        record = row["recipe_record"]
        name = record["phase"] if record and row["phase"] == "HOVER_POSITION" else None
        if active and name != active[0]:
            label, begin, (dn, de, dz) = active
            seen[label] = residence(samples, start, stop, -dz, required[label],
                                    window=(begin, stamp), north=dn, east=de)
            active = None
        if name in required:
            if name in seen:
                raise ValueError("split hold window")
            home, target = record["input"]["home_ned"], record["goal"]
            offset = tuple(x-y for x, y in zip(target, home, strict=True))
            if len(offset) != 3 or not all(map(math.isfinite, offset)):
                raise ValueError("invalid hold reference")
            if active is None:
                active = name, stamp, offset
            elif math.dist(offset, active[2]) > 1e-6:
                raise ValueError("moving hold reference")
    if not required or list(required) != list(seen):
        raise ValueError("missing or reordered truth windows")
    return seen


def flight_quality(cfg, rows, truth, start, stop):
    """Measure physical motion at decision boundaries, without trusting PX4 position or yaw."""
    by_stamp = {p[0]: p for p in truth}
    if (not truth or any(type(p[4]) is not bool or not math.isfinite(p[5]) for p in truth)
            or any(row["sim_time_us"] not in by_stamp for row in rows)):
        raise ValueError("invalid truth or missing control tick")
    origin = next((p for p in reversed(truth) if p[0] < start), None)
    airborne = [p for p in truth if start <= p[0] < stop and not p[4]]
    if not origin or not origin[4] or not airborne or not truth[-1][4]:
        raise ValueError("missing independent ground separation or touchdown")
    touchdown = next(p[0] for p in truth if p[0] > airborne[-1][0])
    requested = next((r["sim_time_us"] for r in rows if r["phase"] == "LAND"), None)
    ready = next((r["sim_time_us"] for r in rows if r["recipe_record"]
                  and r["recipe_record"]["input"]["advance"]), None)
    if not ready or not requested or not start <= airborne[0][0] <= ready <= requested <= touchdown < stop:
        raise ValueError("incomplete takeoff or landing timeline")
    ascent = [p for p in truth if start <= p[0] <= ready]
    drift = max(math.dist(origin[1:3], p[1:3]) for p in ascent)
    turns = {name: action.degrees for name, action in mission_steps.validate(cfg).steps
             if isinstance(action, actions.RotateYaw)}
    errors, yaw = {}, origin[5]
    for prev, row in zip(rows, rows[1:]):
        label = prev["subphase"]
        if label in turns and row["subphase"] != label:
            yaw += math.radians(turns[label])
            actual = by_stamp[row["sim_time_us"]][5]
            errors[label] = abs(math.degrees(math.remainder(yaw - actual, 2*math.pi)))
    if list(errors) != list(turns):
        raise ValueError("missing physical turn endpoint")
    return dict(turn_error_deg=errors, ascent_xy_drift_m=drift,
                arm_to_lift_s=(airborne[0][0]-start)/1e6, descent_s=(touchdown-requested)/1e6,
                contact_to_disarm_s=(stop-touchdown)/1e6, land_to_disarm_s=(stop-requested)/1e6)


def assess(output):
    from pyulog import ULog
    from rm27_sim.autopilot.first_flight import fusion_evidence

    mission = output/"mission"
    cfg = json.loads((mission/"config.json").read_text())
    summary = json.loads((mission/"summary.json").read_text())
    if summary["mission_completed"] is not True:
        raise ValueError(summary.get("reason") or "incomplete ASM2 mission")
    with (mission/"trace.jsonl").open() as f:
        rows = list(map(json.loads, f))
    end = rows[-1]
    if not (end["phase"] == "DONE" and end["landed_disarmed"] and not end["armed"]
            and end["land_ack"] == 0 and not end["landing_interrupted"]):
        raise ValueError("missing confirmed landing")
    replay = mission_replay.replay_trace(cfg, rows, output/"replay")
    fusion = fusion_evidence(output/"px4")
    path, = (output/"px4").glob("log/**/*.ulg")
    ulog = ULog(str(path))
    start, stop, _ = armed_interval(ulog)
    check_flight_modes(ulog, start, stop)
    with (output/"truth.jsonl").open() as f:
        truth = list(map(json.loads, f))
    quality = flight_quality(cfg, rows, truth, start, stop)
    measured = holds(cfg, rows, [p[:4] for p in truth], start, stop)
    checks = dict(decisions=replay["passed"], fusion=fusion["passed"],
                  setpoints=replay["compared_setpoints"] == replay["compared_decisions"]-1 > 0,
                  turns=all(err <= 5 for err in quality["turn_error_deg"].values()),
                  holds=all(v["sampled_home_requirement"] == "MET" for v in measured.values()))
    failures = [name for name, passed in checks.items() if not passed]
    if not fusion["passed"] and fusion.get("reason"):
        failures.append(fusion["reason"])
    return dict(passed=not failures, truth_holds=measured, truth_motion=quality, fusion=fusion,
                landed=True, armed=False, replay_decisions=replay["compared_decisions"],
                replay_setpoints=replay["compared_setpoints"], reason=", ".join(failures) or None)


def validate_route(config, synthetic_map):
    validate_config(config)
    plan = mission_steps.validate(config)
    if not (config.get("ground_flow_takeoff") is True and config.get("position_takeoff") is True
            and any(isinstance(a, actions.Hold) for _, a in plan.steps)):
        raise ValueError("ASM2 assessment requires a position route with a hold")
    if plan.needs_observation != synthetic_map or synthetic_map and config.get("recipe") != "green_standoff":
        raise ValueError("only green_standoff supports and requires --synthetic-map")


def run(config, output, source, *, synthetic_map=False):
    """Start a fresh, fixed loopback instance. No remote endpoints or hardware options."""
    validate_route(config, synthetic_map)
    require_idle()
    from rm27_px4_sitl import runtime as backend
    from rm27_sim.autopilot import first_flight as sim

    if "flow_no_mag" not in getattr(backend, "NO_MAG_PROFILES", ()):
        raise ValueError("use an isolated rm27_px4_sitl package with flow_no_mag on PYTHONPATH")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    cfg = dict(config, system_id=INSTANCE+1, component_id=1, execution_enabled=False,
               hold_confirm_s=max(CONFIRM_S, config.get("hold_confirm_s", 0.)))
    log.save_inputs(output/"mission", cfg, *log.LINK_SOURCES, "simple_hover.py", "mission_sitl.py",
                    __file__, sim.__file__, backend.__file__, backend.PARAMETER_DIRECTORY/"flow.json")
    result = dict(passed=False, verification="closed-loop ASM2 PX4 flow_no_mag", hardware_execution=False,
                  truth_used_for_control=False, confirmation_s=cfg["hold_confirm_s"], synthetic_map=synthetic_map)
    try:
        plant = sim.Aircraft(ROOT/"data/shared_aircraft/aircraft.json", output)
        ground = round(100 * plant.ground_height) / 100
        runtime = backend.Runtime(plant, output/"px4", instance=INSTANCE, source=source, profile="flow_no_mag")
        runtime.telemetry_rates.update(ATTITUDE=25, SYS_STATUS=5)
        result.update(firmware_sha256=log.sha256(runtime.binary), ground_range_m=ground)
        # Keep same-tick Commander event bursts on one CPU, including during
        # landing. The simulator and controller retain their original CPU set.
        with ExitStack() as stack:
            with lockstep_cpu() as cpu:
                result["simulator_cpu"] = cpu
                stack.enter_context(runtime)
            _drive(runtime, cfg, output, ground)
        result.update(assess(output))
    except (ValueError, LookupError, TypeError, OSError, ImportError, RuntimeError, subprocess.SubprocessError) as error:
        result["reason"] = str(error)
    log.write_json(output/"summary.json", result)
    files = [output/"summary.json", output/"model.json", output/"parameters.txt", output/"truth.jsonl",
             output/"px4/launch.json", *output.glob("mission/*"), *output.glob("replay/*"),
             *output.glob("px4/log/**/*.ulg")]
    log.manifest(output, files)
    return result
