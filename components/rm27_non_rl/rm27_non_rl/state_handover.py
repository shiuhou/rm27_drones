"""Bounded guidance-conditioned handover search; no physical rollout or truth input."""
from copy import deepcopy
from dataclasses import dataclass, replace
import time

import numpy as np

from .asm2_contact_control import (Observation, _plan_profile, _profile_boundary,
                                  _reference_attitude_and_rate)
from .asm2_guidance import continuous, parent_support
from .terminal_selection import sampled_screen


@dataclass
class Opportunity:
    observation: Observation
    activation: np.ndarray
    provenance: dict


def opportunities(observation, estimate, guide, tracker, held_command, config, specification,
                  *, terminal_replan=False):
    """Guide increments plus current tracking residual, with held-input motor lag.

    This short-horizon model is conditional on continued guidance tracking. Its
    error is not calibrated covariance and must be assessed before live adoption.
    """
    state = observation.vehicle
    now = state.timestamp
    if state.source not in ('SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE', 'SENSOR_ESTIMATED_SYNTHETIC'):
        raise ValueError('SENSOR_STATE_REQUIRED')
    required = ('position', 'velocity', 'attitude', 'body_rate')
    channels = estimate.get('channels', {})
    if (not estimate.get('world_alignment_observed') or not set(required) <= channels.keys()
            or not all(c.get('valid') for c in channels.values())):
        raise ValueError('ESTIMATE_UNAVAILABLE')
    acquired = [c.get('acquisition_s') for c in channels.values()]
    if any(t is None or not np.isfinite(t) or t > now+1e-9 or now-t > config['max_observation_age_s']+1e-9 for t in acquired):
        raise ValueError('MEASUREMENT_AGE')
    if any(c.get('delivery_s', np.inf) > now+1e-9 or
           c.get('epoch_id') != estimate['epoch_id'] or
           abs(c.get('represented_s', -np.inf)-now) > 1e-8 for c in channels.values()):
        raise ValueError('MEASUREMENT_TIME_OR_EPOCH')
    if terminal_replan:
        settings = config.get('green_guidance', {})
        feedback = settings.get('contact_feedback', {})
        if (guide.contact_preview is None or not settings.get('state_conditioned')
                or not feedback.get('enabled')
                or feedback.get('execution') != 'LOCAL_SENSOR_ESTIMATED_CONTACT'):
            raise ValueError('TERMINAL_REPLAN_SCOPE')
        if now >= guide.end-config['terminal_commit_s']-1e-9:
            raise ValueError('TERMINAL_ALREADY_COMMITTED')
    elif guide.contact_preview is not None:
        raise ValueError('TERMINAL_ALREADY_COMMITTED')
    leads = specification['handover_leads_s']
    durations = specification['terminal_durations_s']
    if (not 3 <= len(leads) <= 5 or not 1 <= len(durations) <= 3
            or len(leads)*len(durations) > specification['maximum_candidates_per_query']
            or len(set(leads)) != len(leads) or len(set(durations)) != len(durations)
            or not np.isfinite(leads+durations).all()
            or min(leads) < config['plan_apply_lead_s'] or min(durations) <= 0.
            or max(leads) > config['plan_period_s']):
        raise ValueError('BOUNDED_SEARCH_CONTRACT')
    if not np.isfinite(np.r_[state.position, state.velocity, state.rotation.ravel(),
                             state.omega_body, tracker.expected_activation, held_command]).all():
        raise ValueError('NONFINITE_STATE')
    support = parent_support(guide, now, 0., 0.)
    if not support['passed']:
        raise ValueError(support['reason'])
    base = guide.at(now)
    result = []
    for lead in leads:
        when = now+lead
        if terminal_replan and when > guide.end-config['terminal_commit_s']+1e-9:
            result.append(Opportunity(None, None, dict(handover_s=when,
                epoch=estimate['epoch_id'], state_valid_at_s=now,
                reason='TERMINAL_COMMITMENT_WINDOW')))
            continue
        support = parent_support(guide, when, 0., 0.)
        if not support['passed']:
            result.append(Opportunity(None, None, dict(handover_s=when,
                epoch=estimate['epoch_id'], state_valid_at_s=now,
                parent_support=support)))
            continue
        future = guide.at(when)
        rotations, world_rates = _reference_attitude_and_rate(
            np.array([base[2], future[2]]), np.array([base[3], future[3]]))
        rotation = rotations[1] @ rotations[0].T @ state.rotation
        omega = rotation.T @ (world_rates[1]+state.rotation@state.omega_body-world_rates[0])
        predicted = replace(state,
            position=state.position+future[0]-base[0]+lead*(state.velocity-base[1]),
            velocity=state.velocity+future[1]-base[1], rotation=rotation,
            omega_body=omega, timestamp=when)
        target = observation.predict(when, config['max_observation_age_s']+lead)
        if target is None:
            raise ValueError('TARGET_OR_STATE_EXPIRED')
        provenance = dict(handover_s=when, epoch=estimate['epoch_id'], state_valid_at_s=now,
            measurements=deepcopy(channels), covariance=estimate.get('covariance'),
            prediction='guidance increments with persistent estimated tracking residual',
            motor_prediction='first-order response to last issued command held constant',
            uncertainty='UNCALIBRATED_PREDICTION', position_m=predicted.position.tolist(),
            velocity_m_s=predicted.velocity.tolist(), rotation=rotation.tolist(),
            angular_rate_rad_s=omega.tolist())
        result.append(Opportunity(Observation(predicted, target.target),
            tracker.activation_at(lead, np.asarray(held_command)), provenance))
    if not any(item.observation is not None for item in result):
        raise ValueError('PARENT_QUERY_OUTSIDE_DOMAIN')
    return result


def search(observation, estimate, guide, tracker, held_command, geometry, clearance,
           config, specification, *, diagnostic=False, clock=time.perf_counter, wall_deadline=None):
    """Same screens in timed/diagnostic modes; diagnostics never authorize adoption."""
    began = clock()
    deadline = began+(specification['diagnostic_wall_limit_s'] if diagnostic else config['plan_wall_deadline_s'])
    if wall_deadline is not None:
        deadline = min(deadline, wall_deadline)
    rows = []
    accepted = []
    try:
        states = opportunities(observation, estimate, guide, tracker, held_command, config, specification)
    except ValueError as exc:
        if str(exc).startswith('PARENT_'):
            rows = [dict(identity=f'h{i}_T{duration:g}', duration_s=duration,
                state=dict(handover_s=observation.vehicle.timestamp+lead,
                    epoch=estimate['epoch_id'], state_valid_at_s=observation.vehicle.timestamp),
                motor_activation_N=None,status='FAIL',reason=str(exc),generated=False,runtime_adoption=False)
                for i,lead in enumerate(specification['handover_leads_s'])
                for duration in specification['terminal_durations_s']]
        return dict(decision='ABORT', reason=str(exc), safe_exit_executed=False,
                    candidates=rows, elapsed_s=clock()-began, selected=None), None
    for index, state in enumerate(states):
        durations = specification['terminal_durations_s']
        support = parent_support(guide, state.provenance['handover_s'],
                                 config['plan_blend_s'][0], config['control_dt_s'])
        if not support['passed']:
            for duration in durations:
                rows.append(dict(identity=f'h{index}_T{duration:g}', duration_s=duration,
                    state=state.provenance, motor_activation_N=None,
                    status='FAIL', reason=support['reason'], parent_support=support,
                    generated=False, runtime_adoption=False))
            continue
        entry_requirement = None
        if specification.get('nominal_duration_policy') == 'EXISTING_INVERSE_SEED':
            from .arrival_selection import entry_duration_seed
            try:
                seed, entry_requirement = entry_duration_seed(state.observation, guide, config)
                durations = [factor*seed for factor in (.8, 1., 1.2)]
            except ValueError as exc:
                if str(exc) != 'NO_INVERSE_REQUIREMENTS':
                    for duration in durations:
                        rows.append(dict(identity=f'h{index}_T{duration:g}', duration_s=duration,
                            state=state.provenance, motor_activation_N=state.activation.tolist(),
                            status='FAIL', reason=str(exc), generated=False, runtime_adoption=False,
                            entry_requirement=dict(status=str(exc), physical_reachability='NOT_RUN')))
                    continue
                entry_requirement = dict(status='UNAVAILABLE_NO_INVERSE_REQUIREMENTS',
                    source='NO_REQUIREMENTS_FABRICATED', physical_reachability='NOT_RUN')
        if config.get('green_guidance',{}).get('tracking_feedback'):
            from .arrival_selection import tracking_margin
            margin = tracking_margin(state.observation,guide,config)
            if not margin['passed']:
                if specification.get('fixed_grid'):
                    for duration in durations:
                        rows.append(dict(identity=f'h{index}_T{duration:g}',duration_s=duration,
                            state=state.provenance,motor_activation_N=state.activation.tolist(),
                            status='FAIL',reason='TRACKING_NOT_SETTLED',tracking=margin,
                            generated=False,runtime_adoption=False,entry_requirement=entry_requirement))
                else:
                    rows.append(dict(identity=f'h{index}_tracking',status='FAIL',reason='TRACKING_NOT_SETTLED',
                        state=state.provenance,tracking=margin,runtime_adoption=False))
                continue
        timing = None
        if config.get('green_guidance', {}).get('inverse_arrival') and not specification.get('fixed_grid'):
            from .arrival_selection import adaptive_duration
            durations, timing = adaptive_duration(state.observation, guide, geometry, config, deadline, clock)
        boundary = None
        for duration in durations:
            row = dict(identity=f'h{index}_T{duration:g}', duration_s=duration,
                state=state.provenance, motor_activation_N=state.activation.tolist(),
                status='NOT_RUN', reason='BUDGET', recovery='UNKNOWN', runtime_adoption=False,
                entry_requirement=entry_requirement)
            row['generated'] = False
            rows.append(row)
            if timing is not None:
                row['adaptive_timing'] = timing
            if clock() >= deadline:
                continue
            started = clock()
            # This candidate replaces top-level lists only; nested configuration
            # is read by all screens, so avoid copying the complete scene policy.
            parameters = dict(config)
            parameters['plan_durations_s'] = [duration]
            parameters['plan_blend_s'] = [config['plan_blend_s'][0]]
            parameters.pop('release_profiles', None)
            # Only duration/blend vary within this opportunity. Prepare its
            # unchanged state/parent/target boundaries inside the first timed
            # candidate, never carry them across opportunities or queries.
            if boundary is None:
                boundary = _profile_boundary(state.observation, parameters, geometry, guide)
            attempts = []
            candidate = _plan_profile(state.observation, parameters, geometry, tracker,
                guide, state.activation, diagnostics=attempts, prepared_boundary=boundary)
            row.update(status='FAIL', attempts=attempts,
                       reason=attempts[-1]['rejection'] if attempts else 'NO_CANDIDATE')
            row['generated'] = any(a['rejection'] != 'BLEND_WINDOW' for a in attempts)
            if candidate is not None and clock() < deadline:
                checked = sampled_screen(candidate, state.observation, geometry, tracker,
                    parameters, state.activation, dt=specification['dense_sample_s'])
                row['independent'] = checked
                if config.get('green_guidance',{}).get('tracking_feedback') and checked['status']=='SAMPLED_PASS':
                    margin = tracking_margin(state.observation,guide,config,checked['footprint_reserve'])
                    row['tracking'] = margin
                    if not margin['passed']:
                        row.update(reason='TRACKING_NOT_SETTLED',elapsed_s=clock()-started)
                        continue
                row['reason'] = 'INDEPENDENT_SCREEN'
                if checked['status'] == 'SAMPLED_PASS' and clock() < deadline:
                    clear, reason = clearance.check(guide, observation.vehicle.timestamp, deadline,
                        dt=specification['scene_sample_s'], end_at=candidate.start)
                    if clear:
                        clear, reason = clearance.check(candidate, candidate.start, deadline,
                                                       dt=specification['scene_sample_s'])
                    row['scene'] = dict(passed=clear, reason=reason, swept_certificate=False)
                    row['reason'] = reason or 'SPLICE_DISCONTINUITY'
                    if clear and continuous(guide, candidate, candidate.start, tracker, state.observation.vehicle):
                        row.update(status='OFFLINE_FEASIBLE', reason=None,
                                   recovery='LOCAL_PROXY_ONLY_UNVALIDATED_AFTER_IMPACT')
                        reserve = checked['footprint_reserve']['minimum_reserve_m']
                        accepted.append(((reserve, -checked['coast_speed_squared_m2_s2'],
                                          -candidate.start, -duration), row, candidate))
            row['elapsed_s'] = clock()-started
            row['completed_s'] = clock()-began
            if clock() > deadline:
                row.update(status='FAIL', reason='SOLVER_DEADLINE')
                accepted = [item for item in accepted if item[1] is not row]
            if accepted and not diagnostic and config.get('green_guidance', {}).get('inverse_arrival') and not specification.get('fixed_grid'):
                break
        if accepted and not diagnostic and config.get('green_guidance', {}).get('inverse_arrival') and not specification.get('fixed_grid'):
            break
    finished = clock()
    elapsed = finished-began
    chosen = max(accepted, key=lambda item:item[0]) if accepted else None
    timely = elapsed <= config['plan_wall_deadline_s'] and finished <= deadline
    decision = 'ADOPT' if chosen and timely and not diagnostic else 'CONTINUE_GUIDANCE'
    report = dict(decision=decision, reason=None if decision == 'ADOPT' else
        ('DIAGNOSTIC_ONLY' if chosen else 'NO_SCREENED_CANDIDATE'), candidates=rows,
        selected=chosen[1]['identity'] if chosen else None, elapsed_s=elapsed,
        within_online_deadline=timely, runtime_adoption=False, safe_exit_executed=False,
        full_recovery_proven=False, prediction_validated=False,
        parent_start_s=guide.start, estimator_epoch=estimate['epoch_id'])
    return report, chosen[2] if decision == 'ADOPT' else None
