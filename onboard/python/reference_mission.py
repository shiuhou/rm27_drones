"""Loopback SITL probe of a saved reference through PX4 body-rate control.

The existing Mission owns takeoff, health checks, takeover, abort and landing.
Only the explicit REFERENCE phase consumes the unchanged Non-RL tracker. This
does not reproduce its original motor allocation, contact or recovery history.
"""
import argparse
from collections import deque
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

from first_flight import Mission, RateHandover, load_config
from first_flight_identity import digest_json
from reference_tracking import (RATE_ADAPTER_PROFILE, SavedReferenceTracker, load_candidate,
                                prepare_rate_adapter, rate_adapter_model_identity)
from runtime_adapters import vehicle_from_monitor
from runtime_contracts import Status, Timestamp, contract_to_dict, timestamp_age


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_rate_adapter_config(config, candidate):
    identity = rate_adapter_model_identity(candidate)
    if (not isinstance(config, dict) or set(config) != {"profile", "model_sha256", "model_identity"}
            or config["profile"] != RATE_ADAPTER_PROFILE or config["model_identity"] != identity
            or config["model_sha256"] != digest_json(identity)):
        raise ValueError("Reference rate adapter requires the pinned roll model profile and identity")


def validate_reference_config(config):
    required = {"candidate_dir", "expected_trace_sha256", "aircraft_registry", "timesync",
                "displacement_saved_m", "motion_duration_s", "hold_duration_s", "position_tolerance_m",
                "px4_control_sha256", "rate_adapter"}
    if not isinstance(config, dict) or set(config) != required:
        raise ValueError("Reference probe requires complete pinned candidate, geometry and clock configuration")
    from timesync import ClockSync
    ClockSync(config["timesync"])
    candidate = load_candidate(config["candidate_dir"], expected_trace_sha256=config["expected_trace_sha256"],
                               aircraft_registry=config["aircraft_registry"])
    validate_rate_adapter_config(config["rate_adapter"], candidate)
    displacement = config["displacement_saved_m"]
    if (not isinstance(displacement, list) or len(displacement) != 3 or
            any(type(v) not in (int, float) or not math.isfinite(v) for v in displacement) or
            math.dist(displacement, candidate.receipt["displacement_saved_m"]) > 1e-10 or
            config["motion_duration_s"] != candidate.motion_duration_s or
            config["hold_duration_s"] != candidate.hold_duration_s or
            config["position_tolerance_m"] != candidate.config["post_recovery_continuation"]["target_tolerance_m"]):
        raise ValueError("Declared route and tolerance differ from the saved candidate")
    from rm27_px4_sitl import control
    if config["px4_control_sha256"] != sha(control.__file__):
        raise ValueError("PX4 control adapter identity mismatch")
    return candidate


class ReferenceMission(Mission):
    """Position hover, confirmed rate handover, saved reference, settle and LAND."""

    def __init__(self, settings, candidate, *, system, rate_adapter_config, host_epoch=None):
        from rm27_px4_sitl.control import ForceMapping, PX4Adapter
        from rm27_px4_sitl import control

        super().__init__(settings)
        self.candidate = candidate
        validate_rate_adapter_config(rate_adapter_config, candidate)
        self.rate_adapter_config = deepcopy(rate_adapter_config)
        # Build the fixed reference-only feedforward before opening a transport,
        # never during the armed handover or the first reference control tick.
        self.prepared_adapter = prepare_rate_adapter(candidate,
            profile=self.rate_adapter_config["profile"],
            expected_model_sha256=self.rate_adapter_config["model_sha256"], rate_hz=settings.rate_hz)
        self.host_epoch = host_epoch or Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        self.rate_thrust_limit_rad_s = candidate.rate_limit
        self.adapter = PX4Adapter(ForceMapping(candidate.maximum_collective_N), target_system=system)
        self.control_path, self.control_hash = control.__file__, sha(control.__file__)
        self.tracker = self.native = None
        self.native_input = None
        self._native_decision_state = self._native_decision_stamp = None
        self.native_reason = "native_state_unavailable"
        self.native_age_bounds = (None, None)
        self._native_buffer = deque(maxlen=math.ceil(candidate.config["max_observation_age_s"] * settings.rate_hz) + 2)
        self._native_identity = self._native_latest_ns = None
        self.native_state_failure = None
        self.rate_handover = self.handover_action = None
        self.handover_command_count = 0
        self.route_started_s = self.route_finished_s = None
        self.command_count = 0

    def observe(self, status, now_ns):
        self._native_decision_state = self._native_decision_stamp = None
        latest = self.native_input = vehicle_from_monitor(status, host_clock_epoch=self.host_epoch)
        self.native = None
        self.native_reason = "native_state_unavailable"
        self.native_age_bounds = (None, None)
        if latest is None:
            self._native_buffer.clear()
            return
        identity = (latest.source.id, latest.source.epoch, latest.source.kind, latest.frame,
                    latest.angular_velocity_frame, latest.estimator_id, latest.stamp.clock_domain,
                    latest.stamp.clock_epoch, latest.stamp.semantic)
        changed = self._native_identity is not None and identity != self._native_identity
        same_source = identity == self._native_identity
        reversed_time = same_source and latest.stamp.timestamp_ns < self._native_latest_ns
        new_sample = not same_source or latest.stamp.timestamp_ns > self._native_latest_ns
        if new_sample:
            self._native_identity, self._native_latest_ns = identity, latest.stamp.timestamp_ns
        evaluation = Timestamp(now_ns, "linux_monotonic", self.host_epoch, "reference_state_evaluation")
        _, minimum, maximum, error = timestamp_age(latest.stamp, evaluation)
        self.native_age_bounds = (minimum, maximum)
        if latest.validity is not Status.VALID:
            self.native_reason = latest.reason or "native_state_invalid"
        elif latest.frame != "local_ned":
            self.native_reason = "native_frame_unregistered"
        elif latest.angular_velocity_frame != "body_frd" or latest.angular_velocity_rad_s is None:
            self.native_reason = "native_body_rate_unavailable"
        elif error not in (None, "clock_uncertainty_reaches_future"):
            self.native_reason = error
        elif changed:
            self.native_reason = "native_source_or_clock_changed"
        elif reversed_time:
            self.native_reason = "native_time_reversed"
        elif maximum > self.candidate.config["max_observation_age_s"]:
            self.native_reason = "native_state_expired"
        else:
            self.native_reason = None
        if self.native_reason is not None:
            self._native_buffer.clear()
            return
        # Only future uncertainty may wait. Keep each immutable sample's first
        # proof; other telemetry or a renewed mapping cannot renew its expiry.
        if new_sample:
            self._native_buffer.append(latest)
        self.native_reason = "native_state_not_new"
        for index, observed in enumerate(reversed(self._native_buffer)):
            _, minimum, maximum, error = timestamp_age(observed.stamp, evaluation)
            if index == 0:
                self.native_reason = error or "native_state_expired"
                self.native_age_bounds = (minimum, maximum)
            if error is None and maximum <= self.candidate.config["max_observation_age_s"]:
                self.native, self.native_reason = observed, None
                self.native_age_bounds = (minimum, maximum)
                return

    def begin_route(self, state, now):
        from rm27_contact_physics.teacher_interface import RateThrust

        self.rate_handover = RateHandover(self.config, state, now)
        force = self.candidate.metadata["mass_kg"] * self.candidate.metadata["gravity_m_s2"] / math.cos(state.tilt)
        self.handover_action = RateThrust((0., 0., 0.), force)
        self.transition("RATE_HANDOVER", now)

    def _start_reference(self, now):
        self.tracker = SavedReferenceTracker(self.candidate, hover_goal_ned_m=self.goal,
            initial_yaw_rad=self.yaw, start_host_s=now, rate_hz=self.config.rate_hz,
            prepared_adapter=self.prepared_adapter)
        self.route_started_s = now
        self.goal = tuple(self.tracker.reference_ned(now + self.candidate.duration_s)[0])
        self.transition("REFERENCE", now)

    def navigate(self, state, now, dt):
        if self.phase not in ("RATE_HANDOVER", "REFERENCE"):
            try:
                return super().navigate(state, now, dt)
            except (ValueError, TypeError) as error:
                return self.abort("reference_control:" + str(error), state, now)
        # Recheck at the control decision; observe() is not an age renewal.
        reason, bounds = self.native_reason, self.native_age_bounds
        decision_stamp = Timestamp(round(now * 1e9), "linux_monotonic", self.host_epoch,
                                   "reference_control_decision")
        # Retain this tick's selected immutable input, including neutral handover.
        # Diagnostics must not rebuild it from a later receipt or clock mapping.
        self._native_decision_state, self._native_decision_stamp = self.native, decision_stamp
        if reason is None:
            _, minimum, maximum, error = timestamp_age(self.native.stamp, decision_stamp)
            bounds = (minimum, maximum)
            self.native_age_bounds = bounds
            if error is not None or maximum > self.candidate.config["max_observation_age_s"]:
                reason = error or "native_state_expired"
        if reason is not None:
            evaluated = self.native or (self._native_buffer[-1] if self._native_buffer else self.native_input)
            self.native_state_failure = dict(reason=reason, decision_monotonic_s=now, age_bounds_s=bounds,
                input_stamp=None if self.native_input is None else contract_to_dict(self.native_input.stamp),
                evaluated_stamp=None if evaluated is None else contract_to_dict(evaluated.stamp))
            return self.abort("reference_state:" + reason, state, now)
        try:
            released = self.rate_handover.check(state, now)
            if self.phase == "RATE_HANDOVER":
                if released:
                    self._start_reference(now)
                else:
                    packet = self.adapter.packet(self.handover_action, self.native.stamp.timestamp_ns / 1e9)
                    # operate() dispatches this action before receiving again;
                    # a send failure aborts before another mission decision.
                    self.rate_handover.mark_issued(now)
                    self.handover_command_count += 1
                    return [{"kind": "body_rates", "packet": packet, "issued_s": now,
                             "expires_s": now + 2 / self.config.rate_hz}]
            if now - self.route_started_s >= self.candidate.duration_s:
                self.reference = self.goal
                self.route_finished_s = now
                self.transition("SETTLE", now)
                return [self.setpoint(now)]
            self.reference = tuple(self.tracker.reference_ned(now)[0])
            action = self.tracker.command(self.native, now, decision_stamp=decision_stamp,
                                          native_age_bounds_s=bounds)
            packet = self.adapter.packet(action, self.native.stamp.timestamp_ns / 1e9)
        except (ValueError, TypeError) as error:
            return self.abort("reference_control:" + str(error), state, now)
        self.command_count += 1
        return [{"kind": "body_rates", "packet": packet, "issued_s": now,
                 "expires_s": now + 2 / self.config.rate_hz}]

    def diagnostic(self):
        return {"native_error": self.native_reason, "native_age_bounds_s": self.native_age_bounds,
                "native_input_timestamp_ns": None if self.native_input is None else self.native_input.stamp.timestamp_ns,
                "native_selected_timestamp_ns": None if self.native is None else self.native.stamp.timestamp_ns,
                "native_selected_state": contract_to_dict(self._native_decision_state),
                "decision_stamp": contract_to_dict(self._native_decision_stamp),
                "native_buffer_count": len(self._native_buffer),
                "rate_handover_status": (None if self.rate_handover is None else
                                         "RELEASED" if self.rate_handover.released is not None else "WAIT"),
                "tracking": None if self.phase != "REFERENCE" or self.tracker is None else self.tracker.last_diagnostic}

    def summary(self):
        inputs = [self.candidate.receipt[name] for name in
                  ("trace", "config", "identity", "aircraft_registry", "plant_metadata")]
        inputs.extend(self.candidate.receipt["sources"].values())
        inputs.append({"path": self.control_path, "sha256": self.control_hash})
        try:
            unchanged = all(sha(item["path"]) == item["sha256"] for item in inputs)
        except OSError:
            unchanged = False
        return {"scope": "SAVED_REFERENCE_THROUGH_PX4_NOT_CONTACT_REPLAY", "candidate": self.candidate.receipt,
                "rate_adapter": self.rate_adapter_config,
                "registration": None if self.tracker is None else self.tracker.receipt,
                "route_started_monotonic_s": self.route_started_s,
                "route_finished_monotonic_s": self.route_finished_s, "body_rate_commands": self.command_count,
                "rate_handover": None if self.rate_handover is None else self.rate_handover.receipt(),
                "handover_body_rate_commands": self.handover_command_count,
                "handover_collective_force_N": None if self.handover_action is None else self.handover_action.collective_force_N,
                "native_state_failure": self.native_state_failure,
                "maximum_collective_N": self.candidate.maximum_collective_N,
                "px4_control_source": {"path": self.control_path, "sha256": self.control_hash},
                "sources_unchanged": unchanged,
                "reference_tracking_assessment": "NOT_RUN_BY_CONTROLLER; independent fixture required"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run",))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        config, settings = load_config(args.config, extra_sections=("reference",))
        if not args.execute or not config["execution_enabled"]:
            raise ValueError("run requires --execute AND execution_enabled=true")
        candidate = validate_reference_config(config.get("reference"))
        from first_flight_mavlink import operate
        mission = ReferenceMission(settings, candidate, system=config["link"]["system"],
                                   rate_adapter_config=config["reference"]["rate_adapter"])
        result = operate(config, settings, execute=True, output=args.output, mission=mission)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["passed"] else 1
    except (ValueError, TypeError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
