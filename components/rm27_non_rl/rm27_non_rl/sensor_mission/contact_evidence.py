"""Opt-in IMU contact evidence, not a force sensor or authoritative scorer.

A causal motor-lag prediction removes commanded specific force. A residual near
an estimated plate crossing is evidence consistent with contact, never proof of
pad identity or exact physical dwell. Signal gaps/saturation invalidate impulse.
"""

from dataclasses import dataclass
import math
import numpy as np


@dataclass(frozen=True)
class ContactEvidenceConfig:
    event_policy: str = "legacy"
    mass_kg: float = 0.142
    motor_tau_s: float = 0.04
    max_imu_gap_s: float = 0.006
    acceleration_threshold_m_s2: float = 5.0
    motor_force_uncertainty_n: float = 0.2
    near_plane_m: float = 0.05
    event_end_quiet_s: float = 0.020
    accel_range_m_s2: float = 16 * 9.81


class ContactEvidence:
    def __init__(self, config=ContactEvidenceConfig()):
        self.config = config
        if config.event_policy not in {"legacy", "signal_window"}:
            raise ValueError("INVALID_EVENT_POLICY")
        values = np.asarray([v for k, v in vars(config).items() if k != "event_policy"], float)
        if not np.isfinite(values).all() or np.any(values <= 0):
            raise ValueError("INVALID_CONTACT_EVIDENCE_CONFIG")
        self.last = None
        self.predicted_thrust = config.mass_kg * 9.81
        self.active = None
        self.events = []
        self.model_requalify_s = 0.0

    def update(
        self,
        t,
        acceleration_frd,
        held_collective_n,
        normal_frd,
        estimated_pad_gap_m,
        *,
        geometry_valid,
        imu_saturated=False,
        rail_count=0,
    ):
        c = self.config
        a = np.asarray(acceleration_frd, float)
        n = np.asarray(normal_frd, float)
        if (
            a.shape != (3,)
            or n.shape != (3,)
            or not np.isfinite(np.r_[t, a, n, held_collective_n]).all()
            or held_collective_n < 0
            or abs(np.linalg.norm(n) - 1) > 1e-4
        ):
            raise ValueError("INVALID_CONTACT_SENSOR_INPUT")
        if self.last is None:
            self.last = float(t)
            return dict(status="INITIALIZING", physical_contact_duration_s=None)
        dt = t - self.last
        if dt <= 0:
            raise ValueError("IMU_TIME_NOT_INCREASING")
        self.last = float(t)
        if dt > c.max_imu_gap_s:
            if self.active is not None:
                self.active["integral_valid"] = False
                if "rail_count" in self.active:
                    self.active["rail_support"] = False
            self.predicted_thrust = float(held_collective_n)
            self.model_requalify_s = 5 * c.motor_tau_s
            return dict(status="UNKNOWN_IMU_GAP", physical_contact_duration_s=None)
        decay = math.exp(-dt / c.motor_tau_s)
        previous = self.predicted_thrust
        self.predicted_thrust = decay * previous + (1 - decay) * held_collective_n
        # Mean of a first-order motor response over this IMU window.
        mean_thrust = held_collective_n + (previous - held_collective_n) * c.motor_tau_s * (1 - decay) / dt
        residual = a - np.array([0, 0, -mean_thrust / c.mass_kg])
        normal_acceleration = float(n @ residual)
        saturated = imu_saturated or bool(np.any(abs(a) >= c.accel_range_m_s2))
        near = (
            geometry_valid and np.isfinite(estimated_pad_gap_m) and abs(estimated_pad_gap_m) <= c.near_plane_m
        )
        self.model_requalify_s = max(0.0, self.model_requalify_s - dt)
        excess = normal_acceleration > c.acceleration_threshold_m_s2 + c.motor_force_uncertainty_n / c.mass_kg
        detected = self.model_requalify_s == 0 and near and excess and not saturated
        if rail_count:
            from .clipped_release import CLASS

            count = self.active.get("rail_count", 0) if self.active else 0
            if (rail_count != count + 1 or rail_count > 2 or not imu_saturated or not near or not excess
                    or self.model_requalify_s or c.event_policy != "signal_window"
                    or abs(dt - .004) > 1e-8 or abs(a[2] + c.accel_range_m_s2) > .001
                    or self.events or (self.active and (not self.pending_geometry
                        or not self.active.get("rail_support", self.active["integral_valid"])))):
                raise ValueError("INVALID_RAIL_EVIDENCE")
        if detected or rail_count:
            had_signal = self.active is not None
            if self.active is None:
                self.pending_impulse = 0.0
                self.pending_geometry = True
                self.active = dict(
                    first_window_start_s=t - dt,
                    last_residual_s=t,
                    residual_impulse_n_s=0.0,
                    integral_valid=True,
                    classification="CONTACT_CONSISTENT_IMU_EVENT",
                    pad_identity="UNKNOWN",
                    physical_contact_duration_s=None,
                )
            self.active["last_residual_s"] = t
            if rail_count:
                self.active.update(classification=CLASS, integral_valid=False, residual_impulse_n_s=None,
                                   rail_count=rail_count, rail_support=True,
                                   clean_signal=self.active.get("clean_signal", had_signal))
        if self.active is not None:
            impulse = c.mass_kg * max(0.0, normal_acceleration) * dt
            if "rail_count" in self.active:
                # Never integrate through a rail. A separate, clean positive
                # residual and contiguous geometry are mandatory before rejoin.
                self.active["rail_support"] &= bool(geometry_valid and (not saturated or rail_count)
                                                    and (not excess or near) and abs(dt - .004) <= 1e-8)
                self.active["quiet_geometry_valid"] = self.active["rail_support"]
                self.active["clean_signal"] |= bool(detected)
            elif c.event_policy == "legacy":
                self.active["integral_valid"] &= bool(not saturated and geometry_valid)
                self.active["residual_impulse_n_s"] += impulse
            else:
                # Support runs from the first through the last detected sample.
                # Do not integrate the quiet interval used to confirm closure.
                # If another peak arrives the intervening samples belong to the
                # signal too, so any geometry loss between peaks invalidates it.
                self.pending_impulse += impulse
                self.pending_geometry &= bool(geometry_valid)
                self.active["integral_valid"] &= bool(not saturated and (not excess or near))
                self.active["quiet_geometry_valid"] = self.pending_geometry
                if detected:
                    self.active["integral_valid"] &= self.pending_geometry
                    self.active["residual_impulse_n_s"] += self.pending_impulse
                    self.pending_impulse = 0.0
                    self.pending_geometry = True
                    self.active["quiet_geometry_valid"] = True
            if t - self.active["last_residual_s"] >= c.event_end_quiet_s:
                event = dict(
                    self.active,
                    observed_signal_span_s=self.active["last_residual_s"]
                    - self.active["first_window_start_s"],
                    closed_s=t,
                )
                if not event["integral_valid"]:
                    event["residual_impulse_n_s"] = None
                self.events.append(event)
                self.active = None
        return dict(
            status=(
                "UNKNOWN_MOTOR_RESYNC"
                if self.model_requalify_s > 0
                else (
                    "UNKNOWN_SATURATED"
                    if saturated
                    else ("CONTACT_CONSISTENT" if detected else "NO_IMPULSE_EVIDENCE")
                )
            ),
            normal_residual_m_s2=normal_acceleration,
            geometry_valid=bool(near),
            physical_contact_duration_s=None,
        )


def recovery_observed(t, stop_s, separated_s, gap, speed, tilt_deg, rate, error):
    """Sensor-inferred hold eligibility; current clearance must persist."""
    return bool(
        stop_s is not None
        and t >= stop_s
        and separated_s is not None
        and t > separated_s
        and gap >= 0.03
        and speed <= 0.10
        and tilt_deg <= 10
        and rate <= math.radians(30)
        and error <= 0.10
    )
