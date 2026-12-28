"""Isolated workstation perception exercise. No simulator, flight link or truth lookup.

The parked heading and a rough corridor length are priors. A measured lamp
can qualify the departure heading only. A *separate*, recent sequence of
fixed graphics is required before undertaking a plate-relative manoeuvre.
"""
import math
from time import perf_counter_ns

import numpy as np

from rm27_contact_physics.model import TargetState
from rm27_non_rl.asm2_contact_control import (
    LocalRecoveryReference, Observation, clearance_limited_recovery, plan_reference, recovery_reference,
)
from rm27_non_rl.sensor_mission.contact_evidence import ContactEvidence, ContactEvidenceConfig
from .departure import Departure, RELEASE, ZERO, ready, segment
from .scene import GRAVITY, STEP

FRD = np.diag([1., -1., -1.])
STAGE = np.array([-.335, 0., .155])
ENTER = np.array([.26, 0., -.07])
CRUISE_GOAL = np.array([11.78, 0., -.36])
HOLD_TOLERANCE = .04
RETURN = np.array([-.06, 0., .035])


def level_release_accel(normal):
    # A normal thrust of g/n_z avoids downward acceleration while the thrust
    # axis is still aligned with the surface. Subtract gravity along that axis.
    z = normal[2]
    if not .75 < z <= 1. or abs(np.linalg.norm(normal)-1.) > 1e-6:
        raise ValueError("invalid release normal")
    return float(GRAVITY[2]*(1./z-z))


def braking_clearance(state, center, normal, radius, max_accel):
    """Conservative plane clearance over one 30 ms braking interval.

    Bound any attitude by the sphere enclosing the registered vertices.
    Include inward translation and worst-direction acceleration. This is
    estimate-side gating only, never physical separation evidence.
    """
    horizon = .030
    inward = max(0., -state.velocity@normal)
    return (state.position-center)@normal-radius-inward*horizon-.5*max_accel*horizon**2


def rotation_lead(values, previous_force, previous_rate, dt, tracker):
    """Differentiate the admitted direction only. Never change its gap or tilt."""
    p, v, a, _ = values
    force = a+GRAVITY
    rate = np.cross(previous_force, force) / (dt*np.linalg.norm(previous_force)*np.linalg.norm(force))
    # Reserve the entire feedback envelope and smooth the discrete arc choices
    # over the existing motor horizon. A correction may still use the full cap.
    bound = tracker.rate_limit-tracker.correction_limit
    if not bound > 0:
        raise ValueError("no room for an angular lead")
    rate *= bound/max(bound, np.linalg.norm(rate))
    lead = previous_rate+dt/(dt+tracker.motor_horizon)*(rate-previous_rate)
    return (p, v, a, np.cross(lead, force)), lead


def transit(t, goal=CRUISE_GOAL):
    """Two-second smooth acceleration, cruise, symmetric brake. Local yaw is zero."""
    start = np.array([0., 0., .46])
    v = (goal-start)/15.5
    return [
        segment(t, start, ZERO, start+v, 2., v),
        segment(t+2., start+v, v, goal-v, 13.5, v),
        segment(t+15.5, goal-v, v, goal, 2.),
    ]


def old_or_missing(now, target, cfg):
    return target is None or not target.valid(now, cfg["max_observation_age_s"])


def measured(now, estimate):
    a = estimate.get("anchor")
    if a is None:
        return None
    return TargetState(np.asarray(a["p"]), np.asarray(a["n"]), np.eye(3)*a["spread_m"]**2,
                       now-a["age_ns"]*1e-9, source="fixed_graphic_consensus")


class FieldRoute(Departure):
    def __init__(self, metadata, config, geometry, *, release_lead=False, settled_brake=False):
        super().__init__(metadata, config)
        self.geometry = geometry
        self.settled_brake = settled_brake
        if settled_brake:
            vertices = np.concatenate((geometry.airframe, geometry.pads))
            self.radius = float(np.max(np.linalg.norm(vertices, axis=1)))
            self.accel_bound = GRAVITY[2]+4*self.tracker.maximum/self.tracker.mass
        self.evidence = ContactEvidence(ContactEvidenceConfig(event_policy="signal_window"))
        self.last_force = 0.
        self.transit = []
        self.events = []
        self.pending = None
        self.target = None
        self.entry_target = None
        self.adoption = self.terminal_end = self.event_t = self.release_t = None
        self.initial_v = self.goal = None
        self.blend = 0.
        self.stable_since = self.hold_since = None
        self.sample = {}
        self.last_observation = None
        self.last_gap = None
        self.release_lead = release_lead
        self.previous_force = None
        self.lead_rate = ZERO

    def positioning_target(self, from_entry):
        """The early anchor affects the position observer, never the touch detector."""
        if self.target is not None:
            return self.target
        return self.entry_target if from_entry else None

    def transition(self, t, key, **data):
        self.phase = key
        self.events.append(dict(t=t, phase=key, **data))
        self.tracker.reset_free_flight_feedback()

    def withhold(self, t):
        # Only use the previous decision. This covers downlink delay and
        # prevents an exposure in the quiet period from sneaking in later.
        if self.release_t is not None:
            return t < self.release_t+.15
        return bool(self.terminal_end is not None and
                    (t >= self.terminal_end-.08 or (self.last_gap is not None and self.last_gap < .014)))

    def command(self, packet, estimate, status):
        self.sample = {}
        motors, info = super().command(packet, estimate, status)
        if motors is not None:
            self.last_force = float(sum(motors))
        return motors, {**info, **self.sample}

    def plan(self, state, target):
        t = state.timestamp
        if old_or_missing(t, target, self.cfg):
            self.stop = "NO_FRESH_BOARD_QUERY"
            return
        lead = self.cfg["plan_apply_lead_s"]
        vehicle = Observation(state, target).predict_vehicle(t+lead, self.cfg["max_observation_age_s"])
        if vehicle is None:
            self.stop = "APPLY_STATE_UNAVAILABLE"
            return
        log = []
        start = perf_counter_ns()
        candidate = plan_reference(Observation(vehicle, target), self.cfg, self.geometry, self.tracker,
                                   diagnostics=log)
        elapsed = (perf_counter_ns()-start)*1e-9
        self.events.append(dict(t=t, phase="QUERY", target=vars(target), plan_s=elapsed, attempts=log,
                                relative=vehicle.position-target.position, velocity=vehicle.velocity))
        if elapsed > self.cfg["plan_wall_deadline_s"]:
            self.stop = "PLAN_DEADLINE"
        elif candidate is None:
            self.stop = "NO_FEASIBLE_TERMINAL"
        else:
            self.pending = candidate, vehicle, target

    def adopt(self, state, target):
        t = state.timestamp
        if self.pending is None:
            self.stop = "NO_PLAN"
            return
        ref, vehicle, previous = self.pending
        if abs(ref.start-t) > 1e-7 or old_or_missing(t, target, self.cfg):
            self.stop = "ADOPTION_CLOCK_OR_BOARD"
        elif (np.linalg.norm(state.position-vehicle.position) > .015
              or np.linalg.norm(state.velocity-vehicle.velocity) > .08
              or np.linalg.norm(target.position-previous.position) > .015
              or previous.normal@target.normal < math.cos(math.radians(5))):
            self.stop = "ADOPTION_INCONSISTENT"
        else:
            self.ref, self.target, self.adoption, self.terminal_end = ref, previous, t, ref.end
            self.transition(t, "TERMINAL", end=ref.end, preview=ref.contact_preview,
                            final_board_stamp=target.timestamp)

    def watch(self, state, packet, target):
        t = state.timestamp
        if target is not None:
            self.last_observation = target.timestamp
        target = self.target or target
        if target is None:
            return
        normal = target.normal
        gap = float(np.min(self.geometry.pads@(state.rotation.T@normal))+(state.position-target.position)@normal)
        self.last_gap = gap
        age = t-self.last_observation
        reading = self.evidence.update(t, FRD@packet.imu[3:], self.last_force, FRD@state.rotation.T@normal,
                                       gap, geometry_valid=0 <= age <= .5)
        self.sample.update(imu_contact=reading, gap_m=gap, board_age_s=age)
        if self.phase != "TERMINAL":
            return
        if reading["status"] == "CONTACT_CONSISTENT":
            self.event_t = t
        elif t < self.terminal_end-1e-8:
            if age > .5:
                self.stop = "BOARD_EXPIRED_PRECONTACT"
            return
        self.release_t = t
        self.initial_v = state.velocity.copy()
        self.transition(t, "RELEASE", event=self.event_t, reason="imu" if self.event_t else "end_of_plan")

    def recover(self, state):
        t = state.timestamp
        elapsed = t-self.release_t
        n, p = self.target.normal, self.target.position
        threshold = self.cfg["separation_m"]
        distance = (state.position-p)@n+self.geometry.pads[:, 2].min()
        if self.phase in ("RELEASE", "RECOVERY"):
            normal_accel = level_release_accel(n) if self.release_lead else 1.2
            values, self.blend, diagnostic = clearance_limited_recovery(
                state, p, n, self.geometry, elapsed, self.initial_v, self.blend, STEP*1e-9, .005,
                normal_accel=normal_accel)
            # A tiny sign change at the end of braking should not command
            # another pitch to the plate when even the swept sphere is clear.
            if (self.settled_brake and self.phase == "RECOVERY" and elapsed >= 1.20
                    and diagnostic["normal_release_fallback"]
                    and state.rotation[2, 2] >= math.cos(math.radians(self.cfg["recovery_tilt_deg"]))
                    and np.linalg.norm(state.omega_body) <= self.cfg["recovery_rate_rad_s"]
                    and np.linalg.norm(state.velocity) <= self.cfg["recovery_speed_m_s"]):
                margin = braking_clearance(state, p, n, self.radius, self.accel_bound)
                diagnostic["braking_clearance_m"] = margin
                if margin >= threshold+.005:
                    values = recovery_reference(state, n, elapsed, self.initial_v)
                    self.blend = 1.
                    diagnostic.update(settled_brake=True, normal_release_fallback=False,
                                      admissible_rotation=True, blend_weight=self.blend)
            if self.release_lead:
                if self.previous_force is not None and self.blend > 0. and diagnostic["admissible_rotation"]:
                    values, self.lead_rate = rotation_lead(
                        values, self.previous_force, self.lead_rate, STEP*1e-9, self.tracker)
                else:
                    self.lead_rate = ZERO
                self.previous_force = values[2]+GRAVITY
                diagnostic.update(release_accel_m_s2=normal_accel, reference_lead=self.lead_rate)
            self.ref = LocalRecoveryReference(t, values)
            self.sample.update(clearance_gate=diagnostic)
            if self.phase == "RELEASE" and distance >= threshold and elapsed >= .03:
                self.transition(t, "RECOVERY", separation_m=distance)
            eligible = (distance >= threshold and state.rotation[2, 2] >= math.cos(
                        math.radians(self.cfg["recovery_tilt_deg"]))
                        and np.linalg.norm(state.omega_body) <= self.cfg["recovery_rate_rad_s"]
                        and np.linalg.norm(state.velocity) <= self.cfg["recovery_speed_m_s"]
                        and state.position[2] >= p[2]-self.cfg["recovery_altitude_loss_m"])
            self.stable_since = (self.stable_since or t) if eligible else None
            if elapsed > self.cfg["recovery_deadline_s"] and (
                    self.stable_since is None or self.stable_since-self.release_t > self.cfg["recovery_deadline_s"]):
                self.stop = "RECOVERY_DEADLINE"
            elif self.stable_since and t-self.stable_since >= self.cfg["recovery_hold_s"]-1e-9:
                self.goal = state.position+RETURN
                self.ref = segment(t, state.position, state.velocity, self.goal, 1.5)
                self.transition(t, "CONTINUATION", goal=self.goal, end=self.ref.end)
            return
        if self.phase == "CONTINUATION" and t >= self.ref.end-1e-9:
            self.transition(t, "HOLD")
        if self.phase == "HOLD":
            stable = (distance >= threshold and np.linalg.norm(state.position-self.goal) <= HOLD_TOLERANCE
                      and np.linalg.norm(state.velocity) <= .1 and np.linalg.norm(state.omega_body) <= .5
                      and state.rotation[2, 2] >= math.cos(math.radians(10)))
            self.hold_since = (self.hold_since or t) if stable else None
            if self.hold_since and t-self.hold_since >= 2.-1e-9:
                self.stop = "SENSOR_HOLD_WITH_EVENT" if self.event_t is not None else "SENSOR_HOLD_NO_EVENT"
            elif t > self.ref.end+3.5:
                self.stop = "FINAL_HOLD_MISSED"

    def route(self, state, packet, estimate, status):
        t = state.timestamp
        if self.phase in ("PARKED", "LIFT", "HOVER"):
            super().route(state, packet, estimate, status)
            if self.stop:
                self.stop = None
                if ready(self.history) and status.get("departure_light"):
                    self.transit = transit(t)
                    self.ref = self.transit.pop(0)
                    self.transition(t, "TRANSIT")
                elif t >= RELEASE+4.:
                    self.stop = "NO_DEPARTURE_LAMP" if ready(self.history) else "UNSTABLE_DEPARTURE"
            return

        target = measured(t, estimate)
        if self.phase == "TRANSIT":
            if t < self.ref.end-1e-9:
                return
            if self.transit:
                self.ref = self.transit.pop(0)
                return
            self.transition(t, "ACQUIRE_PLATE")
        if self.phase == "ACQUIRE_PLATE":
            if old_or_missing(t, target, self.cfg):
                if t-self.ref.end >= 1.:
                    self.stop = "NO_FRESH_FIXED_GRAPHIC"
                return
            delta = target.position-state.position
            if not (.43 <= delta[0] <= 1.2 and abs(delta[1]) <= .35 and -.78 <= delta[2] <= -.08
                    and target.normal[0] < -.25 and target.normal[2] > .75):
                self.stop = "PLATE_OUTSIDE_STAGING_REGION"
                return
            duration = max(2., round(2.5*np.linalg.norm(delta+STAGE), 1))
            self.ref = segment(t, state.position, state.velocity, target.position+STAGE, duration, ENTER)
            self.entry_target = target
            self.transition(t, "LEAD_IN", delta=delta, end=self.ref.end, anchor=vars(target))
        self.watch(state, packet, target)
        if self.stop:
            return
        if self.phase == "LEAD_IN":
            if self.pending is None and t >= self.ref.end-self.cfg["plan_apply_lead_s"]-1e-9:
                self.plan(state, target)
            if not self.stop and t >= self.ref.end-1e-9:
                self.adopt(state, target)
        if self.release_t is not None:
            self.recover(state)

    def receipt(self):
        return dict(events=self.events, terminal_adopted_s=self.adoption, terminal_end_s=self.terminal_end,
                    release_s=self.release_t, imu_event_s=self.event_t, closed_imu_events=self.evidence.events,
                    hold_since=self.hold_since)
