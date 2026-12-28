"""Stationary start and initial lift in local coordinates. Workstation fixture only."""
import math
import numpy as np

from rm27_contact_physics.control import Septic
from rm27_contact_physics.model import VehicleEstimate
from rm27_non_rl.asm2_contact_control import ApproachTracker, Reference
from .flight_observer import RELEASE_TICK
from .scene import STEP

ZERO = np.zeros(3)
RELEASE = RELEASE_TICK*STEP*1e-9


def segment(now, p, v, target, duration, end_velocity=ZERO):
    return Reference(Septic((p, v, ZERO, ZERO), (target, end_velocity, ZERO, ZERO), duration), now)


def state_at(t, estimate):
    return VehicleEstimate(estimate["p"], estimate["v"], estimate["R"], estimate["omega"], t,
                           source=estimate["source"])


class Departure:
    """Reuses the Non-RL model-based motor tracker in an isolated development experiment."""

    def __init__(self, metadata, config):
        self.cfg = config
        self.tracker = ApproachTracker(metadata, config)
        self.tracker.expected_activation[:] = 0.
        self.ref = segment(RELEASE, ZERO, ZERO, np.array([0., 0., .46]), 1.35)
        self.phase = "PARKED"
        self.stop = None
        self.history = []

    def check(self, t, state):
        if not np.isfinite(np.r_[state.position, state.velocity, state.rotation.ravel(), state.omega_body]).all():
            return "NONFINITE_SENSOR"
        if (state.source == "inertial_start" and t >= RELEASE+2.):
            return "OPENVINS_NO_CURRENT_CORRECTION"
        if np.linalg.norm(state.velocity) > self.cfg["maximum_speed_m_s"]:
            return "ESTIMATE_SPEED_LIMIT"
        if state.rotation[2, 2] < math.cos(math.radians(self.cfg["maximum_tilt_deg"])):
            return "ESTIMATE_TILT_LIMIT"
        if np.linalg.norm(state.omega_body) > self.cfg["maximum_rate_rad_s"]:
            return "ESTIMATE_RATE_LIMIT"
        if state.position[2] < -1.4 or state.position[2] > 1.2:
            return "LOCAL_HEIGHT_ENVELOPE"
        return None

    def route(self, state, packet, estimate, status):
        t = state.timestamp
        self.phase = "LIFT" if t < self.ref.end else "HOVER"
        if self.phase == "HOVER":
            self.history.append((t, np.linalg.norm(state.position-self.ref.at(t)[0]),
                                 np.linalg.norm(state.velocity), state.rotation[2, 2],
                                 np.linalg.norm(state.omega_body), status["usable"]))
        if t >= RELEASE+3.:
            self.stop = "PILOT_FINISHED"

    def command(self, packet, estimate, status):
        t = packet.index*STEP*1e-9
        if packet.index < RELEASE_TICK:
            return np.zeros(4), {}
        if estimate is None:
            self.stop = "STALE_OR_LOST_VISUAL_STATE"
        else:
            state = state_at(t, estimate)
            self.stop = self.check(t, state)
            if not self.stop:
                self.route(state, packet, estimate, status)
        if self.stop:
            return None, {}
        action, motors, clipped = self.tracker.command(state, self.ref, t)
        return motors, dict(pvaj=self.ref.at(t), ctbr=[action.collective_force_N, *action.body_rates_flu_rad_s],
                            clipped=clipped)


def ready(history):
    """Same limits as approach_v2's 0.5 s handoff, checked on the estimate only."""
    last = history[-101:]
    return bool(len(last) == 101 and last[-1][0]-last[0][0] >= .5-1e-8
                and all(p <= .10 and v <= .10 and z >= math.cos(math.radians(10)) and w <= .5 and valid
                        for _, p, v, z, w, valid in last))
