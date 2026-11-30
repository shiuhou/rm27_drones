"""One loopback-only PX4 roll-rate diagnostic through the shared flight lifecycle.

Predetermined small rate pulses isolate the rate/plant response. They do not
consume Non-RL references, estimate a transport delay, or qualify a trajectory.
"""

import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

from first_flight import Mission, RateHandover, load_config


PRESET = "balanced_roll_0p1_2p6s"
DURATION_S = 2.6
AMPLITUDE_RAD_S = .1
MAX_ENTRY_TILT_DEG = .5
MAX_ENTRY_SPEED_M_S = .03
SEGMENTS = ((0., .25, 0.), (.25, .65, .1), (.65, 1.45, -.1),
            (1.45, 1.85, .1), (1.85, 2.6, 0.))
SCORE_GATES = dict(plateau_transient_exclusion_s=.2, plateau_rmse_rad_s_max=.05,
                   require_correct_plateau_mean_sign=True, transition_half_response_s_max=.4,
                   terminal_window_s=[2.1, 2.6], terminal_rms_rad_s_max=.05,
                   measurement="Independent ULog native rates-setpoint/gyro clock; no host-clock delay fit")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read_json(path, expected, limit):
    path = Path(path).resolve()
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Rate diagnostic input identity mismatch: {path}")
    return json.loads(raw), {"path": str(path), "sha256": expected}


def validate_rate_response_config(config, settings=None):
    required = {"preset", "aircraft_registry", "aircraft_registry_sha256", "plant_metadata_sha256",
                "mass_kg", "maximum_collective_N", "px4_control_sha256"}
    if not isinstance(config, dict) or set(config) != required or config["preset"] != PRESET:
        raise ValueError("Rate response requires the explicit balanced_roll_0p1_2p6s preset and pinned model")
    for name in ("aircraft_registry_sha256", "plant_metadata_sha256", "px4_control_sha256"):
        value = config[name]
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ValueError("Rate response input hashes must be lowercase SHA256")
    if not isinstance(config["aircraft_registry"], str) or not config["aircraft_registry"]:
        raise ValueError("Rate response requires an explicit aircraft registry path")
    for name in ("mass_kg", "maximum_collective_N"):
        if type(config[name]) not in (int, float) or not math.isfinite(config[name]) or config[name] <= 0:
            raise ValueError("Rate response model values must be finite and positive")
    registry, registry_receipt = _read_json(config["aircraft_registry"], config["aircraft_registry_sha256"], 65536)
    metadata, metadata_receipt = _read_json(Path(registry_receipt["path"]).parent / registry["plant_metadata"],
                                          config["plant_metadata_sha256"], 131072)
    if (registry["aircraft"], registry["release"], registry["mujoco_proxy"], registry["body_axes"],
            registry["mass_kg"], metadata["mass_kg"], config["mass_kg"]) != (
            "ASM2", "1.0.0", "0.1.0", "FLU", .142, .142, .142):
        raise ValueError("Rate response requires the registered ASM2 142 g aircraft")
    maximum = 4 * metadata["max_rotor_thrust_N"]
    if not math.isclose(config["maximum_collective_N"], maximum, rel_tol=0, abs_tol=1e-12):
        raise ValueError("Rate response collective mapping differs from the registered actuators")
    from rm27_px4_sitl import control
    if sha(control.__file__) != config["px4_control_sha256"]:
        raise ValueError("Rate response PX4 adapter identity mismatch")
    if settings is not None and (settings.height_m != 1 or settings.distance_m != 0 or settings.rate_hz != 50
                                 or settings.max_tilt_deg != 20 or settings.max_tracking_error_m != .6):
        raise ValueError("Rate diagnostic requires 1 m hover, no translation route, 50 Hz and unchanged 20 degree/0.6 m guards")
    return dict(registry=registry_receipt, plant_metadata=metadata_receipt,
                px4_control={"path": str(Path(control.__file__).resolve()), "sha256": config["px4_control_sha256"]},
                mass_kg=.142, maximum_collective_N=maximum)


def desired_roll_rate(elapsed_s):
    if not math.isfinite(elapsed_s) or elapsed_s < 0:
        raise ValueError("Rate diagnostic time must be finite and nonnegative")
    for start, end, value in SEGMENTS:
        if start <= elapsed_s < end:
            return value
    return 0.


class RateResponseMission(Mission):
    """Reuse takeoff, hold, health, takeover, SETTLE and LAND from Mission."""

    def __init__(self, settings, config, *, system):
        from rm27_px4_sitl.control import ForceMapping, PX4Adapter

        super().__init__(settings)
        self.response_config = deepcopy(config)
        self.model_receipt = validate_rate_response_config(config, settings)
        self.adapter = PX4Adapter(ForceMapping(config["maximum_collective_N"]), target_system=system)
        self.rate_thrust_limit_rad_s = AMPLITUDE_RAD_S
        self.handover = None
        self.entry = self.pulse_entry = None
        self.collective_force_N = None
        self.pulse_started_monotonic_s = self.pulse_finished_monotonic_s = None
        self.neutral_commands = self.pulse_commands = 0
        self.last_desired = None
        self.inputs = [self.model_receipt[name] for name in ("registry", "plant_metadata", "px4_control")]
        self.inputs.append({"path": str(Path(__file__).resolve()), "sha256": sha(__file__)})

    def _entry_state(self, state, now):
        tilt_deg, speed = math.degrees(state.tilt), math.dist(state.velocity, (0., 0., 0.))
        if not math.isfinite(tilt_deg) or not 0 <= tilt_deg <= MAX_ENTRY_TILT_DEG:
            raise ValueError("entry_tilt_exceeds_0p5_deg")
        if not math.isfinite(speed) or speed > MAX_ENTRY_SPEED_M_S:
            raise ValueError("entry_speed_exceeds_0p03_m_s")
        return dict(host_monotonic_s=now, position_ned_m=list(state.position), velocity_ned_m_s=list(state.velocity),
                    tilt_deg=tilt_deg, speed_m_s=speed, epoch=state.epoch,
                    source="PX4 mission telemetry; no truth input")

    def begin_route(self, state, now):
        self.transition("RATE_HANDOVER", now)

    def _rate_action(self, roll, now):
        action = SimpleNamespace(body_rates_flu_rad_s=(roll, 0., 0.), collective_force_N=self.collective_force_N)
        # This predetermined-setpoint diagnostic declares no acquisition time.
        # PX4 1.17 ignores this field for SET_ATTITUDE_TARGET; offline scoring
        # uses the logged native rate-setpoint publication and gyro sample stamps.
        packet = self.adapter.packet(action, 0.)
        self.last_desired = [packet[name] for name in ("body_roll_rate", "body_pitch_rate", "body_yaw_rate")]
        if self.phase == "RATE_HANDOVER":
            self.neutral_commands += 1
        else:
            self.pulse_commands += 1
        return {"kind": "body_rates", "packet": packet, "issued_s": now,
                "expires_s": now + 2 / self.config.rate_hz}

    def navigate(self, state, now, dt):
        try:
            if self.phase == "RATE_HANDOVER":
                if self.handover is None:
                    self.entry = self._entry_state(state, now)
                    self.handover = RateHandover(self.config, state, now)
                    self.collective_force_N = self.response_config["mass_kg"] * 9.81 / math.cos(state.tilt)
                if self.handover.first_rate_issued_s is None:
                    self.handover.mark_issued(now)
                elif self.handover.check(state, now):
                    # Entry quality must still hold after the asynchronous
                    # control-layer change, before the pulse clock starts.
                    self.pulse_entry = self._entry_state(state, now)
                    self.pulse_started_monotonic_s = now
                    self.transition("RATE_RESPONSE", now)
                return [self._rate_action(0., now)]
            if self.phase == "RATE_RESPONSE":
                self.handover.check(state, now)
                elapsed = now - self.pulse_started_monotonic_s
                if now >= self.pulse_started_monotonic_s + DURATION_S:
                    self.pulse_finished_monotonic_s = now
                    self.last_desired = None
                    self.reference = self.goal
                    self.transition("SETTLE", now)
                    return [self.setpoint(now)]
                return [self._rate_action(desired_roll_rate(elapsed), now)]
            return super().navigate(state, now, dt)
        except ValueError as error:
            return self.abort("rate_response:" + str(error), state, now)

    def diagnostic(self):
        elapsed = None if self.pulse_started_monotonic_s is None else self.last_tick - self.pulse_started_monotonic_s
        return dict(phase=self.phase, pulse_elapsed_s=elapsed, desired_body_rates_frd_rad_s=self.last_desired,
                    collective_force_N=self.collective_force_N,
                    handover=None if self.handover is None else self.handover.receipt())

    def summary(self):
        try:
            unchanged = all(sha(item["path"]) == item["sha256"] for item in self.inputs)
        except OSError:
            unchanged = False
        return dict(scope="PREDETERMINED_RATE_RESPONSE_NOT_SAVED_REFERENCE_OR_FIRST_FLIGHT_QUALIFICATION",
                    config=self.response_config, inputs=self.inputs, sources_unchanged=unchanged,
                    waveform=dict(preset=PRESET, duration_s=DURATION_S, rate_hz=self.config.rate_hz,
                        segments=[dict(start_s=start, end_s=end, roll_rate_rad_s=value) for start,end,value in SEGMENTS],
                        pitch_rate_rad_s=0., yaw_rate_rad_s=0., clock="mission_host_monotonic_after_rate_handover"),
                    score_gates=deepcopy(SCORE_GATES),
                    entry_limits=dict(max_tilt_deg=MAX_ENTRY_TILT_DEG, max_speed_m_s=MAX_ENTRY_SPEED_M_S),
                    entry=self.entry, pulse_entry=self.pulse_entry,
                    handover=None if self.handover is None else self.handover.receipt(),
                    pulse_started_monotonic_s=self.pulse_started_monotonic_s,
                    pulse_finished_monotonic_s=self.pulse_finished_monotonic_s,
                    neutral_commands=self.neutral_commands, pulse_commands=self.pulse_commands,
                    collective_force_N=self.collective_force_N,
                    collective_semantics="Fixed mass*9.81/cos(entry tilt); no rate-dependent or altitude feedback",
                    packet_time_boot_ms=0, packet_time_semantics="UNSPECIFIED; not an acquisition or synchronized issue timestamp",
                    response_assessment="NOT_RUN_BY_CONTROLLER; independent native-clock ULog assessment required")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run",))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        config, settings = load_config(args.config, extra_sections=("rate_response",))
        if not args.execute or not config["execution_enabled"]:
            raise ValueError("run requires --execute AND execution_enabled=true")
        mission = RateResponseMission(settings, config.get("rate_response"), system=config["link"]["system"])
        from first_flight_mavlink import operate
        result = operate(config, settings, execute=True, output=args.output, mission=mission)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["passed"] else 1
    except (ValueError, TypeError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
