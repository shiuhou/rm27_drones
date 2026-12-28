"""Deterministic host exercise of Hover. Scripted telemetry, never a serial or UDP link."""
import io
import json
import math
from types import SimpleNamespace

from . import mission_log as log
from .mission_steps import Observation, validate
from .mission_sitl import mapped_observation
from .simple_hover import Hover, M, validate_config

EXPECTED = {
    "brief-flow": ("DONE", "step complete"),
    "flow-loss": ("DONE", "optical flow loss"),
    "frame-reset": ("DONE", "position unavailable or frame reset"),
    "takeover": ("TAKEOVER", "left OFFBOARD"),
    "heartbeat-loss": ("ABORT", "heartbeat timeout"),
    "low-battery": ("DONE", "flight limit"),
    "tilt": ("DONE", "flight limit"),
    "landing-denied": ("DONE", "landing rejected (MAV_RESULT 2)"),
    "visual-loss": ("DONE", "visual target unavailable; returned home"),
}


def exercise(fault, path, config_for):
    """The case's original summary retains the mission outcome, including all failures."""
    config = config_for("green_standoff" if fault == "visual-loss" else "roundtrip")
    result = simulate(config, path, fault=fault)
    matched = ((result["phase"], result["reason"]) == EXPECTED[fault]
               and result["passed"] == (fault == "brief-flow"))
    return dict(passed=matched, mission_passed=result["passed"], reason=result["reason"])


def _target(cfg, pos, now, observed_id):
    if target := cfg.get("target"):
        return mapped_observation(target, pos, now)
    if observed_id:
        return Observation(observed_id, now, 0.)


def simulate(cfg, output, *, fault="none", observed_id=None):
    """Feed the normal lifecycle synthetic samples. Perfect setpoint following is not physics."""
    validate_config(cfg)
    if cfg.get("ground_flow_takeoff") is not True or cfg.get("position_takeoff") is not True:
        raise ValueError("bench requires a ground-flow position profile")
    if fault != "none" and fault not in EXPECTED or (fault == "visual-loss" and not validate(cfg).needs_observation):
        raise ValueError("unsupported fault for this route")
    cfg = dict(cfg, execution_enabled=False)
    log.save_inputs(output, cfg, *log.LINK_SOURCES, "simple_hover.py", "mission_sitl.py", __file__)
    # Only this in-memory copy can issue frames, exclusively into BytesIO.
    link = SimpleNamespace(mav=M.MAVLink(io.BytesIO(), srcSystem=245, srcComponent=191))
    flight = Hover(link, dict(cfg, execution_enabled=True), 0., True)
    pos, yaw, lift = (0., 0., 0.), 0., None
    with (output/"trace.jsonl").open("x") as trace:
        for tick in range(math.ceil((cfg["mission_timeout_s"] + 25) * 20)):
            now = tick / 20
            phase = flight.phase
            if lift is None and phase == "HOVER_POSITION":
                lift = now
            elapsed = 0 if lift is None else now - lift
            issue = fault if elapsed >= .5 else "none"
            mode = "POSCTL" if phase in ("PREFLIGHT", "PRIME_OFFBOARD") or issue == "takeover" else "OFFBOARD"
            armed = phase in ("ARM", "HOVER_POSITION", "LAND")
            if phase == "LAND":
                mode = "LAND"
                refused = issue == "landing-denied"
                flight.landing.acknowledge(SimpleNamespace(command=M.MAV_CMD_NAV_LAND,
                        result=M.MAV_RESULT_DENIED if refused else M.MAV_RESULT_ACCEPTED))
                pos = (*pos[:2], min(0., pos[2]+.01))
                armed = pos[2] < 0.
            healthy = issue != "flow-loss" and not (issue == "brief-flow" and elapsed < .9)
            data = dict(pos_ned=pos, yaw=yaw, tilt_deg=45. if issue == "tilt" else 0.,
                        batt_v=0. if issue == "low-battery" else 8.2, dist_m=.02-pos[2],
                        xy_valid=True, xy_reset_counter=int(issue == "frame-reset"),
                        local_position_invalid=False, offboard_control_signal_lost=False,
                        cs_opt_flow=healthy, landed=not armed)
            if issue != "heartbeat-loss":
                data.update(mode=mode, armed=armed)
            if healthy:
                flight.fuse_advanced_at = now
            flight.positions.accept(tick*50, pos)
            flight.samples.update((k, (v, now)) for k, v in data.items())
            flight.visual_observation = None if issue == "visual-loss" else _target(cfg, pos, now, observed_id)
            flight.last_output = None
            flight.tick(now)
            row = flight.trace_row(now)
            row.update(synthetic=True, output_sent=False, control_sink="memory", fault=issue)
            trace.write(json.dumps(row, allow_nan=False) + "\n")
            if flight.phase in ("DONE", "TAKEOVER", "ABORT"):
                break
            if flight.phase == "HOVER_POSITION":
                pos, yaw = flight.goal, flight.recipe_runtime.heading
        else:
            raise RuntimeError("lifecycle failed to terminate within its declared bounds")
    result = dict(verification="synthetic kinematic feedback", passed=flight.mission_completed,
                  phase=flight.phase, reason=flight.reason, t=now, fault=fault, observed_id=observed_id,
                  frame_count=link.mav.total_packets_sent, hardware_execution=False, output_sent=False)
    log.finish(output, result)
    return result
