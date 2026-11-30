"""Bounded visual standoff route using admitted bearings and a registered map.

The run entry receives calibrated horizontal bearings over bounded loopback UDP
in the same local NED frame and host monotonic clock as the PX4 mission process.
It reuses the existing flight lifecycle. Image size is never distance.
"""

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import socket
import time

from first_flight import Mission, load_config, yaw_error


@dataclass(frozen=True)
class TargetMap:
    """Registered marker plane; stand-off is signed distance along its normal."""

    position_ned_m: tuple = (3., 0., -1.)
    front_normal_ned: tuple = (-1., 0., 0.)
    stand_off_m: float = 1.

    def __post_init__(self):
        for name in ("position_ned_m", "front_normal_ned"):
            value = tuple(getattr(self, name))
            if len(value) != 3 or not all(type(v) in (int, float) and math.isfinite(v) for v in value):
                raise ValueError(f"{name} must be a finite NED vector")
            object.__setattr__(self, name, value)
        if (not math.isclose(math.dist(self.front_normal_ned, (0., 0., 0.)), 1., abs_tol=1e-6)
                or math.hypot(*self.front_normal_ned[:2]) <= 1e-6):
            raise ValueError("Target front normal must be unit length with a horizontal component")
        if type(self.stand_off_m) not in (int, float) or not math.isfinite(self.stand_off_m) or self.stand_off_m <= 0:
            raise ValueError("Target stand-off must be positive and finite")

    def goal_at_height(self, z_ned):
        """Closest horizontal offset satisfying n·(goal-center)=stand_off_m."""
        if type(z_ned) not in (int, float) or not math.isfinite(z_ned):
            raise ValueError("Target hover height must be finite")
        cx, cy, cz = self.position_ned_m
        nx, ny, nz = self.front_normal_ned
        scale = (self.stand_off_m - nz * (z_ned - cz)) / (nx*nx + ny*ny)
        return cx + scale*nx, cy + scale*ny, z_ned


@dataclass(frozen=True)
class VisualObservation:
    """An admitted absolute NED bearing; None means this frame has no target.

    Calibration and image/attitude pairing belong to the caller. Timestamp is
    acquisition time, not detector completion time; epoch and sequence identify
    one selected camera stream. Cross-host/device clocks need mapping upstream.
    """

    bearing_rad: float | None
    captured_monotonic_s: float
    epoch: int
    sequence: int

    def __post_init__(self):
        if self.bearing_rad is not None and (type(self.bearing_rad) not in (int, float) or not math.isfinite(self.bearing_rad)):
            raise ValueError("Bearing must be finite or unavailable")
        if (type(self.captured_monotonic_s) not in (int, float)
                or not math.isfinite(self.captured_monotonic_s) or self.captured_monotonic_s < 0):
            raise ValueError("Acquisition time must be a finite host monotonic timestamp")
        if any(type(value) is not int or value < 0 for value in (self.epoch, self.sequence)):
            raise ValueError("Observation epoch and sequence must be nonnegative integers")


class VisualMission(Mission):
    """Take off, acquire/align, approach mapped stand-off, observe, retreat, LAND.

    Existing Mission authority, state freshness, tracking, and landing checks
    remain authoritative. Two distinct fresh frames confirm acquisition after
    loss; a camera epoch change requires a new mission, never automatic reentry.
    """

    observation_ttl_s = .3
    acquisition_timeout_s = 20.
    alignment_rad = math.radians(2.)
    yaw_rate_rad_s = math.radians(30.)
    observe_s = 3.
    visual_phases = frozenset(("ACQUIRE", "ALIGN", "APPROACH", "OBSERVE"))

    def __init__(self, config, target: TargetMap):
        super().__init__(config)
        if not isinstance(target, TargetMap):
            raise ValueError("Visual mission requires an explicit registered TargetMap")
        self.target = target
        self.approach_goal = None
        self.hover_origin = None
        self.observation = None
        self.observation_fault = None
        self._source_epoch = self._last_sequence = self._last_capture = None
        self._confirmations = 0
        self._resume_after = -math.inf
        self._lost_since = None

    def miss(self, now):
        """Stop using images immediately; older in-flight captures cannot resume."""
        if not math.isfinite(now):
            raise ValueError("Observation clock must be finite")
        self.observation = None
        self._confirmations = 0
        self._resume_after = max(self._resume_after, now)
        if self.phase in self.visual_phases and self._lost_since is None:
            self._lost_since = now

    def update_observation(self, observation: VisualObservation, now):
        """Admit one source frame. Replays and stale/future captures return False."""
        if not isinstance(observation, VisualObservation) or not math.isfinite(now):
            raise ValueError("Expected a VisualObservation and finite host monotonic time")
        if self.phase in self.terminal or self.observation_fault is not None:
            return False
        if self._source_epoch is not None and observation.epoch != self._source_epoch:
            self.observation_fault = "visual_epoch_changed"
            self.miss(now)
            return False
        if (self._last_sequence is not None and observation.sequence <= self._last_sequence
                or self._last_capture is not None and observation.captured_monotonic_s <= self._last_capture):
            return False
        if not 0 <= now - observation.captured_monotonic_s <= self.observation_ttl_s:
            return False
        self._source_epoch = observation.epoch
        self._last_sequence = observation.sequence
        self._last_capture = observation.captured_monotonic_s
        if observation.bearing_rad is None:
            self.miss(now)
            return True
        if observation.captured_monotonic_s <= self._resume_after:
            return False
        previous = self.observation
        self._confirmations = min(2, self._confirmations + 1) if (
            previous is not None and observation.captured_monotonic_s - previous.captured_monotonic_s <= self.observation_ttl_s
        ) else 1
        self.observation = observation
        return True

    def observation_ready(self, now):
        return (self.observation is not None and self._confirmations >= 2
                and 0 <= now - self.observation.captured_monotonic_s <= self.observation_ttl_s)

    def observation_status(self, now):
        """JSON-ready source identity and admission state for the caller's trace."""
        return {"epoch": self._source_epoch, "sequence": self._last_sequence,
                "captured_monotonic_s": self._last_capture,
                "bearing_rad": self.observation.bearing_rad if self.observation is not None else None,
                "ready": self.observation_ready(now), "confirmed_frames": self._confirmations,
                "loss_started_monotonic_s": self._lost_since, "fault": self.observation_fault}

    def begin_route(self, state, now):
        self.hover_origin = tuple(self.goal)
        self.approach_goal = self.target.goal_at_height(self.hover_origin[2])
        if math.dist(self.hover_origin[:2], self.approach_goal[:2]) > self.config.distance_m:
            # The inherited caller will emit the current hold setpoint. The
            # next guarded navigation tick uses normal abort/LAND handling.
            self.observation_fault = "target_map_outside_short_route"
        self.transition("ACQUIRE", now)
        self._lost_since = now
        self.miss(now)

    def navigate(self, state, now, dt):
        if self.phase == "RETREAT":
            self.advance_reference(dt, self.config.forward_speed_m_s, state.position)
            if self.reference == self.goal and self.near_goal(state):
                self.transition("SETTLE", now)
            return [self.setpoint(now)]
        if self.phase not in self.visual_phases:
            return super().navigate(state, now, dt)
        if self.observation_fault is not None:
            return self.abort(self.observation_fault, state, now)
        if not self.observation_ready(now):
            self.speed = 0.
            self.stable_since = None
            if self.phase != "ACQUIRE":
                self.transition("ACQUIRE", now)
                self.miss(now)
            if self._lost_since is None:
                self._lost_since = now
            if now - self._lost_since >= self.acquisition_timeout_s:
                return self.abort("visual_acquisition_timeout", state, now)
            return [self.setpoint(now)]
        self._lost_since = None
        if self.phase == "ACQUIRE":
            self.transition("ALIGN", now)
            return [self.setpoint(now)]
        bearing = self.observation.bearing_rad
        delta = math.atan2(math.sin(bearing - self.yaw), math.cos(bearing - self.yaw))
        limit = self.yaw_rate_rad_s * dt
        self.yaw += max(-limit, min(limit, delta))
        self.yaw = math.atan2(math.sin(self.yaw), math.cos(self.yaw))
        aligned = (yaw_error(state.yaw, bearing) <= self.alignment_rad
                   and yaw_error(self.yaw, bearing) <= self.alignment_rad)
        if self.phase == "ALIGN":
            if aligned:
                self.goal = self.approach_goal
                self.transition("APPROACH", now)
        elif self.phase == "APPROACH":
            if not aligned:
                self.transition("ALIGN", now)
            else:
                self.advance_reference(dt, self.config.forward_speed_m_s, state.position)
                if self.reference == self.goal and self.near_goal(state):
                    self.transition("OBSERVE", now)
        elif self.phase == "OBSERVE":
            self.stable_since = (now if self.stable_since is None else self.stable_since) if (
                aligned and self.near_goal(state)) else None
            if self.stable_since is not None and now - self.stable_since >= self.observe_s:
                self.goal = self.hover_origin
                self.transition("RETREAT", now)
        return [self.setpoint(now)]


def validate_visual_config(visual):
    """Require an explicit map and one same-host source; no clock mapping is inferred."""
    if not isinstance(visual, dict) or set(visual) != {"target_map", "input"}:
        raise ValueError("Visual configuration requires target_map and input")
    target, incoming = visual["target_map"], visual["input"]
    if not isinstance(target, dict) or set(target) != {"position_ned_m", "front_normal_ned", "stand_off_m"}:
        raise ValueError("Visual target map must explicitly define position, normal and stand-off")
    target = TargetMap(**target)
    if not isinstance(incoming, dict) or set(incoming) != {"bind", "peer", "source_id", "epoch", "clock_domain", "clock_epoch"}:
        raise ValueError("Visual input requires explicit endpoint, source and clock identities")
    for name in ("bind", "peer"):
        endpoint = incoming[name]
        if (not isinstance(endpoint, (tuple, list)) or len(endpoint) != 2 or endpoint[0] != "127.0.0.1"
                or type(endpoint[1]) is not int or not 1 <= endpoint[1] <= 65535):
            raise ValueError("Visual input endpoints must be explicit 127.0.0.1 UDP ports")
    if incoming["bind"][1] == incoming["peer"][1]:
        raise ValueError("Visual sender and receiver require different ports")
    if (not isinstance(incoming["source_id"], str) or not incoming["source_id"].strip()
            or len(incoming["source_id"]) > 128 or type(incoming["epoch"]) is not int or incoming["epoch"] < 0):
        raise ValueError("Visual input requires a bounded source identity and nonnegative epoch")
    if (incoming["clock_domain"] != "linux_monotonic"
            or incoming["clock_epoch"] != Path("/proc/sys/kernel/random/boot_id").read_text().strip()):
        raise ValueError("Visual acquisition clock must be this host's current Linux monotonic boot epoch")
    return target


class BearingReceiver:
    """One bounded UDP source; the mission owns freshness and reacquisition."""

    packet_fields = frozenset(("schema_version", "source_id", "epoch", "sequence", "captured_monotonic_s",
                               "bearing_rad", "clock_domain", "clock_epoch"))

    def __init__(self, visual, mission):
        target = validate_visual_config(visual)
        if not isinstance(mission, VisualMission) or mission.target != target:
            raise ValueError("Receiver map must match the visual mission")
        self.config = json.loads(json.dumps(visual["input"], allow_nan=False))
        self.mission, self.sock = mission, None
        self.received = self.accepted = self.rejected = 0
        self.last_rejection = None

    def __enter__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
            self.sock.bind(tuple(self.config["bind"]))
            self.sock.setblocking(False)
        except BaseException:
            self.sock.close()
            self.sock = None
            raise
        return self

    def __exit__(self, *_):
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    @staticmethod
    def _unique_fields(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("duplicate_packet_field")
            value[key] = item
        return value

    def poll(self):
        for _ in range(32):
            try:
                data, peer = self.sock.recvfrom(2049)
            except BlockingIOError:
                break
            self.received += 1
            try:
                if peer != tuple(self.config["peer"]) or len(data) > 2048:
                    raise ValueError("visual_peer_or_packet_size_mismatch")
                value = json.loads(data, object_pairs_hook=self._unique_fields)
                if (not isinstance(value, dict) or set(value) != self.packet_fields
                        or type(value["schema_version"]) is not int or value["schema_version"] != 1):
                    raise ValueError("visual_packet_schema_mismatch")
                if any(value[key] != self.config[key] for key in ("source_id", "clock_domain", "clock_epoch")):
                    raise ValueError("visual_source_or_clock_mismatch")
                observation = VisualObservation(**{key: value[key] for key in
                    ("bearing_rad", "captured_monotonic_s", "epoch", "sequence")})
                now = time.monotonic()
                if observation.epoch != self.config["epoch"]:
                    self.mission.observation_fault = "visual_epoch_changed"
                    self.mission.miss(now)
                    raise ValueError("visual_epoch_changed")
                if not self.mission.update_observation(observation, now):
                    raise ValueError("visual_observation_not_admitted")
                self.accepted += 1
            except (ValueError, TypeError, UnicodeError) as error:
                self.rejected += 1
                self.last_rejection = str(error)[:160]
        return {"source_id": self.config["source_id"], "received": self.received,
                "accepted": self.accepted, "rejected": self.rejected, "last_rejection": self.last_rejection,
                "observation": self.mission.observation_status(time.monotonic())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run",))
    parser.add_argument("--config", type=Path, required=True,
                        help="Enabled common mission configuration plus explicit visual map/input block")
    parser.add_argument("--execute", action="store_true", help="Explicitly enable this mission's MAVLink output")
    parser.add_argument("--output", type=Path, required=True, help="New directory for shared mission summary/trace")
    args = parser.parse_args()
    try:
        config, settings = load_config(args.config, extra_sections=("visual",))
        target = validate_visual_config(config.get("visual"))
        if not (args.execute and config["execution_enabled"]):
            raise ValueError("run requires --execute AND execution_enabled=true")
        from first_flight_identity import validate_profile
        from first_flight_mavlink import operate
        validate_profile(config.get("admission"), settings, visual=config["visual"])
        mission = VisualMission(settings, target)
        with BearingReceiver(config["visual"], mission) as receiver:
            result = operate(config, settings, execute=True, output=args.output,
                             mission=mission, before_step=receiver.poll)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["passed"] else 1
    except (ValueError, TypeError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
