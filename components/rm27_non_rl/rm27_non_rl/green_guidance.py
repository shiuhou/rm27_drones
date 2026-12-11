"""Opt-in moving approach to a mapped lamp, with terminal-planning feedback."""
import time

import numpy as np

from rm27_contact_physics.control import Septic
from .asm2_contact_control import GRAVITY, Reference
from .asm2_guidance import PendingPlan, adjustment_feasible, continuous, parent_support


def _direct_moving_splice(config):
    feedback = config.get('green_guidance', {}).get('contact_feedback', {})
    return (feedback.get('enabled') is True
            and feedback.get('moving_splice') == 'DIRECT_PARENT_C3')


def moving_successor_span(config):
    """Query-to-successor support, retaining the complete original brake splice.

    A direct moving child does not shorten a possible BRAKE's weighted blend.
    This is reference support only, never a dynamics or safe-exit certificate.
    """
    return (max(config['plan_wall_deadline_s'],
                max(config['green_guidance']['search']['handover_leads_s']))
            + config['plan_blend_s'][0] + config['control_dt_s'])


def moving_duration_floor(config, adoption, next_query=None):
    """Minimum proposed lifetime on the real query clock, before qualification.

    ``adoption`` and an explicit ``next_query`` are absolute simulation times.
    Direct C3 is ready after one tick; the future brake still needs its full
    original blend. Legacy callers retain their existing reservation formula.
    The original guidance-duration lower bound is never reduced.
    """
    settings = config['green_guidance']
    lower = settings['inverse_arrival']['guidance_duration_bounds_s'][0]
    dt = config['control_dt_s']
    if not _direct_moving_splice(config):
        splice = config['plan_blend_s'][0]+dt
        reserve = (config['plan_period_s']+max(settings['search']['handover_leads_s'])
                   +splice+(splice if settings.get('contact_feedback', {}).get('enabled') else 0.))
        return max(float(lower), float(reserve))
    scheduled = adoption+config['plan_period_s'] if next_query is None else next_query
    ready = max(adoption+dt, scheduled)
    query = float(np.ceil((ready-1e-9)/dt)*dt)
    return max(float(lower), float(query+moving_successor_span(config)-adoption))


def straight_rates(now):
    phase = np.pi*np.clip((now-.28)/.54, 0., 1.)
    return np.array([0., 3*.205*np.pi/.54*np.sin(phase)**2*np.cos(phase), 0.])


def approach_reference(observation, tracker, config, marker, previous=None, *, kind='APPROACH'):
    state, target = observation.vehicle, observation.target
    if previous is not None:
        support = parent_support(previous, state.timestamp, config['plan_blend_s'][0], tracker.dt)
        if not support['passed']:
            raise ValueError(support['reason'])
    settings = config['green_guidance']
    duration = settings['guidance_duration_s']
    n = target.normal/np.linalg.norm(target.normal)
    across = np.cross([0., 0., 1.], n)
    across /= np.linalg.norm(across)
    frame = np.column_stack((n, across, np.cross(n, across)))
    relative = frame.T@(state.position-target.position)
    bounds = np.asarray(config['guidance']['region_bounds_m'])
    region = target.position+frame@np.clip(relative, bounds[0], bounds[1])
    forward = np.asarray(marker)-state.position
    forward[2] = 0.
    forward /= np.linalg.norm(forward)
    speed = min(settings['approach_speed_m_s'], max(settings['minimum_moving_speed_m_s'], float(state.velocity@forward)))
    if kind == 'SLOW':
        speed = max(settings['minimum_moving_speed_m_s'], .75*speed)
    velocity = forward*speed
    endpoint = state.position+.5*duration*(state.velocity+velocity)
    endpoint[1:] = region[1:]
    inward_edge = target.position[0]+np.sum(np.maximum(frame[0]*bounds[0], frame[0]*bounds[1]))
    endpoint[0] = min(endpoint[0], inward_edge)
    if kind == 'BRAKE':
        velocity = np.zeros(3)
        endpoint = state.position+.5*duration*state.velocity
    if previous is None:
        thrust_accel = np.sum(tracker.expected_activation)/tracker.mass
        acceleration = state.rotation[:, 2]*thrust_accel-GRAVITY
        jerk = state.rotation@np.cross(state.omega_body, [0., 0., thrust_accel])
    else:
        acceleration, jerk = previous.at(state.timestamp)[2:]
    return Reference(Septic((state.position, state.velocity, acceleration, jerk),
        (endpoint, velocity, np.zeros(3), np.zeros(3)), duration), state.timestamp,
        previous, config['plan_blend_s'][0] if previous is not None else 0.,
        blend_delay_s=tracker.dt if previous is not None else 0.)


class GreenGuidance:
    def __init__(self, config, clearance, marker, *, handover_gate=None):
        self.config, self.clearance, self.marker = config, clearance, np.asarray(marker, dtype=float)
        # State-conditioned planning has a separate strict-clearance role for
        # navigation-prefix/brake checks.  Keep the default contract explicit:
        # integrated runs use the same receiver-owned scene query unless a
        # caller deliberately installs a stricter checker for a research
        # branch.  Tests and private experiments may still replace this field.
        self.strict_clearance = clearance
        self.handover_gate = handover_gate
        self.current = self.pending = self.started = self.last_command = None
        self.identity = self.serial = 0
        self.next_query = 0.
        self.kind = 'INITIALIZE'
        self.terminal = False
        self.events = []
        self.prediction = None
        self.feedback = 'APPROACH_REGION'
        self.arrival_requirement = None
        self.pending_arrival = None
        self.navigation_valid_until = None
        self.pending_navigation_valid_until = None
        self.pending_tracking = False
        self.tracking_started = False
        self.next_tracking = 0.
        self.correction_until = 0.
        self.adjustment_config = dict(config)
        if config.get('navigation'):
            self.adjustment_config['flight_box_relative_m'] = config['navigation']['corridor_relative_m']

    def _dispatch(self, phase, estimate, now):
        if self.handover_gate is not None:
            self.handover_gate.guard(self.current, self.identity, estimate, now)
        return self.current, phase

    def _prepare_handover(self, pending, estimate, tracker, held, deadline):
        reason = None
        if pending.kind not in ('BRAKE', 'TERMINAL'):
            support = self.moving_support(pending.reference, pending.requested,
                next_query=max(self.next_query, pending.requested+self.config['plan_period_s']))
            reason = support['reason']
        if reason is None and self.handover_gate is not None:
            reason = self.handover_gate.prepare(pending, self.current, estimate, tracker, held)
        if time.perf_counter() > deadline:
            reason = 'SOLVER_DEADLINE'
        if reason is not None and self.handover_gate is not None:
            self.handover_gate.cancel(reason, pending.requested)
        return reason

    def terminal_search_settings(self, now):
        settings = self.config['green_guidance']['search']
        if self.arrival_requirement is not None and not settings.get('fixed_grid'):
            lead = np.floor((self.current.end+1e-9)/self.config['control_dt_s'])*self.config['control_dt_s']-now
            if self.config['plan_apply_lead_s'] <= lead <= self.config['plan_period_s']:
                leads = [lead]+[value for value in settings['handover_leads_s'] if abs(value-lead)>1e-9]
                settings = dict(settings,handover_leads_s=leads[:3])
        return settings

    def navigation_renewal_time(self, reference=None):
        """Leave a query period, solve/apply window and the complete blend."""
        reference = self.current if reference is None else reference
        if _direct_moving_splice(self.config):
            return reference.end-(self.config['plan_period_s']+moving_successor_span(self.config))
        return reference.end - (self.config['plan_period_s'] +
            max(self.config['plan_wall_deadline_s'],
                max(self.config['green_guidance']['search']['handover_leads_s'])) +
            self.config['plan_blend_s'][0] + self.config['control_dt_s'])

    def moving_support(self, reference, now, *, next_query=None):
        """Reserve a full successor window on the actual control/query schedule.

        Leads are measured from query start: the solve must fit inside every
        registered lead, not silently shift its predicted application time.
        This is finite mathematical support, not future dynamics or clearance.
        """
        dt = self.config['control_dt_s']
        leads = self.config['green_guidance']['search']['handover_leads_s']
        solve = self.config['plan_wall_deadline_s']
        scheduled = self.next_query if next_query is None else next_query
        ready = max(now, reference.start, scheduled, self.navigation_renewal_time(reference))
        direct = _direct_moving_splice(self.config)
        if direct:
            ready = max(ready, reference.start+reference.blend+reference.blend_delay_s)
        query = float(np.ceil((ready-1e-9)/dt)*dt)
        apply = query+max(leads)
        required = (query+moving_successor_span(self.config) if direct else
                    apply+self.config['plan_blend_s'][0]+dt)
        # Start at adoption, so ancestors still used before the *next* query
        # are checked too; checking only at future application would miss them.
        start = max(now, reference.start)
        support = parent_support(reference, start, 0., required-start)
        reason = None
        if solve > min(leads):
            reason = 'MOVING_SOLVE_WINDOW_EXCEEDS_LEAD'
        elif not support['passed']:
            reason = 'MOVING_SUCCESSOR_HORIZON_EXPIRED'
        return dict(passed=reason is None, reason=reason, next_query_s=query,
            solve_budget_s=solve, solve_complete_by_s=query+solve,
            application_s=apply, handover_leads_s=list(leads),
            required_until_s=required, reference_end_s=reference.end,
            margin_s=reference.end-required, parent_support=support)

    def evaluate_terminal(self, observation, estimate, tracker, geometry, held, *, diagnostic=False, wall_deadline=None):
        """Shared runtime/offline finite search; no authority transfer here."""
        from .state_handover import search
        settings = self.terminal_search_settings(observation.vehicle.timestamp)
        return search(observation, estimate, self.current, tracker, held, geometry,
                      self.clearance, self.config, settings, diagnostic=diagnostic, wall_deadline=wall_deadline)

    def update(self, observation, estimate, tracker, geometry):
        from .state_handover import search
        now = observation.vehicle.timestamp
        valid = estimate['world_alignment_observed'] and all(c['valid'] for c in estimate['channels'].values())
        if not valid:
            raise RuntimeError('GUIDANCE_ESTIMATE_UNAVAILABLE')
        if self.current is None:
            began = time.perf_counter()
            if self.config['green_guidance'].get('inverse_arrival'):
                from .arrival_selection import guided_arrival
                ref = None
                for _, proposed, requirement in guided_arrival(observation, tracker, self.config):
                    if (adjustment_feasible(observation, proposed, tracker, self.adjustment_config, tracker.expected_activation)
                            and self.moving_support(proposed, now,
                                next_query=now+self.config['plan_period_s'])['passed']):
                        ref, self.arrival_requirement = proposed, requirement
                        break
                if ref is None:
                    ref = approach_reference(observation, tracker, self.config, self.marker)
            else:
                ref = approach_reference(observation, tracker, self.config, self.marker)
            if not adjustment_feasible(observation, ref, tracker, self.adjustment_config, tracker.expected_activation):
                raise RuntimeError('MOVING_GUIDANCE_DYNAMICS')
            successor = self.moving_support(ref, now, next_query=now+self.config['plan_period_s'])
            if not successor['passed']:
                raise RuntimeError(successor['reason'])
            ok, reason = self.clearance.check(ref, now, began+self.config['plan_wall_deadline_s'])
            if not ok:
                raise RuntimeError(reason or 'MOVING_GUIDANCE_GEOMETRY')
            self.current, self.started, self.kind = ref, now, 'MOVING'
            self.tracking_started = self.arrival_requirement is not None
            self.events.append(dict(time_s=now, status='APPLIED', kind=self.kind, identity=0,
                source='REGISTERED_STATIC_LAMP', marker_m=self.marker.tolist(),
                successor_support=successor,
                arrival_requirement=self.arrival_requirement,
                terminal_velocity_m_s=ref.at(ref.end)[1].tolist()))
            self.next_query = now+self.config['plan_period_s']
            # Reuse the existing residual correction from the first navigation
            # segment, after the unchanged 120 ms motor transition completes.
            self.tracking_started = bool(self.config['green_guidance'].get('tracking_feedback'))
            self.next_tracking = now+.12
            return self._dispatch('GUIDANCE_MOVING', estimate, now)
        if self.config.get('green_guidance', {}).get('state_conditioned'):
            from .state_conditioned import update
            return update(self, observation, estimate, tracker, geometry)
        if self.pending is not None and now+1e-9 >= self.pending.reference.start:
            p = self.pending
            reason = p.invalid_reason(now=now, parent=self.identity, epoch=estimate['epoch_id'], valid=valid)
            error_p = np.linalg.norm(observation.vehicle.position-self.prediction.position)
            error_v = np.linalg.norm(observation.vehicle.velocity-self.prediction.velocity)
            limits = self.config['green_guidance']
            deviation = error_p > limits['prediction_position_limit_m'] or error_v > limits['prediction_velocity_limit_m_s']
            revalidated = None
            successor = None
            if reason is None and p.kind not in ('BRAKE', 'TERMINAL'):
                successor = self.moving_support(p.reference, now)
                reason = successor['reason']
            if reason is None and p.kind == 'TERMINAL' and limits.get('tracking_feedback'):
                from .arrival_selection import tracking_margin
                margin = tracking_margin(observation,self.current,self.config,
                    p.reference.contact_preview.get('footprint_reserve'))
                self.events.append(dict(time_s=now,kind='APPLICATION_TRACKING',**margin))
                if not margin['passed']:
                    reason = 'TRACKING_NOT_SETTLED'
            if reason is None and (deviation or p.kind in ('BRAKE', 'TERMINAL')):
                began = time.perf_counter()
                deadline = began+self.config['plan_wall_deadline_s']
                if p.kind == 'TERMINAL':
                    from .terminal_selection import sampled_screen
                    checked = sampled_screen(p.reference, observation, geometry, tracker,
                        self.config, tracker.expected_activation, dt=limits['search']['dense_sample_s'])
                    revalidated = checked['status'] == 'SAMPLED_PASS'
                else:
                    revalidated = adjustment_feasible(observation, p.reference, tracker,
                        self.adjustment_config, tracker.expected_activation)
                if revalidated:
                    revalidated, reason = self.clearance.check(p.reference, now, deadline,
                        end_at=self.pending_navigation_valid_until)
                if not revalidated:
                    reason = reason or 'APPLICATION_FEASIBILITY_FAILED'
                if time.perf_counter() > deadline:
                    reason = 'APPLICATION_DEADLINE'
            if reason is None and not continuous(self.current, p.reference, now, tracker, observation.vehicle):
                reason = 'APPLICATION_COMMAND_DISCONTINUITY'
            if reason is None and self.handover_gate is not None:
                reason = self.handover_gate.authorize(p, self.current, estimate, tracker)
            if reason is not None and self.handover_gate is not None:
                self.handover_gate.cancel(reason, now)
            if reason is None:
                self.current, self.identity, self.kind = p.reference, p.identity, p.kind
                self.terminal = self.kind == 'TERMINAL'
                if self.pending_arrival is not None:
                    self.arrival_requirement = self.pending_arrival
                    self.tracking_started = True
                    self.navigation_valid_until = self.pending_navigation_valid_until
                if self.pending_tracking:
                    self.arrival_requirement = None
                    self.navigation_valid_until = self.pending_navigation_valid_until
                    self.correction_until = p.reference.start+p.reference.blend+p.reference.blend_delay_s
                if p.kind == 'BRAKE':
                    self.arrival_requirement = None
                    self.navigation_valid_until = self.pending_navigation_valid_until
            self.pending_tracking = False
            self.pending_arrival = None
            self.pending_navigation_valid_until = None
            self.events.append(dict(time_s=now, status='APPLIED' if reason is None else 'REJECTED',
                reason=reason, kind=p.kind, identity=p.identity, parent=p.parent, epoch=p.epoch,
                position_m=observation.vehicle.position.tolist(), velocity_m_s=observation.vehicle.velocity.tolist(),
                prediction_position_error_m=float(error_p), prediction_velocity_error_m_s=float(error_v),
                prediction_deviation=bool(deviation), actual_state_revalidation=revalidated,
                successor_support=successor))
            self.pending = None
        if self.terminal:
            return self._dispatch('APPROACH', estimate, now)
        if self.kind == 'BRAKE' and now >= self.current.end:
            self.kind = 'EXIT'
        if self.kind == 'EXIT':
            return self._dispatch('GUIDANCE_EXIT', estimate, now)
        if self.kind == 'BRAKE':
            return self._dispatch('GUIDANCE_BRAKE', estimate, now)
        if self.navigation_valid_until is not None and not self.terminal:
            if now > self.navigation_valid_until+1e-9:
                raise RuntimeError('NAVIGATION_CLEARANCE_HORIZON_EXPIRED')
            if now+self.config['plan_period_s'] >= self.navigation_valid_until and self.navigation_valid_until < self.current.end:
                deadline = time.perf_counter()+self.config['plan_wall_deadline_s']
                until = min(self.current.end, now+1.)
                passed, reason = self.clearance.check(self.current,now,deadline,end_at=until)
                self.events.append(dict(time_s=now,kind='NAVIGATION_CLEARANCE',status='PASS' if passed else 'FAIL',reason=reason,
                    verified_until_s=until if passed else self.navigation_valid_until))
                if passed:
                    self.navigation_valid_until = until
        if self.config['green_guidance'].get('tracking_feedback') and self.tracking_started and now >= self.next_tracking and self.pending is None:
            from .arrival_selection import tracking_margin
            self.next_tracking = now+self.config['plan_period_s']
            margin = tracking_margin(observation,self.current,self.config)
            self.events.append(dict(time_s=now,kind='TRACKING_MARGIN',**margin))
            if (not margin['passed'] and now+1e-9 >= self.next_query
                    and now >= max(self.correction_until,self.current.start+self.current.blend+self.current.blend_delay_s)
                    and (not self.config['green_guidance'].get('inverse_arrival')
                         or now < self.navigation_renewal_time()-1e-9)):
                self.correct_tracking(observation,estimate,tracker,margin,geometry)
                return self._dispatch('GUIDANCE_'+self.kind, estimate, now)
        if self.arrival_requirement is not None and now < self.navigation_renewal_time():
            return self._dispatch('GUIDANCE_MOVING', estimate, now)
        renewal_began = None
        reserved_brake = None
        reserved_moving = None
        if self.config['green_guidance'].get('inverse_arrival'):
            lead = self.current.end-now
            if now < self.navigation_renewal_time()-1e-9:
                return self._dispatch('GUIDANCE_MOVING', estimate, now)
            if self.pending is None and lead >= self.config['plan_apply_lead_s'] and now+1e-9 >= self.next_query:
                from .arrival_selection import guided_arrival
                from .state_handover import opportunities
                began = time.perf_counter()
                renewal_began = began
                deadline = began+self.config['plan_wall_deadline_s']
                self.next_query = now+self.config['plan_period_s']
                settings = self.config['green_guidance']['search']
                held = self.last_command if self.last_command is not None else tracker.expected_activation
                available = opportunities(observation, estimate, self.current, tracker, held, self.config, settings)
                predicted = next((p for p in available if p.observation is not None and parent_support(
                    self.current, p.provenance['handover_s'], self.config['plan_blend_s'][0], tracker.dt)['passed']), None)
                if predicted is None:
                    raise RuntimeError('NO_SUPPORTED_MOVING_GUIDANCE_SPLICE')
                # Check a brake while the complete parent splice is still
                # supported. This is a same-query fallback, not a promise that
                # some later state will remain brakeable. Two moving choices
                # plus this brake share the original three-adjustment budget.
                brake = approach_reference(predicted.observation, tracker, self.config,
                    self.marker, self.current, kind='BRAKE')
                passed = adjustment_feasible(predicted.observation, brake, tracker,
                    self.adjustment_config, predicted.activation)
                reason = 'GUIDANCE_DYNAMICS'
                if passed:
                    passed, reason = self.clearance.check(brake, brake.start, deadline)
                if passed and not continuous(self.current, brake, brake.start, tracker, predicted.observation.vehicle):
                    passed, reason = False, 'GUIDANCE_DISCONTINUITY'
                if time.perf_counter() > deadline:
                    passed, reason = False, 'SOLVER_DEADLINE'
                self.events.append(dict(time_s=now,kind='RENEWAL_BRAKE',
                    status='VALIDATED' if passed else 'REJECTED', reason=None if passed else reason,
                    solve_wall_s=time.perf_counter()-began))
                if passed:
                    reserved_brake = brake, predicted.observation.vehicle
                selected = None
                limits = self.config['green_guidance']
                exit_due = (now-self.started >= limits['decision_horizon_s'] or
                    float((self.marker-observation.vehicle.position)[0]) <= limits['braking_distance_m'])
                proposals = (guided_arrival(predicted.observation, tracker, self.config, self.current, limit=2)
                    if not exit_due and time.perf_counter() < deadline else [])
                for _, ref, requirement in proposals:
                    if time.perf_counter() >= deadline:
                        break
                    successor = self.moving_support(ref, now)
                    passed, reason = successor['passed'], successor['reason']
                    if passed:
                        passed = adjustment_feasible(predicted.observation, ref, tracker, self.adjustment_config, predicted.activation)
                        reason = None if passed else 'INVERSE_GUIDANCE_DYNAMICS'
                    until = min(ref.end,ref.start+1.)
                    if passed:
                        passed, reason = self.clearance.check(ref, ref.start, deadline,end_at=until)
                    if passed and not continuous(self.current, ref, ref.start, tracker, predicted.observation.vehicle):
                        passed, reason = False, 'INVERSE_GUIDANCE_DISCONTINUITY'
                    self.events.append(dict(time_s=now,kind='INVERSE_GUIDANCE',status='PENDING' if passed else 'REJECTED',reason=reason,
                        arrival_requirement=requirement, successor_support=successor,
                        solve_wall_s=time.perf_counter()-began))
                    if passed and time.perf_counter() <= deadline:
                        selected = ref, requirement, 'MOVING', until
                        break
                if selected is not None and time.perf_counter() <= deadline:
                    ref, requirement, kind, until = selected
                    reserved_moving = ref, requirement, until, predicted.observation.vehicle
        if (renewal_began is not None or now+1e-9 >= self.next_query) and self.pending is None:
            began = renewal_began if renewal_began is not None else time.perf_counter()
            deadline = began+self.config['plan_wall_deadline_s']
            held = self.last_command if self.last_command is not None else tracker.expected_activation
            settings = self.config['green_guidance']
            candidate = None
            arrival = None
            report = dict(candidates=[], decision='CONTINUE_GUIDANCE')
            if settings['allow_terminal']:
                report, candidate = self.evaluate_terminal(observation, estimate, tracker, geometry, held,
                                                          wall_deadline=deadline)
                search_settings = self.terminal_search_settings(now)
            self.feedback = ('APPROACH_REGION' if not report['candidates'] else
                             'REDUCE_ENTRY_SPEED_RECHECK_COUPLED_CONSTRAINTS')
            kind = 'TERMINAL'
            predicted = None
            if candidate is not None:
                from .state_handover import opportunities
                predicted = next(o.observation.vehicle for o in opportunities(observation, estimate,
                    self.current, tracker, held, self.config, search_settings)
                    if o.observation is not None and abs(o.observation.vehicle.timestamp-candidate.start) < 1e-8)
            elif reserved_moving is not None:
                candidate, arrival, until, predicted = reserved_moving
                kind = 'MOVING'
            elif reserved_brake is not None:
                candidate, predicted = reserved_brake
                kind = 'BRAKE'
            adjustment_attempts = []
            bridge_finished = now >= self.current.start+self.current.blend+self.current.blend_delay_s
            if self.arrival_requirement is not None and now < self.navigation_renewal_time():
                bridge_finished = False
            exit_due = (now-self.started >= settings['decision_horizon_s'] or
                        float((self.marker-observation.vehicle.position)[0]) <= settings['braking_distance_m'])
            terminal_bounds = np.asarray(self.config['flight_box_relative_m'])+observation.target.position
            in_terminal_region = bool(np.all(observation.vehicle.position >= terminal_bounds[0])
                                      and np.all(observation.vehicle.position <= terminal_bounds[1]))
            if candidate is None and bridge_finished and renewal_began is None:
                apply = now+self.config['plan_apply_lead_s']
                from .state_handover import opportunities
                available = opportunities(observation, estimate, self.current, tracker, held,
                    self.config, settings['search'])
                supported = [p for p in available if p.observation is not None and parent_support(
                    self.current, p.provenance['handover_s'], self.config['plan_blend_s'][0], tracker.dt)['passed']]
                if not supported:
                    raise RuntimeError('NO_SUPPORTED_MOVING_GUIDANCE_SPLICE')
                observed = supported[0].observation
                apply = observed.vehicle.timestamp
                kinds = (('BRAKE',) if exit_due or not settings['allow_terminal'] else
                         ('APPROACH', 'BRAKE') if self.config.get('navigation') and not in_terminal_region
                         else ('SLOW', 'APPROACH', 'BRAKE'))
                for kind in kinds:
                    if time.perf_counter() >= deadline:
                        break
                    ref = approach_reference(observed, tracker, self.config, self.marker, self.current, kind=kind)
                    activation = tracker.activation_at(apply-now, held)
                    successor = (None if kind == 'BRAKE' else self.moving_support(
                        ref, now, next_query=now+self.config['plan_period_s']))
                    passed = successor is None or successor['passed']
                    reason = None if passed else successor['reason']
                    if passed:
                        passed = adjustment_feasible(observed, ref, tracker, self.adjustment_config, activation)
                        reason = None if passed else 'GUIDANCE_DYNAMICS'
                    if passed:
                        passed, reason = self.clearance.check(ref, apply, deadline)
                    if passed:
                        passed = continuous(self.current, ref, apply, tracker, observed.vehicle)
                        reason = None if passed else 'GUIDANCE_DISCONTINUITY'
                    adjustment_attempts.append(dict(kind=kind, passed=passed, reason=reason,
                        successor_support=successor))
                    if passed:
                        candidate, predicted = ref, observed.vehicle
                        break
            elapsed = time.perf_counter()-began
            if elapsed > self.config['plan_wall_deadline_s']:
                candidate = None
            self.serial += 1
            pending = None
            gate_reason = None
            if candidate is not None:
                pending = PendingPlan(candidate, kind, self.serial, self.identity, estimate['epoch_id'],
                    now, min(c['acquisition_s'] for c in estimate['channels'].values()), now,
                    candidate.start+self.config['control_dt_s'])
                gate_reason = self._prepare_handover(pending, estimate, tracker, held, deadline)
                if gate_reason is not None:
                    candidate = pending = None
                    reason = gate_reason
                if self.handover_gate is not None:
                    elapsed = time.perf_counter()-began
            if renewal_began is not None:
                self.events.append(dict(time_s=now,kind='RENEWAL_SELECTION',action=kind,
                    status='PENDING' if candidate is not None else 'REJECTED',
                    reason=gate_reason or ('SOLVER_DEADLINE' if elapsed > self.config['plan_wall_deadline_s'] else None),
                    solve_wall_s=elapsed))
            self.events.append(dict(time_s=now, status='PENDING' if candidate is not None else 'REJECTED',
                kind=kind, feedback=self.feedback, terminal_search=report, adjustments=adjustment_attempts,
                identity=self.serial, parent=self.identity, epoch=estimate['epoch_id'], solve_wall_s=elapsed,
                application_s=candidate.start if candidate is not None else None,
                reason='SOLVER_DEADLINE' if elapsed > self.config['plan_wall_deadline_s'] else None))
            if gate_reason is not None:
                self.events[-1]['reason'] = gate_reason
            if candidate is not None:
                self.prediction = predicted
                self.pending = pending
                if kind == 'MOVING':
                    self.pending_arrival = arrival
                    self.pending_navigation_valid_until = until
                if kind == 'BRAKE':
                    self.pending_navigation_valid_until = candidate.end
            self.next_query = now+self.config['plan_period_s']
        if now > self.current.end and self.pending is None:
            raise RuntimeError('NO_EXECUTABLE_MOVING_GUIDANCE')
        return self._dispatch('GUIDANCE_'+self.kind, estimate, now)

    def correct_tracking(self, observation, estimate, tracker, margin, geometry=None):
        from .arrival_selection import correction_reference
        from .state_handover import opportunities
        now = observation.vehicle.timestamp
        began = time.perf_counter()
        deadline = began+self.config['plan_wall_deadline_s']
        held = self.last_command if self.last_command is not None else tracker.expected_activation
        predicted = opportunities(observation,estimate,self.current,tracker,held,
            self.config,self.config['green_guidance']['search'])[0]
        if predicted.observation is None or not parent_support(self.current,
                predicted.provenance['handover_s'], self.config['plan_blend_s'][0], tracker.dt)['passed']:
            self.events.append(dict(time_s=now,kind='TRACKING_CORRECTION',status='REJECTED',
                reason='PARENT_SPLICE_HORIZON_EXPIRED',tracking=margin,
                solve_wall_s=time.perf_counter()-began))
            self.next_query = now+self.config['plan_period_s']
            return
        for kind in ('MOVING', 'TERMINAL', 'BRAKE'):
            if time.perf_counter() >= deadline:
                break
            terminal_report, successor = None, None
            if kind == 'TERMINAL':
                if not self.config['green_guidance']['allow_terminal']:
                    continue
                terminal_report, ref = self.evaluate_terminal(observation, estimate,
                    tracker, geometry, held, wall_deadline=deadline)
                self.events.append(dict(time_s=now,kind='TRACKING_TERMINAL_SEARCH',
                    terminal_search=terminal_report,solve_wall_s=time.perf_counter()-began))
                if ref is None:
                    continue
                predicted = next(p for p in opportunities(observation,estimate,self.current,
                    tracker,held,self.config,self.terminal_search_settings(now))
                    if p.observation is not None and abs(p.observation.vehicle.timestamp-ref.start) < 1e-8)
                # The shared terminal search already ran its full original
                # screens; application still revalidates the actual state.
                passed, reason = True, None
            else:
                ref = correction_reference(predicted.observation,tracker,self.config,
                    self.current,brake=kind == 'BRAKE')
                if ref is None:
                    continue
                successor = (None if kind == 'BRAKE' else self.moving_support(ref,now,
                    next_query=now+self.config['plan_period_s']))
                passed = successor is None or successor['passed']
                reason = None if passed else successor['reason']
                if passed:
                    passed = adjustment_feasible(predicted.observation,ref,tracker,self.adjustment_config,predicted.activation)
                    reason = None if passed else 'CORRECTION_DYNAMICS'
                if passed:
                    passed,reason = self.clearance.check(ref,ref.start,deadline)
                if passed and not continuous(self.current,ref,ref.start,tracker,predicted.observation.vehicle):
                    passed,reason = False,'CORRECTION_CONTINUITY'
            if time.perf_counter() > deadline:
                passed,reason = False,'SOLVER_DEADLINE'
            self.events.append(dict(time_s=now,kind='TRACKING_CORRECTION',action=kind,
                status='PENDING' if passed else 'REJECTED',reason=reason,tracking=margin,
                successor_support=successor,
                solve_wall_s=time.perf_counter()-began))
            if passed:
                self.serial += 1
                pending = PendingPlan(ref,kind,self.serial,self.identity,estimate['epoch_id'],now,
                    min(c['acquisition_s'] for c in estimate['channels'].values()),now,
                    ref.start+self.config['control_dt_s'])
                rejection = self._prepare_handover(pending, estimate, tracker, held, deadline)
                if rejection is not None:
                    self.events[-1].update(status='REJECTED', reason=rejection,
                        solve_wall_s=time.perf_counter()-began)
                    break
                self.prediction = predicted.observation.vehicle
                self.pending_tracking = kind != 'TERMINAL'
                self.pending_navigation_valid_until = ref.end if kind != 'TERMINAL' else None
                self.pending = pending
                break
        self.next_query = now+self.config['plan_period_s']
