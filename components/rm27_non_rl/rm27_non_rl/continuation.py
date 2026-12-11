"""Estimate-triggered bounded commands after scheduled recovery.

Readiness and command qualification use delivered estimates only. No plant,
contact scorer or actual actuator state enters this controller.
"""
from copy import deepcopy
import time

import numpy as np

from rm27_contact_physics.control import Septic
from rm27_non_rl.asm2_contact_control import Reference
from rm27_non_rl.asm2_guidance import adjustment_feasible, continuous
from rm27_non_rl.asm2_sensor_estimator import time_ns


def continuation_support_lead(now, reference_end, raw_lead, *, completed,
                              epsilon=1.e-9):
    """Return the finite support lead required by the active continuation.

    The default policy remains fail-closed: an incomplete continuation asks
    for its full projected lead.  An explicitly completed continuation may
    cap that lead at the finite reference endpoint, which is safe only while
    the current command time has not passed the endpoint.  This helper does
    not authorize a command or extrapolate a reference.
    """
    values = np.asarray([now, reference_end, raw_lead, epsilon], dtype=float)
    if (not np.isfinite(values).all() or raw_lead < 0. or epsilon < 0.):
        raise ValueError('INVALID_CONTINUATION_SUPPORT_BOUNDARY')
    if completed and now <= reference_end + epsilon:
        return min(raw_lead, max(0., reference_end-now))
    return raw_lead


class PostRecoveryContinuation:
    def __init__(self, config):
        self.config = config
        settings = config['post_recovery_continuation']
        self.displacement = float(settings['displacement_m'])
        self.duration = float(settings['duration_s'])
        self.hold = float(settings['hold_s'])
        self.settling = float(settings['settling_s'])
        self.tolerance = float(settings['target_tolerance_m'])
        self.completed_endpoint_hold = settings.get('completed_endpoint_hold', False)
        if not isinstance(self.completed_endpoint_hold, bool):
            raise ValueError('INVALID_COMPLETED_ENDPOINT_HOLD_POLICY')
        if (not np.isfinite([self.displacement, self.duration, self.hold, self.settling, self.tolerance]).all()
                or self.duration <= 0. or self.hold < config['recovery_hold_s']
                or self.settling < 0. or self.tolerance <= 0.):
            raise ValueError('INVALID_POST_RECOVERY_CONTINUATION')
        gains = settings.get('tracking_gains')
        self.target_gains = (6., 4.) if gains is None else (float(gains['kp']), float(gains['kv']))
        self.gain_ramp_s = 1. if gains is None else float(gains['ramp_s'])
        if (not np.isfinite([*self.target_gains, self.gain_ramp_s]).all()
                or min(*self.target_gains, self.gain_ramp_s) <= 0.):
            raise ValueError('INVALID_CONTINUATION_TRACKING_GAINS')
        integral = settings.get('integral_feedback')
        self.integral_gain = 0. if integral is None else float(integral['gain_per_s3'])
        self.integral_limit = 0. if integral is None else float(integral['maximum_accel_m_s2'])
        if integral is not None and (not np.isfinite([self.integral_gain, self.integral_limit]).all()
                or min(self.integral_gain, self.integral_limit) <= 0.):
            raise ValueError('INVALID_CONTINUATION_INTEGRAL')
        self.integral_bias = np.zeros(3)
        self.integral_last_s = self.integral_last_error = None
        self.last_command_clipped = False
        self.ready_since = self.ready_epoch = None
        self.pending = self.reference = self.parent = None
        self.epoch = self.goal = self.adopted_at = None
        self.final_since = None
        self.completed = False
        self.events = []
        self.diagnostic = dict(status='WAIT_ESTIMATED_HOLD')

    def support_lead(self, now):
        """Compute the support lead for the current finite continuation."""
        if self.reference is None:
            raise RuntimeError('CONTINUATION_REFERENCE_UNAVAILABLE')
        return continuation_support_lead(
            now, self.reference.end, self.config['control_dt_s'],
            completed=self.completed_endpoint_hold and self.completed)

    def tracking_gains(self, now):
        """Keep the inherited command at adoption; smoothly strengthen feedback."""
        reference = self.reference if self.reference is not None else self.pending
        if reference is None or self.target_gains == (6., 4.):
            return (6., 4.)
        u = float(np.clip((now-reference.start)/self.gain_ramp_s, 0., 1.))
        weight = u*u*(3.-2.*u)
        return tuple(base+weight*(target-base)
                     for base, target in zip((6., 4.), self.target_gains))

    def feedback_bias(self, state):
        """Advance only at actual dispatch, never from a reference or qualifier."""
        if self.integral_gain == 0.:
            return None
        now = state.timestamp
        error = self.reference.at(now)[0]-state.position
        limited = frozen = False
        if self.integral_last_s is not None:
            dt = now-self.integral_last_s
            if not np.isfinite(dt) or abs(dt-self.config['control_dt_s']) > 1e-9:
                raise RuntimeError('CONTINUATION_INTEGRAL_CLOCK_GAP')
            proposed = self.integral_bias + .5*self.integral_gain*dt*(error+self.integral_last_error)
            norm = np.linalg.norm(proposed)
            frozen = self.last_command_clipped and norm > np.linalg.norm(self.integral_bias)
            if not frozen:
                limited = norm > self.integral_limit
                self.integral_bias = (proposed*self.integral_limit/norm if limited else proposed)
        self.integral_last_s, self.integral_last_error = now, error.copy()
        self.diagnostic['integral_feedback'] = dict(bias_m_s2=self.integral_bias.tolist(),
            norm_limited=bool(limited), frozen_after_issued_clipping=bool(frozen),
            gain_per_s3=self.integral_gain, maximum_accel_m_s2=self.integral_limit,
            source='CAUSAL_DELIVERED_POSITION_ERROR_AND_PREVIOUS_ISSUED_COMMAND_CLIPPING')
        return self.integral_bias.copy()

    def eligible(self, observation, estimate, geometry, *, position_hold):
        state, target = observation.vehicle, observation.target
        channels = estimate['channels']
        now = state.timestamp
        now_ns = time_ns(now)
        def fresh(name):
            channel = channels.get(name, {})
            times = [channel.get(key) for key in ('represented_s', 'acquisition_s', 'delivery_s')]
            if (not channel.get('valid', False) or channel.get('epoch_id') != estimate['epoch_id']
                    or any(t is None or not np.isfinite(t) for t in times)):
                return False
            represented, acquired, delivered = map(time_ns, times)
            age = time_ns(self.config['max_observation_age_s'])
            return ((represented == now_ns if name != 'body_rate'
                     else 0 <= now_ns-represented <= age)
                and 0 <= now_ns-acquired <= age and delivered <= now_ns
                and channel.get('held_context_valid_through_ns', -1) >= now_ns)
        valid = estimate.get('world_alignment_observed', False) and all(
            fresh(name) for name in ('attitude', 'body_rate', 'position', 'velocity'))
        gap = None
        if geometry is not None:
            vertices = np.vstack((geometry.pads, geometry.airframe))
            gap = float((state.position-target.position) @ target.normal
                        + np.min(vertices @ state.rotation.T @ target.normal))
        checks = dict(position_hold=bool(position_hold), estimate=bool(valid),
            tilt=bool(state.rotation[2, 2] >= np.cos(np.deg2rad(self.config['recovery_tilt_deg']))),
            rate=bool(np.linalg.norm(state.omega_body) <= self.config['recovery_rate_rad_s']),
            speed=bool(np.linalg.norm(state.velocity) <= self.config['recovery_speed_m_s']),
            separation=gap is not None and gap >= self.config['separation_m'])
        return all(checks.values()), dict(checks=checks, estimated_vertex_plane_gap_m=gap,
            source='DELIVERED_ESTIMATE_AND_REGISTERED_STATIC_GEOMETRY_NOT_CONTACT_PROOF')

    def qualify(self, observation, tracker, activation, clearance, deadline):
        probe = deepcopy(tracker)
        probe.translation_gains = np.asarray(self.tracking_gains(observation.vehicle.timestamp))
        probe.normal_feedback_active = False
        probe.expected_activation = np.asarray(activation).copy()
        checks = {}
        passed = adjustment_feasible(observation, self.pending, probe, self.config,
                                     activation, diagnostic=checks)
        reason = None if passed else 'DYNAMICS'
        if passed:
            passed, reason = clearance.check(self.pending, observation.vehicle.timestamp, deadline,
                dt=self.config['green_guidance']['search']['scene_sample_s'])
        if passed and not continuous(self.parent, self.pending, self.pending.start,
                                     probe, observation.vehicle):
            passed, reason = False, 'COMMAND_DISCONTINUITY'
        if time.perf_counter() > deadline:
            passed, reason = False, 'SOLVER_DEADLINE'
        return passed, dict(passed=bool(passed), reason=reason, dynamics=checks,
                            initial_tracking_gains=probe.translation_gains.tolist(),
                            target_tracking_gains=list(self.target_gains), gain_ramp_s=self.gain_ramp_s,
                            continuous_swept_clearance='NOT_CERTIFIED')

    def update(self, observation, estimate, phase, hold_position, tracker, held, geometry, clearance):
        began = time.perf_counter()
        state, target = observation.vehicle, observation.target
        now, epoch = state.timestamp, estimate['epoch_id']
        active = self.reference is not None
        eligible, evidence = self.eligible(observation, estimate, geometry,
                                           position_hold=active or phase == 'POSITION_HOLD')
        if self.pending is not None or active:
            if epoch != self.epoch:
                raise RuntimeError('CONTINUATION_ESTIMATOR_EPOCH_CHANGED')
        self.diagnostic = dict(status='ACTIVE' if active else 'PENDING' if self.pending is not None
                               else 'WAIT_ESTIMATED_HOLD', readiness=evidence,
                               epoch=epoch, ready_since_s=self.ready_since)
        if active:
            self.diagnostic['tracking_gains'] = list(self.tracking_gains(now))
            # Preserve the legacy error ordering and fail-closed behavior when
            # the endpoint-cap candidate is disabled.
            if (not self.completed_endpoint_hold
                    and now+self.config['control_dt_s'] > self.reference.end+1e-9):
                raise RuntimeError('CONTINUATION_REFERENCE_DOMAIN_EXPIRED')
            if not evidence['checks']['estimate']:
                raise RuntimeError('CONTINUATION_ESTIMATE_UNAVAILABLE')
            tracking = float(np.linalg.norm(state.position-self.goal))
            self.diagnostic.update(goal_m=self.goal.tolist(), tracking_error_m=tracking)
            finished_motion = now >= self.reference.start+self.duration-1e-9
            final = finished_motion and eligible and tracking <= self.tolerance
            self.final_since = (now if self.final_since is None else self.final_since) if final else None
            self.completed = self.final_since is not None and now-self.final_since >= self.hold-1e-9
            support_lead = self.support_lead(now)
            self.diagnostic.update(final_since_s=self.final_since, completed=self.completed,
                                  support_lead_s=support_lead,
                                  completed_endpoint_hold=self.completed_endpoint_hold)
            if now+support_lead > self.reference.end+1e-9:
                raise RuntimeError('CONTINUATION_REFERENCE_DOMAIN_EXPIRED')
            return self.reference
        if self.pending is not None:
            if now < self.pending.start-1e-9:
                return None
            if abs(now-self.pending.start) > 1e-9 or not eligible:
                raise RuntimeError('CONTINUATION_APPLICATION_STATE_OR_EXPIRY')
            passed, checks = self.qualify(observation, tracker, tracker.expected_activation,
                                          clearance, began+self.config['plan_wall_deadline_s'])
            self.events.append(dict(status='APPLIED' if passed else 'REJECTED', time_s=now,
                                    solve_wall_s=time.perf_counter()-began, checks=checks))
            if not passed:
                raise RuntimeError('CONTINUATION_APPLICATION_'+str(checks['reason']))
            self.reference, self.pending = self.pending, None
            self.adopted_at = now
            self.diagnostic.update(status='APPLIED', checks=checks, goal_m=self.goal.tolist())
            if time.perf_counter()-began > self.config['plan_wall_deadline_s']:
                raise RuntimeError('CONTINUATION_APPLICATION_SOLVER_DEADLINE')
            return self.reference
        if not eligible or self.ready_epoch != epoch:
            self.ready_since = now if eligible else None
            self.ready_epoch = epoch
        elif self.ready_since is None:
            self.ready_since = now
        self.diagnostic['ready_since_s'] = self.ready_since
        if self.ready_since is None or now-self.ready_since < self.config['recovery_hold_s']-1e-9:
            return None
        if clearance is None or hold_position is None:
            raise RuntimeError('CONTINUATION_CLEARANCE_OR_HOLD_UNAVAILABLE')
        start = now+self.config['plan_apply_lead_s']
        axis = np.cross([0., 0., 1.], target.normal)
        norm = np.linalg.norm(axis)
        if norm <= 1e-10:
            raise RuntimeError('CONTINUATION_HORIZONTAL_TANGENT_UNDEFINED')
        self.goal = np.asarray(hold_position)+self.displacement*axis/norm
        zeros = np.zeros(3)
        head = (np.asarray(hold_position), zeros, zeros, zeros)
        tail = (self.goal, zeros, zeros, zeros)
        self.parent = Reference(Septic(head, head, self.duration+self.hold+self.settling+1.), now)
        self.pending = Reference(Septic(head, tail, self.duration), start, self.parent,
            self.config['plan_blend_s'][0], aligned=self.hold+self.settling, blend_delay_s=tracker.dt)
        self.epoch = epoch
        future = observation.predict(start, self.config['max_observation_age_s']+self.config['plan_apply_lead_s'])
        if future is None:
            raise RuntimeError('CONTINUATION_PREDICTION_UNAVAILABLE')
        activation = tracker.activation_at(start-now, held)
        passed, checks = self.qualify(future, tracker, activation, clearance,
                                      began+self.config['plan_wall_deadline_s'])
        self.events.append(dict(status='PENDING' if passed else 'REJECTED', time_s=now,
            application_s=start, solve_wall_s=time.perf_counter()-began, checks=checks,
            goal_m=self.goal.tolist(), displacement_m=self.displacement))
        if not passed:
            raise RuntimeError('CONTINUATION_PROPOSAL_'+str(checks['reason']))
        self.diagnostic.update(status='PENDING', checks=checks, application_s=start,
                                goal_m=self.goal.tolist())
        if time.perf_counter()-began > self.config['plan_wall_deadline_s']:
            raise RuntimeError('CONTINUATION_PROPOSAL_SOLVER_DEADLINE')
        return None
