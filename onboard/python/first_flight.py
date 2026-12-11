"""Review candidate: PX4 takeoff, initial-heading translation, and normal LAND."""

import argparse
from dataclasses import asdict, dataclass, field
import json
import math
from pathlib import Path

# MAVLink ESTIMATOR_STATUS flag values used by the near-ground gate. Keep this
# module independent from the transport implementation.
ESTIMATOR_POS_HORIZ_REL = 8
ESTIMATOR_PRED_POS_HORIZ_REL = 256
ESTIMATOR_CONST_POS_MODE = 128


@dataclass(frozen=True)
class Settings:
    height_m: float = 1.0
    distance_m: float = 3.0
    initial_reference_height_m: float = None
    min_battery_voltage_v: float = None
    vertical_speed_m_s: float = .2
    forward_speed_m_s: float = .2
    acceleration_m_s2: float = .2
    settle_s: float = 3.0
    prime_s: float = 1.5
    position_tolerance_m: float = .15
    height_tolerance_m: float = .1
    speed_tolerance_m_s: float = .12
    yaw_tolerance_deg: float = 10.0
    max_tracking_error_m: float = .6
    max_tilt_deg: float = 20.0
    max_yaw_error_deg: float = 25.0
    state_ttl_s: float = .5
    estimator_ttl_s: float = 1.5
    status_ttl_s: float = 2.5
    heartbeat_ttl_s: float = 2.5
    rc_ttl_s: float = 1.0
    command_timeout_s: float = 5.0
    phase_timeout_s: float = 35.0
    landing_timeout_s: float = 30.0
    max_duration_s: float = 120.0
    rate_hz: float = 20.0
    max_loop_gap_s: float = .25
    near_ground_transition_m: float = .15
    flow_min_ground_distance_m: float = .08
    flow_transition_enabled: bool = False
    near_ground_gate_enabled: bool = False

    def __post_init__(self):
        optional = {"initial_reference_height_m", "min_battery_voltage_v"}
        for name, value in asdict(self).items():
            if name in optional and value is None:
                continue
            if name in ("near_ground_gate_enabled", "flow_transition_enabled"):
                if type(value) is not bool:
                    raise ValueError(f"{name} must be boolean")
                continue
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
            if value < 0 or (value == 0 and name not in ("initial_reference_height_m", "distance_m")):
                raise ValueError(f"{name} is out of range")
        if not (self.height_m <= 1 and self.distance_m <= 3 and
                self.vertical_speed_m_s <= .3 and self.forward_speed_m_s <= .3 and
                self.acceleration_m_s2 <= .5 and self.max_tilt_deg <= 25 and
                self.prime_s >= 1 and self.settle_s >= 1 and 10 <= self.rate_hz <= 50 and
                2 / self.rate_hz <= self.max_loop_gap_s <= .5 and
                self.max_duration_s <= 180 and self.landing_timeout_s <= 60 and
                self.state_ttl_s <= 1 and self.estimator_ttl_s <= 2 and self.status_ttl_s <= 3 and
                self.heartbeat_ttl_s <= 3 and self.rc_ttl_s <= 2 and
                self.command_timeout_s <= 10 and self.phase_timeout_s <= 60 and
                self.position_tolerance_m < self.max_tracking_error_m and
                .05 <= self.near_ground_transition_m <= .5 and
                .02 <= self.flow_min_ground_distance_m <= .2 and
                self.height_tolerance_m < self.max_tracking_error_m and
                self.yaw_tolerance_deg < self.max_yaw_error_deg <= 45):
            raise ValueError("Settings exceed this bounded first-flight candidate")
        if self.initial_reference_height_m is not None and self.initial_reference_height_m >= self.height_m:
            raise ValueError("Initial reference height must be below the requested ground-relative height")


@dataclass
class FlightState:
    position: tuple = (0., 0., 0.)
    velocity: tuple = (0., 0., 0.)
    yaw: float = 0.
    tilt: float = 0.
    mode: str = "UNKNOWN"
    armed: bool = False
    landed: bool = False
    navigation_valid: bool = False
    rc_ok: bool = False
    prearm_ok: bool = False
    system_ok: bool = False
    battery_v: float = 0.
    epoch: int = 0
    receipts: dict = field(default_factory=dict)
    heartbeat_base_mode: int = None
    distance_m: float = float("nan")
    distance_valid: bool = False
    estimator_flags: int = 0
    cs_opt_flow: bool | None = None
    xy_valid: bool | None = None
    at_rest: bool = False
    pred_pos_horiz_rel: bool = False


def fresh(state, channel, now, limit):
    stamp = state.receipts.get(channel)
    return stamp is not None and math.isfinite(stamp) and 0 <= now - stamp <= limit


class RateHandover:
    """Pinned PX4 controller-release status from HEARTBEAT, not a command ACK."""

    def __init__(self, settings, state, now):
        self.heartbeat_ttl_s = settings.heartbeat_ttl_s
        # PX4 nominally publishes control mode every 500 ms; this profile has 5 Hz
        # HEARTBEAT. The extra 300 ms bounds scheduling/receipt, not success.
        self.timeout_s = min(settings.command_timeout_s, 1.)
        self.baseline = self._heartbeat(state, now)
        if not self.baseline["base_mode"] & 16:
            raise ValueError("rate_handover_requires_attitude_control_baseline")
        self.first_rate_issued_s = self.released = None

    def _heartbeat(self, state, now):
        base = state.heartbeat_base_mode
        # MAV_MODE_FLAG: CUSTOM=1, AUTO=4, STABILIZE=16, MANUAL=64, ARMED=128.
        if (state.mode != "OFFBOARD" or not state.armed or type(base) is not int or
                not 0 <= base <= 255 or base & (1 | 128) != (1 | 128) or base & (4 | 64) or
                not fresh(state, "heartbeat", now, self.heartbeat_ttl_s)):
            raise ValueError("rate_handover_heartbeat_invalid")
        return dict(base_mode=base, epoch=state.epoch, received_monotonic_s=state.receipts["heartbeat"])

    def mark_issued(self, now):
        if not math.isfinite(now) or now < self.baseline["received_monotonic_s"]:
            raise ValueError("rate_handover_issue_time_invalid")
        if self.first_rate_issued_s is None:
            self.first_rate_issued_s = now

    def check(self, state, now):
        observed = self._heartbeat(state, now)
        if observed["epoch"] != self.baseline["epoch"]:
            raise ValueError("rate_handover_epoch_changed")
        if self.released is not None:
            if observed["base_mode"] & 16:
                raise ValueError("rate_handover_attitude_control_reenabled")
            return True
        if self.first_rate_issued_s is None:
            return False
        if not 0 <= now - self.first_rate_issued_s <= self.timeout_s:
            raise ValueError("rate_handover_not_confirmed")
        if (observed["received_monotonic_s"] <= self.first_rate_issued_s or
                observed["base_mode"] & 16):
            return False
        self.released = dict(observed, evaluated_monotonic_s=now)
        return True

    def receipt(self):
        return dict(scope="PINNED_PX4_CONTROLLER_RELEASE_STATUS_NOT_ACK", baseline=self.baseline,
                    first_rate_issued_s=self.first_rate_issued_s, released=self.released, timeout_s=self.timeout_s)


def health_errors(state, now, config, *, preflight=False, ground_z=None, before_takeoff=True):
    errors = []
    for name in ("heartbeat", "position", "attitude", "estimator", "landed", "battery", "rc"):
        ttl = config.heartbeat_ttl_s if name == "heartbeat" else (
            config.rc_ttl_s if name == "rc" else config.estimator_ttl_s if name == "estimator" else
            config.status_ttl_s if name in ("landed", "battery") else config.state_ttl_s)
        if not fresh(state, name, now, ttl):
            errors.append(f"stale_{name}")
    if (len(state.position) != 3 or len(state.velocity) != 3 or
            not all(math.isfinite(value) for value in (*state.position, *state.velocity,
                                                       state.yaw, state.tilt, state.battery_v))):
        errors.append("invalid_numeric_state")
    reference_z = (state.position[2] + config.initial_reference_height_m
                   if ground_z is None and config.initial_reference_height_m is not None else ground_z)
    height_agl = (reference_z - state.position[2] if reference_z is not None else abs(state.position[2]))
    near_ground = height_agl < config.near_ground_transition_m
    if config.near_ground_gate_enabled and near_ground:
        if before_takeoff:
            if not state.landed:
                errors.append("near_ground_landed_required")
            if math.hypot(*state.velocity) > config.speed_tolerance_m_s:
                errors.append("vehicle_not_stationary")
        if not state.estimator_flags & ESTIMATOR_POS_HORIZ_REL:
            errors.append("near_ground_pos_horiz_rel_required")
        if (not fresh(state, "distance", now, config.state_ttl_s) or
                not state.distance_valid or
                not math.isfinite(state.distance_m) or state.distance_m <= 0):
            errors.append("near_ground_distance_invalid")
    elif not state.navigation_valid or (config.near_ground_gate_enabled and not state.pred_pos_horiz_rel):
        # At and above the transition height, active predicted horizontal
        # aiding is mandatory. Mission.step converts this into ABORT_LAND
        # once control has been requested.
        errors.append("navigation_invalid")
    if not state.rc_ok:
        errors.append("rc_unavailable")
    if not state.system_ok:
        errors.append("system_unhealthy")
    if config.min_battery_voltage_v is None:
        errors.append("battery_limit_not_configured")
    elif state.battery_v < config.min_battery_voltage_v:
        errors.append("battery_voltage_low")
    if state.tilt > math.radians(config.max_tilt_deg):
        errors.append("excessive_tilt")
    if preflight:
        if config.flow_transition_enabled:
            for field, ttl in (("cs_opt_flow", config.estimator_ttl_s), ("xy_valid", config.state_ttl_s)):
                if getattr(state, field) is None or not fresh(state, field, now, ttl):
                    errors.append("unavailable_" + field)
        if config.initial_reference_height_m is None:
            errors.append("ground_reference_not_configured")
        if state.armed or not state.landed or state.mode != "POSCTL":
            errors.append("requires_disarmed_grounded_POSCTL")
        if not state.prearm_ok:
            errors.append("px4_prearm_not_healthy")
        if "vehicle_not_stationary" not in errors and math.hypot(*state.velocity) > config.speed_tolerance_m_s:
            errors.append("vehicle_not_stationary")
    return errors


def yaw_error(first, second):
    return abs(math.atan2(math.sin(first - second), math.cos(first - second)))


class Mission:
    terminal = frozenset(("COMPLETE", "FAILED", "TAKEOVER"))

    def __init__(self, config):
        self.config = config
        self.phase = "PREFLIGHT"
        self.started = self.entered = self.last_tick = None
        self.stable_since = None
        self.origin = self.reference = self.goal = None
        self.flow_acquired = False
        self.ground_z = None
        self.yaw = self.epoch = None
        self.speed = 0.
        self.reason = None
        self.control_requested = False
        self.arm_requested = False
        self.landing_mode_seen = False
        self.transitions = []

    def transition(self, phase, now):
        self.phase, self.entered = phase, now
        self.stable_since = None
        self.speed = 0.
        self.transitions.append({"phase": phase, "elapsed_s": now - self.started})

    def setpoint(self, now):
        return {"kind": "position", "position_ned_m": list(self.reference), "yaw_rad": self.yaw,
                "issued_s": now, "expires_s": now + 2 / self.config.rate_hz}

    def command(self, kind, now):
        return {"kind": kind, "issued_s": now, "expires_s": now + 2 / self.config.rate_hz}

    def abort(self, reason, state, now):
        if self.phase in self.terminal:
            return []
        if self.started is None:
            self.started = self.entered = now
        if self.phase == "ABORT_LAND":
            if now - self.entered > self.config.landing_timeout_s:
                self.transition("FAILED", now)
            return []
        self.reason = self.reason or reason
        if (self.control_requested and (state.armed or self.arm_requested) and state.mode == "OFFBOARD"
                and fresh(state, "heartbeat", now, self.config.heartbeat_ttl_s)):
            self.transition("ABORT_LAND", now)
            return [self.command("land", now)]
        self.transition("FAILED", now)
        return []

    def near_goal(self, state):
        return (math.dist(state.position[:2], self.goal[:2]) <= self.config.position_tolerance_m and
                abs(state.position[2] - self.goal[2]) <= self.config.height_tolerance_m and
                math.dist(state.velocity, (0, 0, 0)) <= self.config.speed_tolerance_m_s and
                yaw_error(state.yaw, self.yaw) <= math.radians(self.config.yaw_tolerance_deg))

    def advance_reference(self, dt, speed_limit, position):
        remaining = math.dist(self.reference, self.goal)
        if remaining == 0:
            return
        # Reserve half the tracking envelope for physical lag and estimation error.
        # This accommodates PX4 spool-up without moving a time-only reference away.
        lead_budget = max(0., self.config.max_tracking_error_m / 2 - math.dist(position, self.reference))
        target_speed = min(speed_limit,
                           math.sqrt(2 * self.config.acceleration_m_s2 * min(remaining, lead_budget)))
        speed_change = self.config.acceleration_m_s2 * dt
        next_speed = max(self.speed - speed_change, min(self.speed + speed_change, target_speed))
        distance = min(remaining, (self.speed + next_speed) * dt / 2)
        self.reference = self.goal if distance >= remaining else tuple(
            start + (end - start) * distance / remaining for start, end in zip(self.reference, self.goal))
        self.speed = next_speed if distance < remaining else 0.

    def step(self, state, now):
        if self.phase in self.terminal:
            return []
        if not math.isfinite(now):
            raise ValueError("Mission clock must be finite")
        if self.started is None:
            self.started = self.entered = now
            self.transitions.append({"phase": self.phase, "elapsed_s": 0.})
        dt = 0. if self.last_tick is None else now - self.last_tick
        self.last_tick = now
        if dt < 0 or dt > self.config.max_loop_gap_s:
            return self.abort("mission_clock_or_loop_gap", state, now)
        if self.phase in ("LAND", "ABORT_LAND"):
            self.landing_mode_seen |= state.mode == "LAND"
            if state.epoch != self.epoch:
                self.reason = self.reason or "landing_epoch_changed"
                self.transition("FAILED", now)
            elif not fresh(state, "heartbeat", now, self.config.heartbeat_ttl_s):
                self.reason = self.reason or "landing_telemetry_lost"
                self.transition("FAILED", now)
            elif (self.landing_mode_seen and state.landed and not state.armed and
                  fresh(state, "landed", now, self.config.status_ttl_s)):
                self.transition("FAILED" if self.reason else "COMPLETE", now)
            elif state.mode not in ("OFFBOARD", "LAND"):
                self.reason = self.reason or "control_released_during_landing"
                self.transition("TAKEOVER", now)
            elif now - self.entered > self.config.landing_timeout_s:
                self.reason = self.reason or "landing_not_confirmed"
                self.transition("FAILED", now)
            elif (self.phase == "LAND" and state.mode == "OFFBOARD" and
                  now - self.entered <= self.config.command_timeout_s):
                errors = health_errors(state, now, self.config, ground_z=self.ground_z, before_takeoff=False)
                if errors or state.epoch != self.epoch:
                    self.reason = "landing_reference_invalid:" + ",".join(errors)
                    self.transition("ABORT_LAND", now)
                    return []
                return [self.setpoint(now)]
            return []
        if now - self.started > self.config.max_duration_s:
            return self.abort("mission_timeout", state, now)
        if self.phase == "PREFLIGHT":
            errors = health_errors(state, now, self.config, preflight=True, ground_z=self.ground_z)
            if errors:
                if now - self.entered > self.config.command_timeout_s:
                    return self.abort("preflight:" + ",".join(errors), state, now)
                return []
            self.origin = self.reference = tuple(state.position)
            self.ground_z = self.origin[2] + self.config.initial_reference_height_m
            self.yaw, self.epoch = state.yaw, state.epoch
            self.transition("PRIME", now)
            return [self.setpoint(now)]
        if not fresh(state, "heartbeat", now, self.config.heartbeat_ttl_s):
            return self.abort("stale_heartbeat", state, now)
        if self.phase in ("PRIME", "OFFBOARD"):
            allowed_modes = ("POSCTL",) if self.phase == "PRIME" else ("POSCTL", "OFFBOARD")
            if state.armed or state.mode not in allowed_modes:
                self.reason = "pilot_or_external_control_change"
                self.transition("TAKEOVER", now)
                return []
        elif state.mode != "OFFBOARD":
            self.reason = "offboard_released_no_automatic_reentry"
            self.transition("TAKEOVER", now)
            return []
        errors = health_errors(state, now, self.config, ground_z=self.ground_z,
                               before_takeoff=self.phase in ("PRIME", "OFFBOARD", "ARM"))
        # After ARM is sent, newer position/status may precede armed HEARTBEAT.
        # Hold the reference and await confirmation; all tracking/health limits
        # and the bounded arming timeout still apply during this interval.
        if self.phase in ("PRIME", "OFFBOARD") and not state.armed:
            if not state.prearm_ok or not state.landed:
                errors.append("prearm_or_ground_state_changed")
            if math.dist(state.velocity, (0, 0, 0)) > self.config.speed_tolerance_m_s:
                errors.append("prearm_vehicle_moved")
        if state.epoch != self.epoch:
            errors.append("estimator_or_fc_epoch_changed")
        if errors:
            return self.abort(",".join(errors), state, now)
        if yaw_error(state.yaw, self.yaw) > math.radians(self.config.max_yaw_error_deg):
            return self.abort("heading_deviation", state, now)
        if math.dist(state.position, self.reference) > self.config.max_tracking_error_m:
            return self.abort("tracking_deviation", state, now)
        if self.phase == "PRIME":
            if now - self.entered >= self.config.prime_s:
                self.control_requested = True
                self.transition("OFFBOARD", now)
                return [self.setpoint(now), self.command("offboard", now)]
        elif self.phase == "OFFBOARD":
            if state.mode == "OFFBOARD":
                self.arm_requested = True
                self.transition("ARM", now)
                return [self.setpoint(now), self.command("arm", now)]
            if now - self.entered > self.config.command_timeout_s:
                return self.abort("offboard_not_confirmed", state, now)
        elif self.phase == "ARM":
            if state.armed:
                self.goal = (*self.origin[:2], self.origin[2] +
                             self.config.initial_reference_height_m - self.config.height_m)
                self.transition("TAKEOFF", now)
            elif now - self.entered > self.config.command_timeout_s:
                return self.abort("arming_not_confirmed", state, now)
        else:
            if not state.armed:
                return self.abort("unexpected_disarm", state, now)
            if now - self.entered > self.config.phase_timeout_s:
                return self.abort("phase_timeout:" + self.phase, state, now)
            return self.navigate(state, now, dt)
        return [self.setpoint(now)]

    def begin_route(self, state, now):
        self.goal = (self.origin[0] + self.config.distance_m * math.cos(self.yaw),
                     self.origin[1] + self.config.distance_m * math.sin(self.yaw), self.goal[2])
        self.transition("FORWARD", now)

    def navigate(self, state, now, dt):
        """Advance the route after the common health and authority checks."""
        if self.config.flow_transition_enabled:
            fresh_flags = (fresh(state, "cs_opt_flow", now, self.config.estimator_ttl_s)
                           and fresh(state, "xy_valid", now, self.config.state_ttl_s))
            aiding = fresh_flags and state.cs_opt_flow is True and state.xy_valid is True
            range_ok = (fresh(state, "distance", now, self.config.state_ttl_s)
                        and state.distance_valid and math.isfinite(state.distance_m))
            if self.flow_acquired and not (aiding and range_ok):
                return self.abort("flow_transition_lost", state, now)
            if self.phase == "TAKEOFF" and not self.flow_acquired:
                if aiding and range_ok and state.distance_m > .10:
                    self.flow_acquired = True
                    self.goal = (*self.origin[:2], self.ground_z - self.config.height_m)
                else:
                    self.goal = (*self.origin[:2], self.ground_z - min(self.config.max_tracking_error_m / 2, self.config.height_m))
                    self.advance_reference(dt, self.config.vertical_speed_m_s, state.position)
                    return [self.setpoint(now)]
        if self.phase in ("TAKEOFF", "FORWARD"):
            speed = self.config.vertical_speed_m_s if self.phase == "TAKEOFF" else self.config.forward_speed_m_s
            self.advance_reference(dt, speed, state.position)
            if self.reference == self.goal and self.near_goal(state):
                self.transition("HOLD" if self.phase == "TAKEOFF" else "SETTLE", now)
        elif self.phase in ("HOLD", "SETTLE"):
            self.stable_since = (now if self.stable_since is None else self.stable_since) if self.near_goal(state) else None
            if self.stable_since is not None and now - self.stable_since >= self.config.settle_s:
                if self.phase == "HOLD":
                    self.begin_route(state, now)
                else:
                    self.transition("LAND", now)
                    return [self.setpoint(now), self.command("land", now)]
        return [self.setpoint(now)]


def load_config(path, *, extra_sections=()):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate configuration key: {key}")
            result[key] = value
        return result

    config = json.loads(Path(path).read_text(), object_pairs_hook=unique_pairs)
    if (set(config) - {"admission", *extra_sections} != {"schema_version", "execution_enabled", "link", "mission"} or
            type(config["schema_version"]) is not int or config["schema_version"] != 1 or
            type(config["execution_enabled"]) is not bool):
        raise ValueError("Unsupported first-flight configuration")
    settings = Settings(**config["mission"])
    if config["execution_enabled"] and not settings.near_ground_gate_enabled:
        raise ValueError("Execution requires the near-ground optical-flow admission gate")
    return config, settings


def plan(settings):
    return {"status": "REVIEW_CANDIDATE", "frame": "LOCAL_NED", "settings": asdict(settings),
            "route": ["PREFLIGHT", "PRIME", "OFFBOARD", "ARM", "TAKEOFF", "HOLD",
                      "FORWARD", "SETTLE", "LAND", "COMPLETE"],
            "target_formula": {
                "ground_z": "initial_local_z + initial_reference_height_m",
                "hover_z": "ground_z - height_m",
                "end_x": "initial_x + distance_m * cos(initial_yaw)",
                "end_y": "initial_y + distance_m * sin(initial_yaw)",
                "yaw": "initial_yaw, fixed throughout"},
            "unconfigured": [name for name in ("initial_reference_height_m", "min_battery_voltage_v")
                             if getattr(settings, name) is None],
            "qualification": "NOT_QUALIFIED; no physics, SITL, board or flight qualification from plan/demo"}


def demo(settings):
    """Ideal synthetic telemetry follows references; no physics or MAVLink socket."""
    values = asdict(settings)
    if values["initial_reference_height_m"] is None:
        values["initial_reference_height_m"] = .04
    if values["min_battery_voltage_v"] is None:
        values["min_battery_voltage_v"] = 7.0
    settings = Settings(**values)
    mission = Mission(settings)
    state = FlightState(position=(10., -2., -.04), yaw=math.pi / 2, mode="POSCTL", landed=True,
                        navigation_valid=True, rc_ok=True, prearm_ok=True, system_ok=True, battery_v=8.)
    dt = 1 / settings.rate_hz
    counts = {}
    for tick in range(math.ceil((settings.max_duration_s + settings.landing_timeout_s + 1) / dt)):
        now = tick * dt
        state.receipts = {name: now for name in ("heartbeat", "position", "attitude", "estimator", "landed", "battery", "rc")}
        actions = mission.step(state, now)
        previous_position = state.position
        for action in actions:
            counts[action["kind"]] = counts.get(action["kind"], 0) + 1
            if action["kind"] == "offboard":
                state.mode = "OFFBOARD"
            elif action["kind"] == "arm":
                state.armed = True
            elif action["kind"] == "position":
                state.position = tuple(action["position_ned_m"])
                state.landed = state.position[2] >= -.04
            elif action["kind"] == "land":
                state.mode = "LAND"
                state.position = (*state.position[:2], -.04)
                state.landed, state.armed = True, False
        state.velocity = tuple((end - start) / dt for start, end in zip(previous_position, state.position))
        if mission.phase in mission.terminal:
            break
    return {"passed": mission.phase == "COMPLETE", "run_type": "synthetic_state_machine_demo",
            "physics": "NOT_RUN", "SITL": "NOT_RUN", "hardware": "NOT_RUN",
            "synthetic_settings": asdict(settings), "phase": mission.phase, "reason": mission.reason,
            "transitions": mission.transitions, "action_counts": counts,
            "initial_position_ned_m": list(mission.origin) if mission.origin else None,
            "final_position_ned_m": list(state.position), "fixed_yaw_rad": mission.yaw,
            "qualification": "NOT_QUALIFIED; ideal reference following, not simulated flight"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "demo", "check", "run"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=5.)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        config, settings = load_config(args.config)
        if args.command == "plan":
            result = plan(settings)
        elif args.command == "demo":
            result = demo(settings)
        else:
            from first_flight_mavlink import operate
            if args.command == "run" and not (args.execute and config["execution_enabled"]):
                raise ValueError("run requires --execute AND execution_enabled=true; draft defaults prohibit execution")
            if args.command == "run" and (settings.initial_reference_height_m is None or settings.min_battery_voltage_v is None):
                raise ValueError("Ground reference and battery limit must be explicitly configured")
            result = operate(config, settings, execute=args.command == "run", seconds=args.seconds, output=args.output)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result.get("passed", True) else 1
    except (ValueError, TypeError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
