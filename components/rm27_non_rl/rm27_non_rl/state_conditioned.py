"""Bounded estimated-state terminal generation and numerical entry feedback.

No plant, sensor generator, or physics integration is available here. Desired
entry states are requests, not measurements or demonstrated reachable states.
The existing controller, residual/geometry screens and safety limits are reused.
"""
from dataclasses import dataclass, replace
import time

import numpy as np

from .asm2_contact_control import _profile_boundary, _plan_profile, GRAVITY, Reference
from .asm2_guidance import parent_support, continuous, adjustment_feasible, PendingPlan
from .arrival_selection import tracking_margin, guided_arrival
from .state_handover import opportunities
from .terminal_selection import sampled_screen


def contact_feedback_enabled(config):
    return config.get('green_guidance', {}).get('contact_feedback', {}).get('enabled', False)


def validate_local_contact_execution(config, *, handover_gate=None, prefix_gate=None):
    """Keep local contact experiments separate from G0 noncontact authority.

    Drivers also call this before initialization: a disabled state-conditioned
    branch would otherwise never reach this module's update-time guard.
    """
    settings = config.get('green_guidance', {})
    feedback = settings.get('contact_feedback', {})
    execution = feedback.get('execution')
    if execution is None:
        return False
    if execution != 'LOCAL_SENSOR_ESTIMATED_CONTACT':
        raise ValueError('UNKNOWN_CONTACT_EXECUTION_SCOPE')
    if not settings.get('state_conditioned'):
        raise ValueError('LOCAL_CONTACT_REQUIRES_STATE_CONDITIONED')
    if not feedback.get('enabled'):
        raise ValueError('LOCAL_CONTACT_REQUIRES_CONTACT_FEEDBACK')
    if handover_gate is not None or prefix_gate is not None:
        raise ValueError('LOCAL_CONTACT_FORBIDS_NONCONTACT_AUTHORITY')
    return True


@dataclass
class LocalContactPlan(PendingPlan):
    """Local execution metadata; not an extension of any frozen G0 contract."""
    terminal_parameters: dict


def _local_contact_input_reason(observation, estimate, tracker, config):
    """Recheck the existing opportunities input semantics at actual adoption."""
    state = observation.vehicle
    now = state.timestamp
    if state.source not in ('SYNTHETIC_SENSORS','SENSOR_ESTIMATE','SENSOR_ESTIMATED_SYNTHETIC'):
        return 'SENSOR_STATE_REQUIRED'
    channels = estimate.get('channels',{})
    if (not estimate.get('world_alignment_observed') or
            not {'position','velocity','attitude','body_rate'} <= channels.keys() or
            not all(c.get('valid') for c in channels.values())):
        return 'ESTIMATE_UNAVAILABLE'
    acquired = [c.get('acquisition_s') for c in channels.values()]
    if any(t is None or not np.isfinite(t) or t > now+1e-9 or
           now-t > config['max_observation_age_s']+1e-9 for t in acquired):
        return 'MEASUREMENT_AGE'
    if any(c.get('delivery_s',np.inf) > now+1e-9 or
           c.get('epoch_id') != estimate['epoch_id'] or
           abs(c.get('represented_s',-np.inf)-now) > 1e-8 for c in channels.values()):
        return 'MEASUREMENT_TIME_OR_EPOCH'
    if not np.isfinite(np.r_[state.position,state.velocity,state.rotation.ravel(),
                             state.omega_body,tracker.expected_activation]).all():
        return 'NONFINITE_STATE'
    return None


def axis_for(target):
    axis = -np.r_[target.normal[:2], 0.]
    return axis / np.linalg.norm(axis)


def profiles(config):
    """Only the two already registered terminal surface-offset profiles."""
    return [(p['id'], p['surface_alignment']['center_slope_offset_m'])
            for p in config['release_profiles']]


def _alignment_candidates(config):
    feedback = config['green_guidance'].get('contact_feedback', {})
    alignments = feedback.get('alignment_candidates_s')
    if alignments is not None and (
            feedback.get('execution') != 'LOCAL_SENSOR_ESTIMATED_CONTACT'
            or not isinstance(alignments, list) or not 1 <= len(alignments) <= 2
            or any(type(value) not in (int, float) or not np.isfinite(value) or value <= 0
                   for value in alignments) or len(set(alignments)) != len(alignments)):
        raise ValueError('INVALID_LOCAL_ALIGNMENT_CANDIDATES')
    return alignments


def parameters_for(config, offset, duration, alignment=None, knot_position_offsets=None):
    cfg = dict(config, plan_durations_s=[float(duration)],
               plan_blend_s=[config['plan_blend_s'][0]])
    cfg.pop('release_profiles', None)
    cfg['contact_planning'] = dict(config['contact_planning'])
    cfg['contact_planning']['surface_alignment'] = dict(
        config['contact_planning']['surface_alignment'], center_slope_offset_m=offset)
    if alignment is not None:
        cfg['contact_alignment_s'] = float(alignment)
    if knot_position_offsets is not None:
        if len(knot_position_offsets) != 2 or not np.isfinite(knot_position_offsets).all():
            raise ValueError('INVALID_TERMINAL_KNOT_POSITION_OFFSETS')
        for key, value in zip(('braking_forward_waypoint', 'braking_vertical_waypoint'),
                              knot_position_offsets):
            cfg[key] = [float(value), *config[key][1:]]
    return cfg


def braking_descriptor(observation, parent, geometry, config, duration, offset):
    """Algebra of the existing two-stage longitudinal polynomial, no rollout."""
    cfg = parameters_for(config, offset, duration)
    start, end, _ = _profile_boundary(observation, cfg, geometry, parent)
    axis = axis_for(observation.target)
    travel = duration-config['contact_alignment_s']
    first = travel-config['forward_braking_s']
    initial = float(start[1]@axis)
    displacement = float((end[0]-start[0])@axis)
    braking = config['forward_braking_s']
    middle = (2*displacement-initial*first-float(end[1]@axis)*braking
              +float(end[2]@axis)*braking**2/5)/travel
    middle += config.get('braking_forward_waypoint', [0., 0.])[1]
    deficit = max(middle-initial, -middle, 0.)
    return dict(initial_forward_speed_m_s=initial,
        intermediate_forward_speed_m_s=middle, displacement_m=displacement,
        analytic_speed_deficit_m_s=deficit, first_phase_s=first)


def duration_seed(observation, geometry, config):
    state, target = observation.vehicle, observation.target
    axis = axis_for(target)
    endpoint, velocity, _, _ = geometry.terminal(target, config)
    distance = float((endpoint-state.position)@axis)
    # Trapezoidal stopping time is a seed, never a feasibility certificate.
    raw = 2*max(0., distance)/max(.1, float((state.velocity+velocity)@axis))
    bounds = config['green_guidance']['inverse_arrival']['duration_bounds_s']
    return float(np.clip(raw, *bounds)), raw


def _hinted_duration_seed(observation, estimate, parent, geometry, config, entry_hint, parent_identity,
                          query_s):
    seed, raw = duration_seed(observation, geometry, config)
    valid = (contact_feedback_enabled(config) and entry_hint is not None
        and parent_identity is not None and entry_hint.get('parent_identity') == parent_identity
        and entry_hint.get('epoch') == estimate['epoch_id']
        and entry_hint.get('parent_start_s') == parent.start
        and entry_hint.get('query_s', np.inf) <= query_s
        and query_s <= entry_hint.get('expires_s', -np.inf))
    if valid:
        seed = float(np.clip(entry_hint['parameters'][3],
            *config['green_guidance']['inverse_arrival']['duration_bounds_s']))
    return seed, raw, bool(valid)


def _normal_coast_selection(state, estimate, parent, tracker, geometry, config,
                            entry_hint, parent_identity, query_s):
    """Choose a shape/timing proposal; constant velocity is not a safety bound."""
    if state.observation is None:
        return None
    support = parent_support(parent, state.observation.vehicle.timestamp, 0., tracker.dt)
    if not support['passed']:
        return None
    if geometry is None:
        raise ValueError('NORMAL_COAST_REQUIRES_GEOMETRY')
    seed, _, _ = _hinted_duration_seed(state.observation, estimate, parent, geometry,
                                      config, entry_hint, parent_identity, query_s)
    duration = float(np.clip(.8*seed,
        *config['green_guidance']['inverse_arrival']['duration_bounds_s']))
    alignments = _alignment_candidates(config)
    alignment = alignments[0] if alignments is not None else config['contact_alignment_s']
    cfg = parameters_for(config, profiles(config)[0][1], duration, alignment)
    _, tail, _ = _profile_boundary(state.observation,
        dict(cfg, initialize_reference_from_estimate=True), geometry, parent)
    departure = state.observation.vehicle.timestamp+tracker.dt
    head = np.asarray(parent.at(departure))
    main_duration = duration-tracker.dt-alignment
    normal = np.asarray(state.observation.target.normal, dtype=float)
    normal = normal / np.linalg.norm(normal)
    offset = config['braking_forward_waypoint'][0]*axis_for(state.observation.target)
    offset = offset+np.array([0., 0., config['braking_vertical_waypoint'][0]])
    bias = float(offset@normal)
    coast = float((head[0]-tail[0]+head[1]*main_duration)@normal)
    if not np.isfinite([coast, bias, main_duration]).all() or main_duration <= 0.:
        raise ValueError('INVALID_NORMAL_COAST_SELECTION')
    return dict(scope='BASELINE_FIRST_PREFERRED_ALIGNMENT_HEURISTIC_NOT_SAFETY_BOUND',
        baseline_adoption_s=state.observation.vehicle.timestamp, departure_s=departure,
        duration_s=duration, alignment_s=alignment, main_duration_s=main_duration,
        normal_coast_m=coast, original_knot_normal_bias_m=bias, margin_m=coast-bias,
        remove_inward_bias=bool(bias < 0. and coast < bias))


def terminal_progress_reason(parent, candidate, sample_s):
    """Local replans refine an adopted window instead of restarting its clock.

    End time cannot drift. Preview is the first sampled crossing: its adjacent
    sign-transition bracket spans at most sample_s. Overlapping brackets prove
    neither delay nor exact simultaneity, and do not exclude earlier crossings
    missed between samples. This is not a swept-volume or recovery certificate.
    """
    if parent.contact_preview is None or candidate.contact_preview is None:
        return 'TERMINAL_PROGRESS_PREVIEW_REQUIRED'
    clocks = np.asarray([parent.end, candidate.end, sample_s,
        parent.contact_preview['time_s'], candidate.contact_preview['time_s']])
    if not np.isfinite(clocks).all() or sample_s <= 0.:
        return 'TERMINAL_PROGRESS_NONFINITE_CLOCK'
    if candidate.end > parent.end+1e-9:
        return 'TERMINAL_END_POSTPONED'
    if candidate.contact_preview['time_s']-sample_s > parent.contact_preview['time_s']+1e-9:
        return 'TERMINAL_CONTACT_POSTPONED'
    return None


def terminal_opportunities(observation, estimate, parent, tracker, held, config, specification,
                           *, baseline_states=None, terminal_replan=False, geometry=None,
                           entry_hint=None, parent_identity=None):
    """Optional shorter first terminal lead; guidance and exits retain their states."""
    feedback = config.get('green_guidance', {}).get('contact_feedback', {})
    lead = feedback.get('terminal_first_apply_lead_s')
    policy = feedback.get('normal_coast_selection', False)
    if type(policy) is not bool or (policy and lead is None):
        raise ValueError('INVALID_NORMAL_COAST_POLICY')
    if lead is None or terminal_replan:
        return (baseline_states if baseline_states is not None else opportunities(
            observation, estimate, parent, tracker, held, config, specification,
            **(dict(terminal_replan=True) if terminal_replan else {})))
    if (not config['green_guidance'].get('state_conditioned') or not feedback.get('enabled')
            or feedback.get('execution') != 'LOCAL_SENSOR_ESTIMATED_CONTACT'
            or type(lead) not in (int, float) or not np.isfinite(lead)
            or lead < config['plan_wall_deadline_s']+config['control_dt_s']-1e-9
            or lead > config['plan_apply_lead_s']
            or abs(lead/config['control_dt_s']-round(lead/config['control_dt_s'])) > 1e-9):
        raise ValueError('INVALID_LOCAL_TERMINAL_FIRST_LEAD')
    selection = None
    if policy:
        baseline_states = (baseline_states if baseline_states is not None else opportunities(
            observation, estimate, parent, tracker, held, config, specification))
        selection = _normal_coast_selection(baseline_states[0], estimate, parent, tracker,
            geometry, config, entry_hint, parent_identity, observation.vehicle.timestamp)
        if selection is None or not selection['remove_inward_bias']:
            return baseline_states
    local = dict(config, plan_apply_lead_s=lead)
    settings = dict(specification, handover_leads_s=[lead, *specification['handover_leads_s'][1:]])
    states = opportunities(observation, estimate, parent, tracker, held, local, settings)
    for state in states:
        state.provenance['lead_policy'] = dict(scope='INITIAL_LOCAL_TERMINAL_ONLY',
            first_lead_s=lead, guidance_minimum_lead_s=config['plan_apply_lead_s'])
        if selection is not None:
            state.provenance['lead_policy']['normal_coast_selection'] = selection
    return states


def descriptors(observation, estimate, parent, tracker, held, geometry, config, *, entry_hint=None,
                parent_identity=None, opportunity_states=None, terminal_replan=False):
    settings = config['green_guidance']['search']
    if terminal_replan and opportunity_states is not None:
        # A terminal parent requires current scope and commitment validation;
        # the navigation-only shared forecast must not bypass that admission.
        raise ValueError('TERMINAL_REPLAN_REQUIRES_LIVE_OPPORTUNITIES')
    states = (terminal_opportunities(observation, estimate, parent, tracker, held, config, settings,
                           geometry=geometry, entry_hint=entry_hint, parent_identity=parent_identity,
                           **(dict(terminal_replan=True) if terminal_replan else {}))
              if opportunity_states is None else opportunity_states)
    choices = []
    for index, state in enumerate(states):
        if state.observation is None:
            continue
        seed, raw, hint_valid = _hinted_duration_seed(state.observation, estimate, parent,
            geometry, config, entry_hint, parent_identity, observation.vehicle.timestamp)
        bounds = config['green_guidance']['inverse_arrival']['duration_bounds_s']
        available = parent.end-state.observation.vehicle.timestamp
        upper = min(bounds[1], available) if terminal_replan else bounds[1]
        if terminal_replan and upper < bounds[0]-1e-9:
            for profile, offset in profiles(config):
                choices.append(dict(identity=f'h{index}_remaining_{profile}',
                    opportunity=index, lead_s=state.observation.vehicle.timestamp-observation.vehicle.timestamp,
                    duration_s=available, profile=profile, center_offset_m=offset,
                    duration_seed_s=seed, unclipped_duration_seed_s=raw,
                    duration_hint_used=bool(hint_valid),
                    generation_rejection='TERMINAL_REMAINING_BELOW_DURATION_BOUND',
                    terminal_progress=dict(remaining_s=available, minimum_duration_s=bounds[0],
                        parent_end_s=parent.end, latest_contact_s=parent.contact_preview['time_s']),
                    analytic=dict(duration_seed_error_s=0., source='ADOPTED_TERMINAL_REMAINING_TIME')))
            continue
        upper = max(bounds[0], upper)
        seed = min(seed, upper)
        durations = sorted(set(float(np.clip(seed*f, bounds[0], upper)) for f in (.8, 1., 1.2)))
        for duration in durations:
            for profile, offset in profiles(config):
                if contact_feedback_enabled(config):
                    # This family solves inner derivatives; the old fixed-knot
                    # middle-speed equation does not describe it.
                    analytic = dict(duration_seed_error_s=abs(duration-seed),
                                    source=('FRESH_APPLIED_REQUEST_DURATION_HINT' if hint_valid else
                                            'CURRENT_DISTANCE_DURATION_SEED_NOT_QUALIFICATION'))
                else:
                    analytic = braking_descriptor(state.observation, parent, geometry, config, duration, offset)
                choice = dict(identity=f'h{index}_T{duration:.9g}_{profile}',
                    opportunity=index, lead_s=state.observation.vehicle.timestamp-observation.vehicle.timestamp,
                    duration_s=duration, profile=profile, center_offset_m=offset,
                    duration_seed_s=seed, unclipped_duration_seed_s=raw,
                    duration_hint_used=bool(hint_valid), analytic=analytic)
                if terminal_replan:
                    choice['terminal_progress'] = dict(remaining_s=available,
                        minimum_duration_s=bounds[0], parent_end_s=parent.end,
                        latest_contact_s=parent.contact_preview['time_s'])
                choices.append(choice)
    if contact_feedback_enabled(config):
        # The default grid keeps each lead/duration pair. Optional alignment
        # selection trades later descriptors for timing choices within nine slots.
        fixed_profile = profiles(config)[0][0]
        selected = [r for r in choices if r['profile']==fixed_profile]
        selected.sort(key=lambda r:(r['lead_s'],r['analytic']['duration_seed_error_s'],r['duration_s']))
        alignments = _alignment_candidates(config)
        if alignments is None:
            # A rejected long seed must not consume the independent screen and
            # authority budget before the shorter fixed-alignment member. Keep
            # every descriptor and its gates; alignment selection owns its order.
            selected.sort(key=lambda r:(r['lead_s'],r['duration_s']))
        if alignments is not None:
            bounds = np.asarray(config['flight_box_relative_m'])+observation.target.position
            if np.all(observation.vehicle.position>=bounds[0]) and np.all(observation.vehicle.position<=bounds[1]):
                expanded = [dict(row, alignment_s=float(alignment),
                                 identity=f"{row['identity']}_A{alignment:.9g}")
                            for row in selected for alignment in alignments]
                # Short durations supplied all four retained alignment witnesses.
                # Prefer the registered alignment across leads before its alternate;
                # this orders work only, without declaring omitted paths infeasible.
                expanded.sort(key=lambda row:(round(row['duration_s']/row['duration_seed_s'],9),
                    alignments.index(row['alignment_s']),row['lead_s']))
                return states, expanded[:9], expanded[9:]+[r for r in choices if r not in selected]
        return states, selected[:9], [r for r in choices if r not in selected[:9]]
    choices.sort(key=lambda row:(row['analytic']['analytic_speed_deficit_m_s'],
        row['lead_s'], row['duration_s'], row['profile']))
    return states, choices[:9], choices[9:]


def search(observation, estimate, parent, tracker, held, geometry, clearance, config,
           *, wall_deadline=None, diagnostic=False, clock=time.perf_counter, entry_hint=None,
           parent_identity=None, opportunity_states=None, terminal_replan=False,
           opportunity_tracking=None):
    began = clock()
    deadline = began+(config['green_guidance']['search']['diagnostic_wall_limit_s']
                      if diagnostic else config['plan_wall_deadline_s'])
    if wall_deadline is not None:
        deadline = min(deadline, wall_deadline)
    rows, accepted = [], []
    feedback = contact_feedback_enabled(config)
    diagnostics_used = 0
    rejected_diagnostic = None
    dense_stage_s = 0.
    try:
        states, selected, not_generated = descriptors(observation, estimate, parent, tracker,
                                                     held, geometry, config,entry_hint=entry_hint,
                                                     parent_identity=parent_identity, opportunity_states=opportunity_states,
                                                     **(dict(terminal_replan=True) if terminal_replan else {}))
    except ValueError as error:
        return dict(decision='CONTINUE_GUIDANCE', reason=str(error), candidates=[],
                    elapsed_s=clock()-began, generated=0, selected=None), None
    for choice in selected:
        state = states[choice['opportunity']]
        row = dict(choice, state=state.provenance, motor_activation_N=state.activation.tolist(),
                   generated=False, status='NOT_RUN', reason='SOLVER_DEADLINE')
        rows.append(row)
        if feedback and accepted:
            row['reason'] = 'QUALIFIED_EARLIER_CANDIDATE'
            continue
        if choice.get('generation_rejection'):
            row.update(status='FAIL', reason=choice['generation_rejection'])
            continue
        if clock() >= deadline:
            continue
        selection = state.provenance.get('lead_policy', {}).get('normal_coast_selection')
        if terminal_replan:
            selection = (getattr(parent, 'construction_receipt', None) or {}).get(
                'normal_coast_selection')
        # One query decision controls every shape, including diagnostics;
        # independent per-candidate decisions would alter early guidance.
        knot_offsets = [0., 0.] if selection is not None and selection['remove_inward_bias'] else None
        cfg = parameters_for(config, choice['center_offset_m'], choice['duration_s'],
                             choice.get('alignment_s'), knot_offsets)
        support = parent_support(parent, state.observation.vehicle.timestamp,
                                 0. if feedback else cfg['plan_blend_s'][0], tracker.dt)
        row['parent_support'] = support
        row['tracking_before_generation'] = (
            opportunity_tracking[choice['opportunity']] if opportunity_tracking is not None else
            tracking_margin(state.observation, parent, cfg))
        if not support['passed']:
            row.update(status='FAIL', reason=support['reason'])
            continue
        bounds = np.asarray(cfg['flight_box_relative_m'])+state.observation.target.position
        outside = (np.any(state.observation.vehicle.position < bounds[0]) or
                   np.any(state.observation.vehicle.position > bounds[1]))
        if outside:
            row.update(status='FAIL', reason='ENTRY_OUTSIDE_TERMINAL_ENVELOPE',
                       entry_margin_m=float(np.minimum(state.observation.vehicle.position-bounds[0],
                           bounds[1]-state.observation.vehicle.position).min()))
            if not feedback:
                continue
            row['diagnostic_only_outside_entry'] = True
            if diagnostics_used >= 1 or rejected_diagnostic is not None:
                row['generation_skipped'] = 'OUTSIDE_ENTRY_ALREADY_DIAGNOSED'
                continue
        attempts = []
        constructed = []
        factory = None
        boundary = None
        if feedback:
            from .minco_terminal import generate
            boundary = _profile_boundary(state.observation,
                dict(cfg, initialize_reference_from_estimate=True), geometry, parent)
            def factory(*args):
                reference = generate(*args, prepared_boundary=boundary)
                if selection is not None:
                    reference.construction_receipt['normal_coast_selection'] = selection
                return reference
        candidate = _plan_profile(state.observation, cfg, geometry, tracker, parent,
                                  state.activation, diagnostics=attempts,
                                  **(dict(candidate_factory=factory,reference_observer=constructed.append,
                                          prepared_boundary=boundary)
                                     if feedback else {}))
        row.update(generated=any(x['rejection']!='BLEND_WINDOW' for x in attempts),
                   status='FAIL', reason=attempts[-1]['rejection'] if attempts else 'NO_CANDIDATE',
                   attempts=attempts)
        if feedback:
            row['generated'] = bool(constructed)
            row['original_precheck_reason'] = row['reason']
            if outside:
                row['reason'] = 'ENTRY_OUTSIDE_TERMINAL_ENVELOPE'
            if constructed:
                row['construction'] = constructed[-1].construction_receipt
            # Feedback is a request, not qualification. One coarse diagnostic
            # leaves time for the unchanged dense screen and executable exit.
            if constructed and candidate is None and rejected_diagnostic is None:
                rejected_diagnostic = (row, constructed[-1], state.observation, cfg)
        if candidate is not None and terminal_replan:
            progress_reason = terminal_progress_reason(parent, candidate, tracker.dt)
            if progress_reason is not None:
                row.update(reason=progress_reason, terminal_progress_rejection=progress_reason)
                candidate = None
        if candidate is not None and not outside and clock() < deadline:
            remaining = deadline-clock() if feedback else 0.
            if feedback and remaining < dense_stage_s:
                # Dense screens are not preemptible. A cost observed earlier
                # in this query is a scheduling hint, never infeasibility or
                # a worst-case bound. Preserve room for the checked exit.
                row.update(status='NOT_RUN', reason='DENSE_SCREEN_BUDGET', elapsed_s=clock()-began,
                    dense_stage=dict(status='NOT_RUN', remaining_s=remaining,
                                     previous_maximum_wall_s=dense_stage_s))
                if rejected_diagnostic is None:
                    rejected_diagnostic = (row, candidate, state.observation, cfg)
                continue
            screen_began = clock() if feedback else 0.
            checked = sampled_screen(candidate, state.observation, geometry, tracker, cfg,
                state.activation, dt=config['green_guidance']['search']['dense_sample_s'])
            if feedback:
                dense_stage_s = max(dense_stage_s, clock()-screen_began)
            row['independent'] = checked
            row['reason'] = 'INDEPENDENT_SCREEN'
            if checked['status']=='SAMPLED_PASS':
                # Preserve the observed parent residual: re-anchoring must not
                # manufacture a zero uncertainty/tracking allowance.
                margin = tracking_margin(state.observation, parent, cfg, checked['footprint_reserve'])
                row['tracking'] = margin
                row['reason'] = 'TRACKING_NOT_SETTLED'
                if margin['passed']:
                    passed, reason = clearance.check(parent, observation.vehicle.timestamp, deadline,
                        dt=config['green_guidance']['search']['scene_sample_s'], end_at=candidate.start)
                    if passed:
                        passed, reason = clearance.check(candidate, candidate.start, deadline,
                            dt=config['green_guidance']['search']['scene_sample_s'])
                    row['scene'] = dict(passed=passed, reason=reason, swept_certificate=False)
                    row['reason'] = reason or 'SPLICE_DISCONTINUITY'
                    if passed and continuous(parent,candidate,candidate.start,tracker,state.observation.vehicle):
                        row.update(status='OFFLINE_FEASIBLE', reason=None)
                        accepted.append(((checked['footprint_reserve']['minimum_reserve_m'],
                            -checked['coast_speed_squared_m2_s2'], -candidate.start, -choice['duration_s']),
                            row, candidate, cfg))
        if (feedback and constructed and row['reason'] is not None
                and rejected_diagnostic is None):
            rejected_diagnostic = (row, constructed[-1], state.observation, cfg)
        row['elapsed_s'] = clock()-began
        if clock() > deadline:
            row['constraint_reason_before_deadline'] = row['reason']
            row.update(status='FAIL', reason='SOLVER_DEADLINE')
            accepted = [item for item in accepted if item[1] is not row]
    # Descriptive diagnostics cannot delay a later fully qualified candidate.
    # They inform upstream guidance only after the executable search failed.
    if not accepted and rejected_diagnostic is not None and clock() < deadline:
        from .contact_diagnostics import diagnose
        row, rejected, rejected_observation, rejected_config = rejected_diagnostic
        row['contact_diagnostic'] = diagnose(rejected, rejected_observation, geometry,
                                             rejected_config, dt=.005)
        diagnostics_used += 1
    chosen = max(accepted,key=lambda item:item[0]) if accepted else None
    elapsed = clock()-began
    timely = clock() <= deadline and elapsed <= config['plan_wall_deadline_s']
    report = dict(decision='ADOPT' if chosen and timely and not diagnostic else 'CONTINUE_GUIDANCE',
        reason=None if chosen else 'NO_SCREENED_CANDIDATE', candidates=rows,
        descriptor_only_not_generated=not_generated, selected=None if chosen is None else chosen[1]['identity'],
        elapsed_s=elapsed, within_online_deadline=timely,
        selected_parameters=None if chosen is None else dict(duration_s=chosen[1]['duration_s'],
            center_offset_m=chosen[1]['center_offset_m'],
            **(dict(knot_position_offsets_m=[chosen[3]['braking_forward_waypoint'][0],
                                             chosen[3]['braking_vertical_waypoint'][0]])
               if chosen[1].get('construction', {}).get('normal_coast_selection') is not None else {}),
            **(dict(alignment_s=chosen[1]['alignment_s']) if 'alignment_s' in chosen[1] else {})),
        selection_policy=('FIRST_FULLY_QUALIFIED_IN_DESCRIPTOR_ORDER' if feedback else
                          'MAXIMUM_RESERVE_THEN_COAST_OVER_ALL_QUALIFIED'),
        diagnostic_maximum_sample_dt_s=.005 if feedback else None,
        runtime_adoption=False, recovery='LOCAL_PROXY_ONLY_UNVALIDATED_AFTER_IMPACT')
    report['generated'] = sum(r['generated'] for r in rows)
    report['diagnostic_calls'] = diagnostics_used
    report['generator'] = 'DYNAMIC_PARENT_C3_MINIMUM_SNAP' if feedback else 'ORIGINAL_COORDINATE_BRAKING'
    if terminal_replan:
        report['timing_policy'] = 'NONEXTENDING_END_WITH_SAMPLED_CONTACT_INTERVALS'
        if chosen is None and rows and all(r.get('generation_rejection') for r in rows):
            report['reason'] = 'TERMINAL_REMAINING_BELOW_DURATION_BOUND'
    return report, chosen[2] if chosen and timely and not diagnostic else None


def entry_requirement(observation, estimate, parent, geometry, config, report):
    """Project measured speed and available duration into an entry region.

    The longitudinal projection uses exactly the existing middle-speed equation.
    Height/vz warm starts interpolate the archived inverse model; their validity
    is not inherited. Actual attitude, rates, actuator and parent are never reset.
    """
    if contact_feedback_enabled(config):
        from .approach_feedback import requirement
        return requirement(observation,estimate,parent,geometry,config,report)
    state, target = observation.vehicle, observation.target
    axis = axis_for(target)
    rows = sorted([r for r in config['green_guidance']['inverse_arrival']['contracts']
                   if r['eligible']], key=lambda r:r['distance_m'])
    distances = [r['distance_m'] for r in rows]
    measured_distance = float((target.position-state.position)@axis)
    measured_speed = float(state.velocity@axis)
    requested_speed = float(np.clip(measured_speed, .3, .7))
    desired_distance = float(np.clip(measured_distance-measured_speed*config['plan_period_s'],
                                     min(distances), max(distances)))
    parameter = lambda index:float(np.interp(desired_distance, distances,
                                           [r['parameters'][index] for r in rows]))
    duration = float(np.clip(parameter(3)*parameter(0)/requested_speed,
        *config['green_guidance']['inverse_arrival']['duration_bounds_s']))
    endpoint, velocity, acceleration, _ = geometry.terminal(target, config)
    aligned = config['contact_alignment_s']; braking = config['forward_braking_s']
    end_position = endpoint-aligned*velocity+.5*aligned**2*acceleration
    end_velocity = velocity-aligned*acceleration
    travel = duration-aligned
    waypoint_speed = config['braking_forward_waypoint'][1]
    allowed_displacement = .5*((requested_speed-waypoint_speed)*travel
        +requested_speed*(travel-braking)+float(end_velocity@axis)*braking
        -float(acceleration@axis)*braking**2/5)
    maximum_distance = float((target.position-end_position)@axis)+allowed_displacement
    desired_distance = float(np.clip(min(desired_distance, maximum_distance), min(distances), max(distances)))
    goal = target.position-desired_distance*axis
    height, vz = parameter(1), parameter(2)
    goal[2] += height
    velocity_goal = requested_speed*axis+np.array([0.,0.,vz])
    reasons = sorted(set(row['reason'] for row in report.get('candidates',[]) if row.get('reason')))
    deficit = dict(distance_to_requested_region_m=measured_distance-desired_distance,
        forward_speed_m_s=measured_speed-requested_speed,
        height_m=float(state.position[2]-goal[2]), vertical_speed_m_s=float(state.velocity[2]-vz),
        lateral_m=float((state.position-goal)@np.cross([0.,0.,1.],axis)))
    return dict(source='STATE_CONDITIONED_INVERSE_REQUIREMENT', desired_not_observed=True,
        query_s=state.timestamp, state_time_s=estimate['state_time_s'], epoch=estimate['epoch_id'],
        expires_s=state.timestamp+config['plan_period_s'], parent_start_s=parent.start,
        distance_m=desired_distance, position_m=goal.tolist(), velocity_m_s=velocity_goal.tolist(),
        parameters=[requested_speed,height,vz,duration], limiting_reasons=reasons,
        measured_deficit=deficit, analytic_maximum_distance_m=maximum_distance,
        old_inverse_rows_role='INTERPOLATED_INITIAL_GUESS_NOT_QUALIFICATION',
        confidence='UNCALIBRATED_MODEL_REQUEST', physical_reachability='NOT_RUN')


def adjustment_choices(observation, tracker, config, parent, requirement):
    """At most two moving proposals; the third slot belongs to original BRAKE."""
    cfg = dict(config, green_guidance=dict(config['green_guidance']))
    inverse = dict(cfg['green_guidance']['inverse_arrival'])
    contracts = []
    feedback = contact_feedback_enabled(config)
    for scale in ((1., .5) if feedback else (1., .8)):
        values = list(requirement['parameters'])
        if feedback:
            baseline = requirement['baseline_parameters']
            values = [base+scale*(value-base) for base,value in zip(baseline,values)]
        else:
            values[0] = max(.3, values[0]*scale)
        axis = axis_for(observation.target)
        distance = float((observation.target.position-observation.vehicle.position)@axis)
        # An entry region is a place to make a decision, not the reference's
        # endpoint. Preserve enough moving tail to query while inside it.
        from .green_guidance import moving_duration_floor
        reserve = moving_duration_floor(config, observation.vehicle.timestamp,
            next_query=requirement.get('query_s', observation.vehicle.timestamp)+config['plan_period_s'])
        speed = float(observation.vehicle.velocity@axis)
        available = None
        if feedback and config['green_guidance']['contact_feedback'].get('moving_splice')=='DIRECT_PARENT_C3':
            # Lifetime and available distance constrain the SAME proposal.
            # Never lengthen its endpoint through the navigation boundary.
            bounds = np.asarray(config.get('navigation', {}).get(
                'corridor_relative_m', config['flight_box_relative_m']))+observation.target.position
            forward_limits = [(bounds[1,i]-observation.vehicle.position[i])/axis[i]
                if axis[i]>0 else (bounds[0,i]-observation.vehicle.position[i])/axis[i]
                for i in range(3) if abs(axis[i])>1e-12]
            available = float(min(forward_limits))
            maximum_speed = 2*available/reserve-speed
            values[0] = min(values[0], maximum_speed)
            if values[0] < config['green_guidance']['minimum_moving_speed_m_s']:
                continue
        minimum_travel = .5*reserve*(speed+values[0])
        travel = max(distance-requirement['distance_m'], minimum_travel)
        if available is not None:
            travel = min(travel, available)
        endpoint_distance = distance-travel
        contract = dict(eligible=True,distance_m=endpoint_distance,parameters=values)
        if feedback:
            goal = np.asarray(requirement['position_m']).copy()
            across = np.cross([0.,0.,1.],axis)
            goal += (float((observation.target.position-goal)@axis)-endpoint_distance)*axis
            goal += (1.-scale)*float((observation.vehicle.position-goal)@across)*across
            goal[2] = observation.target.position[2]+values[1]
            contract.update(position_m=goal.tolist(), velocity_m_s=(
                np.asarray(requirement['velocity_m_s'])+(values[0]-requirement['parameters'][0])*axis
                +np.array([0.,0.,values[2]-requirement['parameters'][2]])).tolist(),
                source='CONTACT_CONSTRAINT_FEEDBACK')
        contracts.append(contract)
    inverse['contracts'] = contracts
    cfg['green_guidance']['inverse_arrival'] = inverse
    # guided_arrival only generates references here; eligible marks permission
    # to propose, not validation. Each generated reference is checked by caller.
    proposals = guided_arrival(observation,tracker,cfg,parent,limit=2)
    for _,_,details in proposals:
        details['requested_entry_region_distance_m']=requirement['distance_m']
        details['reference_endpoint_is_entry_point']=False
        details['lifetime_distance_joint_proposal']=bool(feedback and
            config['green_guidance']['contact_feedback'].get('moving_splice')=='DIRECT_PARENT_C3')
    return proposals


@dataclass(frozen=True)
class NoncontactPrefix(Reference):
    """One immutable reference/authority package, with an exact terminal prefix."""
    terminal_reference: Reference | None = None
    brake_reference: Reference | None = None
    terminal_parameters: dict | None = None

    @property
    def end(self):
        return self.brake_reference.end

    def at(self, now):
        return (self.terminal_reference if now < self.brake_reference.start
                else self.brake_reference).at(now)

    def samples(self, times):
        times = np.asarray(times)
        values = np.empty((4,len(times),3))
        before = times < self.brake_reference.start
        if before.any():
            values[:,before] = self.terminal_reference.samples(times[before])
        if (~before).any():
            values[:,~before] = self.brake_reference.samples(times[~before])
        return values


def prefix_package(terminal, parameters, predicted, tracker, geometry, strict_clearance,
                   config, deadline, activation=None):
    from .green_guidance import approach_reference
    from .asm2_contact_control import _reference_attitude_and_rate, Observation
    from .terminal_selection import prefix_screening_parameters
    dt = config['control_dt_s']
    # One full control tick beyond the entire original splice is observable.
    switch = terminal.start+terminal.blend+terminal.blend_delay_s+dt
    until = switch+config['plan_blend_s'][0]+dt
    contact = terminal.contact_preview['time_s']
    if until > contact-config['terminal_commit_s']:
        return None, dict(passed=False,reason='NO_POST_BLEND_PRECOMMIT_EXIT_WINDOW',
            switch_s=switch, brake_blend_until_s=until, commit_start_s=contact-config['terminal_commit_s'])
    p,v,a,j = terminal.at(switch)
    rotations,rates = _reference_attitude_and_rate(np.array([a]),np.array([j]))
    # Reference state is explicitly a model forecast for the future exit,
    # never substituted for the current observation at dispatch.
    future = replace(predicted.vehicle,position=p,velocity=v,rotation=rotations[0],
                     omega_body=rotations[0].T@rates[0],timestamp=switch)
    obs = Observation(future,predicted.target)
    brake = approach_reference(obs,tracker,config,predicted.target.position,terminal,kind='BRAKE')
    if not parent_support(terminal,switch,brake.blend,brake.blend_delay_s)['passed']:
        return None,dict(passed=False,reason='EXIT_PARENT_SUPPORT')
    reference = NoncontactPrefix(terminal.trajectory,terminal.start,terminal.previous,
        terminal.blend,terminal.aligned,None,terminal.blend_delay_s,
        terminal.forward_segments,terminal.forward_axis,terminal.vertical_segments,
        terminal,brake,prefix_screening_parameters(parameters))
    local = dict(config)
    # A prefix adopted as terminal must remain within the original local box.
    passed = adjustment_feasible(predicted,reference,tracker,local,
        tracker.expected_activation if activation is None else activation)
    reason = None if passed else 'PREFIX_AND_BRAKE_DYNAMICS'
    if passed:
        passed,reason = strict_clearance.check(reference,reference.start,deadline)
    return (reference if passed and time.perf_counter()<=deadline else None,
            dict(passed=passed and time.perf_counter()<=deadline,
                 reason=reason or (None if time.perf_counter()<=deadline else 'SOLVER_DEADLINE'),
                 switch_s=switch, brake_blend_until_s=until, contact_s=contact,
                 assumption='REFERENCE_FORECAST_NOT_MEASURED_FUTURE_STATE'))


def terminal_rejection_support(parent, application_s, config, dt, *, now):
    """Time for a fresh, independently qualified brake after a rejected apply.

    This is only parent-domain support, never future brake feasibility. A new
    query owns its own current state, epoch, motor history and original budget.
    """
    application_tick = float(np.ceil((application_s-1e-9)/dt)*dt)
    query = application_tick+dt
    lead = min(config['green_guidance']['search']['handover_leads_s'])
    brake_apply = float(np.ceil((query+lead-1e-9)/dt)*dt)
    required = brake_apply+config['plan_blend_s'][0]+dt
    start = max(now, parent.start)
    support = parent_support(parent, start, 0., required-start)
    return dict(passed=support['passed'], next_query_s=query,
        brake_application_s=brake_apply, required_until_s=required,
        parent_support=support, scope='TIME_SUPPORT_ONLY_FRESH_BRAKE_VALIDATION_REQUIRED')


def update(guide, observation, estimate, tracker, geometry):
    """Opt-in closed loop; all branches keep the original absolute deadline."""
    from .green_guidance import approach_reference
    now = observation.vehicle.timestamp
    cfg = guide.config
    prefix_gate = getattr(guide,'prefix_gate',None)
    local_contact = validate_local_contact_execution(cfg,
        handover_gate=getattr(guide,'handover_gate',None), prefix_gate=prefix_gate)
    if guide.pending is not None and now+1e-9 >= guide.pending.reference.start:
        p = guide.pending
        reason = p.invalid_reason(now=now,parent=guide.identity,epoch=estimate['epoch_id'],
            valid=estimate['world_alignment_observed'] and all(c['valid'] for c in estimate['channels'].values()))
        deadline = time.perf_counter()+cfg['plan_wall_deadline_s']
        support = None
        terminal_revalidation = None
        if reason is None and p.kind=='MOVING':
            support = guide.moving_support(p.reference,now)
            reason = support['reason']
        if reason is None and p.kind=='TERMINAL':
            if not local_contact:
                reason = 'LOCAL_CONTACT_EXECUTION_NOT_ENABLED'
            elif not isinstance(p,LocalContactPlan):
                reason = 'LOCAL_CONTACT_PARAMETERS_MISSING'
            if reason is None:
                reason = _local_contact_input_reason(observation,estimate,tracker,cfg)
            if reason is None:
                # Terminal qualification retains its own physical limits. The
                # navigation adjustment checker has a different tilt/speed scope.
                local = p.terminal_parameters
                check = sampled_screen(p.reference,observation,geometry,tracker,
                    local,tracker.expected_activation,
                    dt=cfg['green_guidance']['search']['dense_sample_s'])
                margin = tracking_margin(observation,guide.current,local,
                                          check.get('footprint_reserve'))
                terminal_revalidation = dict(screen=check,tracking=margin)
                if check['status']!='SAMPLED_PASS' or not margin['passed']:
                    reason = 'APPLICATION_TERMINAL_REVALIDATION'
                else:
                    clear,reason = guide.clearance.check(p.reference,now,deadline)
                    if not clear:
                        reason = reason or 'APPLICATION_GEOMETRY'
        if reason is None and p.kind!='TERMINAL':
            local = cfg if p.kind=='TERMINAL_PREFIX' else guide.adjustment_config
            if not adjustment_feasible(observation,p.reference,tracker,local,tracker.expected_activation):
                reason = 'APPLICATION_FEASIBILITY_FAILED'
            else:
                clear,reason = guide.strict_clearance.check(p.reference,now,deadline)
                if not clear:
                    reason = reason or 'APPLICATION_GEOMETRY'
        if reason is None and p.kind=='TERMINAL_PREFIX':
            check = sampled_screen(p.reference.terminal_reference,observation,geometry,tracker,
                p.reference.terminal_parameters,tracker.expected_activation,
                dt=cfg['green_guidance']['search']['dense_sample_s'])
            margin = tracking_margin(observation,guide.current,cfg,
                                      check.get('footprint_reserve'))
            if check['status']!='SAMPLED_PASS' or not margin['passed']:
                reason = 'APPLICATION_TERMINAL_REVALIDATION'
        if reason is None and not continuous(guide.current,p.reference,now,tracker,observation.vehicle):
            reason = 'APPLICATION_COMMAND_DISCONTINUITY'
        if time.perf_counter()>deadline:
            reason = 'APPLICATION_DEADLINE'
        if reason is None and p.kind=='TERMINAL_PREFIX':
            reason = 'MISSING_NONCONTACT_AUTHORITY' if prefix_gate is None else prefix_gate.authorize(
                p,guide.current,estimate,tracker)
            if prefix_gate is not None and time.perf_counter()>deadline:
                # authorize may already have made the ACK effective. Preserve
                # that evidence and stop before issuing a command; cancel is
                # not an authority rollback at this point.
                guide.events.append(dict(time_s=now,kind=p.kind,
                    status='FAILED_AFTER_AUTHORIZATION',reason='APPLICATION_AUTHORIZATION_DEADLINE',
                    identity=p.identity,parent=p.parent,epoch=p.epoch,
                    authorization_reason=reason))
                guide.pending = guide.pending_arrival = None
                raise RuntimeError('APPLICATION_AUTHORIZATION_DEADLINE')
        if reason is not None and p.kind=='TERMINAL_PREFIX' and prefix_gate is not None:
            prefix_gate.cancel(reason,now)
        if reason is None:
            guide.current,guide.identity,guide.kind = p.reference,p.identity,p.kind
            guide.terminal = p.kind=='TERMINAL'
            if p.kind=='TERMINAL_PREFIX':
                guide.handover_gate = prefix_gate
            guide.arrival_requirement = guide.pending_arrival
            if guide.arrival_requirement is not None and contact_feedback_enabled(cfg):
                guide.arrival_requirement = dict(guide.arrival_requirement,
                    request_parent_start_s=guide.arrival_requirement['parent_start_s'],
                    parent_start_s=guide.current.start,parent_identity=guide.identity)
        guide.events.append(dict(time_s=now,kind=p.kind,status='APPLIED' if reason is None else 'REJECTED',
            reason=reason,identity=p.identity,parent=p.parent,epoch=p.epoch,
            position_m=observation.vehicle.position.tolist(),velocity_m_s=observation.vehicle.velocity.tolist(),
            motor_estimate_N=tracker.expected_activation.tolist(),successor_support=support,
            terminal_revalidation=terminal_revalidation,
            execution_scope='LOCAL_SENSOR_ESTIMATED_CONTACT' if p.kind=='TERMINAL' else None))
        guide.pending = guide.pending_arrival = None
        if reason is not None and p.kind == 'TERMINAL':
            # Application already used this tick's budget. Retry on the next
            # control tick, with fresh inputs, rather than waiting a full period.
            guide.next_query = now+tracker.dt
            guide.events[-1]['retry_query_s'] = guide.next_query
    if guide.terminal:
        return guide._dispatch('APPROACH',estimate,now)
    if isinstance(guide.current,NoncontactPrefix):
        phase = ('GUIDANCE_EXIT' if now>=guide.current.end else
                 'GUIDANCE_BRAKE' if now>=guide.current.brake_reference.start else 'TERMINAL_PREFIX')
        return guide._dispatch(phase,estimate,now)
    if guide.kind=='BRAKE':
        if now>=guide.current.end:
            guide.kind='EXIT'
        return guide._dispatch('GUIDANCE_'+guide.kind,estimate,now)
    if guide.kind=='EXIT':
        return guide._dispatch('GUIDANCE_EXIT',estimate,now)
    if guide.pending is not None or now+1e-9<guide.next_query:
        return guide._dispatch('GUIDANCE_MOVING',estimate,now)
    began = time.perf_counter(); whole_deadline=began+cfg['plan_wall_deadline_s']
    # This reserve is part of, not additional to, the original 30 ms query.
    deadline=whole_deadline-.001 if contact_feedback_enabled(cfg) else whole_deadline
    guide.next_query=now+cfg['plan_period_s']
    held=guide.last_command if guide.last_command is not None else tracker.expected_activation
    # The absolute whole-query deadline also covers guidance, exit and authority.
    # No phase receives a new allowance when terminal search finishes.
    settling = (getattr(guide.current,'construction_receipt',None) or {}).get(
        'transverse_settling_at_s',guide.current.start+guide.current.blend+guide.current.blend_delay_s)
    ready = now >= settling-1e-9
    continuing = guide.moving_support(guide.current,now)
    try:
        states=opportunities(observation,estimate,guide.current,tracker,held,cfg,
                             cfg['green_guidance']['search'])
        terminal_states=terminal_opportunities(observation,estimate,guide.current,tracker,held,cfg,
            cfg['green_guidance']['search'],baseline_states=states,geometry=geometry,
            entry_hint=guide.arrival_requirement,parent_identity=guide.identity)
    except ValueError as error:
        guide.events.append(dict(time_s=now,kind='STATE_CONDITIONED_QUERY',status='REJECTED',
            reason=str(error),solve_wall_s=time.perf_counter()-began,parent=guide.identity,
            epoch=estimate['epoch_id']))
        return guide._dispatch('GUIDANCE_MOVING',estimate,now)
    attempts=[]
    adjustment_state=next((s for s in states if s.observation is not None and parent_support(
        guide.current,s.observation.vehicle.timestamp,cfg['plan_blend_s'][0],tracker.dt)['passed']),None)
    checked_brake=None
    brake_checked=False

    def check_brake(*, prechecked=False):
        # This fallback belongs to this query's parent, epoch, predicted state
        # and command-derived motor history. Never carry it into another query.
        if time.perf_counter()>=deadline:
            attempts.append(dict(kind='BRAKE',passed=False,reason='SOLVER_DEADLINE',
                                 prechecked=prechecked))
            return None
        if adjustment_state is None:
            attempts.append(dict(kind='BRAKE',passed=False,reason='BRAKE_PARENT_SUPPORT',
                                 prechecked=prechecked))
            return None
        state=adjustment_state
        brake=approach_reference(state.observation,tracker,cfg,guide.marker,guide.current,kind='BRAKE')
        passed=adjustment_feasible(state.observation,brake,tracker,guide.adjustment_config,state.activation)
        reason=None if passed else 'BRAKE_DYNAMICS'
        if passed:passed,reason=guide.strict_clearance.check(brake,brake.start,deadline)
        if passed and not continuous(guide.current,brake,brake.start,tracker,state.observation.vehicle):
            passed,reason=False,'BRAKE_DISCONTINUITY'
        if time.perf_counter()>deadline:
            passed,reason=False,'SOLVER_DEADLINE'
        attempts.append(dict(kind='BRAKE',passed=passed,reason=reason,prechecked=prechecked))
        return brake if passed else None

    if local_contact and not continuing['passed']:
        checked_brake=check_brake(prechecked=True)
        brake_checked=True
    # A terminal needs no subsequent adjustment. Its complete qualification may
    # use the same work deadline after settling too. When continuation is short,
    # a checked brake is prepared first; an unavailable brake is reported, not
    # turned into a fictitious reserve or an additional terminal-input gate.
    terminal_deadline = (deadline if local_contact else min(deadline,began+.024)) \
        if contact_feedback_enabled(cfg) else deadline
    budget_tracking_ready = None
    opportunity_tracking = None
    next_period_brake_support = terminal_rejection_support(
        guide.current, now+cfg['plan_period_s']-tracker.dt, cfg, tracker.dt, now=now)
    if local_contact and checked_brake is not None:
        # Historical entry reserves are only a cost-allocation hint here, not
        # a bound on every candidate's footprint or an extra admission gate.
        opportunity_tracking = {index: tracking_margin(s.observation,guide.current,cfg,None)
            for index,s in enumerate(terminal_states) if s.observation is not None}
        readiness = [margin['passed'] for margin in opportunity_tracking.values()]
        if readiness and all(value is False for value in readiness):
            budget_tracking_ready = False
        elif any(value is True for value in readiness):
            budget_tracking_ready = True
        # Dense screens are not preemptible. Leave room for their final stage
        # and a checked adjustment/exit when tracking is also unsettled.
        # This soft allocation never extends the absolute whole-query deadline.
        if budget_tracking_ready is False or not next_period_brake_support['passed']:
            terminal_deadline = min(terminal_deadline, whole_deadline-.010)
    report,terminal = search(observation,estimate,guide.current,tracker,held,geometry,guide.clearance,cfg,
                             wall_deadline=terminal_deadline,entry_hint=guide.arrival_requirement,
                             parent_identity=guide.identity,opportunity_states=terminal_states,
                             opportunity_tracking=opportunity_tracking)
    requirement=entry_requirement(observation,estimate,guide.current,geometry,cfg,report)
    previous_requirement=getattr(guide,'last_entry_requirement',None)
    if previous_requirement is not None:
        requirement['previous_request_observed_error_m']=float(np.linalg.norm(
            observation.vehicle.position-np.asarray(previous_requirement['position_m'])))
        requirement['previous_request_query_s']=previous_requirement['query_s']
    guide.last_entry_requirement=requirement
    candidate=predicted=None;kind=None; candidate_parameters=None
    if terminal is not None:
        selected=next(s for s in terminal_states if s.observation is not None and abs(s.observation.vehicle.timestamp-terminal.start)<1e-8)
        settings=report['selected_parameters']
        local=parameters_for(cfg,settings['center_offset_m'],settings['duration_s'],
                             settings.get('alignment_s'),settings.get('knot_position_offsets_m'))
        rejection_support = terminal_rejection_support(guide.current, terminal.start, cfg, tracker.dt, now=now)
        if local_contact:
            if not rejection_support['passed']:
                if not brake_checked:
                    checked_brake = check_brake(prechecked=True)
                    brake_checked = True
                if checked_brake is not None:
                    attempts.append(dict(kind='TERMINAL', passed=False,
                        reason='TERMINAL_REJECTION_BRAKE_SUPPORT', rejection_support=rejection_support))
                    candidate, kind, predicted = checked_brake, 'BRAKE', adjustment_state.observation.vehicle
            if candidate is None:
                # An unavailable exit does not invalidate an independently
                # qualified terminal. Report missing retry support rather than
                # inventing a brake or an extra terminal-admission threshold.
                candidate,kind,predicted=terminal,'TERMINAL',selected.observation.vehicle
                candidate_parameters=local
                attempts.append(dict(kind=kind,passed=True,reason=None,
                    execution_scope='LOCAL_SENSOR_ESTIMATED_CONTACT',recovery='UNVALIDATED',
                    rejection_support=rejection_support))
        else:
            candidate,exit_check=prefix_package(terminal,local,selected.observation,tracker,geometry,
                guide.strict_clearance,cfg,deadline,selected.activation)
            attempts.append(dict(kind='TERMINAL_PREFIX',**exit_check))
            if candidate is not None:
                kind,predicted='TERMINAL_PREFIX',selected.observation.vehicle
    # No repeated moving replacements during a still-supported blend. Search
    # nevertheless occurs; a qualified terminal can supersede it continuously.
    if candidate is None and (ready or not continuing['passed']) and time.perf_counter()<deadline:
        selected=adjustment_state
        if selected is not None:
            choices=adjustment_choices(selected.observation,tracker,cfg,guide.current,requirement)
            for _,ref,_ in choices:
                if time.perf_counter()>=deadline:break
                support=guide.moving_support(ref,now)
                passed=support['passed'];reason=support['reason']
                if passed:
                    passed=adjustment_feasible(selected.observation,ref,tracker,guide.adjustment_config,selected.activation)
                    reason=None if passed else 'GUIDANCE_DYNAMICS'
                if passed:passed,reason=guide.strict_clearance.check(ref,ref.start,deadline)
                if passed and not continuous(guide.current,ref,ref.start,tracker,selected.observation.vehicle):
                    passed,reason=False,'GUIDANCE_DISCONTINUITY'
                attempts.append(dict(kind='MOVING',passed=passed,reason=reason,successor_support=support))
                if passed:
                    candidate,predicted,kind=ref,selected.observation.vehicle,'MOVING';break
        if candidate is None and time.perf_counter()<deadline:
            if not brake_checked:
                checked_brake=check_brake()
                brake_checked=True
            if checked_brake is not None:
                candidate,predicted,kind=checked_brake,adjustment_state.observation.vehicle,'BRAKE'
    # The final bookkeeping reserve may dispatch an already checked fallback;
    # it must not start any new dynamics/geometry work after the work deadline.
    if candidate is None and checked_brake is not None and time.perf_counter()<whole_deadline:
        candidate,predicted,kind=checked_brake,adjustment_state.observation.vehicle,'BRAKE'
    gate_reason=None
    dispatch_deadline=whole_deadline if local_contact else deadline
    if candidate is not None and time.perf_counter()<dispatch_deadline:
        guide.serial+=1
        pending=PendingPlan(candidate,kind,guide.serial,guide.identity,estimate['epoch_id'],now,
            min(c['acquisition_s'] for c in estimate['channels'].values()),now,candidate.start+tracker.dt)
        if kind=='TERMINAL':
            pending=LocalContactPlan(**vars(pending),terminal_parameters=candidate_parameters)
        if kind=='TERMINAL_PREFIX':
            gate_reason='MISSING_NONCONTACT_AUTHORITY' if prefix_gate is None else prefix_gate.prepare(
                pending,guide.current,estimate,tracker,held)
        if time.perf_counter()>dispatch_deadline:gate_reason='SOLVER_DEADLINE'
        if gate_reason is None:
            guide.pending,guide.prediction=pending,predicted
            guide.pending_arrival=requirement if kind=='MOVING' else None
        elif kind=='TERMINAL_PREFIX' and prefix_gate is not None:prefix_gate.cancel(gate_reason,now)
    dispatched=guide._dispatch('GUIDANCE_MOVING',estimate,now)
    elapsed=time.perf_counter()-began
    if elapsed>cfg['plan_wall_deadline_s'] and guide.pending is not None:
        if guide.pending.kind=='TERMINAL_PREFIX' and prefix_gate is not None:
            prefix_gate.cancel('SOLVER_DEADLINE',now)
        guide.pending=guide.pending_arrival=None
        gate_reason='SOLVER_DEADLINE'
    if guide.pending is None and not continuing['passed']:
        # The normal query period no longer fits a checked successor. Use fresh
        # inputs next tick; never spend another query budget on this same tick.
        guide.next_query=now+tracker.dt
    guide.events.append(dict(time_s=now,kind='STATE_CONDITIONED_QUERY',
        status='PENDING' if guide.pending is not None else 'CONTINUE' if continuing['passed'] else 'REJECTED',
        action=None if guide.pending is None else guide.pending.kind,
        reason=gate_reason or ('SOLVER_DEADLINE' if elapsed>cfg['plan_wall_deadline_s'] else None),
        terminal_search=report,entry_requirement=requirement,adjustments=attempts,
        solve_wall_s=elapsed,query_budget_s=cfg['plan_wall_deadline_s'],
        terminal_phase_budget_s=terminal_deadline-began,
        adjustment_dispatch_reserved_s=whole_deadline-terminal_deadline,
        final_bookkeeping_reserved_s=whole_deadline-deadline,
        allocation_reason=(('SUPPORTED_PARENT_SUCCESSOR' if continuing['passed'] else
                            'CHECKED_QUERY_LOCAL_BRAKE' if checked_brake is not None else
                            'NO_QUALIFIED_QUERY_LOCAL_EXIT') if local_contact else
                           'ADJUSTMENT_OR_EXIT_RESERVE'),
        query_local_brake_checked=brake_checked,
        query_local_brake_qualified=checked_brake is not None,
        terminal_budget_tracking_ready=budget_tracking_ready,
        next_period_brake_support=next_period_brake_support,
        next_query_s=guide.next_query,
        guidance_settling_until_s=settling,
        parent=guide.identity,epoch=estimate['epoch_id'],
        application_s=None if guide.pending is None else guide.pending.reference.start))
    if now>guide.current.end and guide.pending is None:
        raise RuntimeError('NO_EXECUTABLE_MOVING_GUIDANCE')
    return dispatched
