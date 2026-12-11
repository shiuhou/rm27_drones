"""Bounded approach requests from diagnosed current-state terminal candidates.

Requests are engineering proposals, not measurements, reachable-set results or
permission to fly. Original generation, tracking, scene and authority checks
must still run with current parent and command-derived motor history.
"""
import numpy as np


MAX_SPEED_CORRECTION_M_S = .06
MAX_HEIGHT_CORRECTION_M = .02
MAX_LATERAL_CORRECTION_M = .02
MAX_DURATION_CORRECTION_S = .2
_SENSOR_SOURCES = ('SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE', 'SENSOR_ESTIMATED_SYNTHETIC')


def _score(diagnostic, config):
    """Rank diagnosed deficits only; this is never a qualification score."""
    margins = diagnostic['contact_margins']
    scales = dict(tangent_speed_m_s=config['contact_max_tangent_speed_m_s'],
        normal_lower_m_s=config.get('contact_max_normal_speed_m_s', 1.),
        normal_upper_m_s=config.get('contact_max_normal_speed_m_s', 1.),
        attitude_deg=config['contact_attitude_error_deg'],
        normal_alignment_deg=config['contact_surface_normal_error_deg'])
    deficits = [max(0., -float(margins[key]))/max(1e-9, float(scale))
                for key, scale in scales.items() if margins.get(key) is not None]
    deficits.extend(max(0., -float(value))/MAX_HEIGHT_CORRECTION_M
                    for value in margins.get('axis_edge_m', []))
    trajectory = diagnostic.get('trajectory_margins', {})
    for key, scale in (('speed_m_s', config.get('maximum_speed_m_s', 1.)),
                       ('rate_rad_s', config.get('maximum_rate_rad_s', 1.)),
                       ('tilt_deg', config.get('maximum_tilt_deg', 1.)),
                       ('vertical_force_m_s2', 3.)):
        if trajectory.get(key) is not None:
            deficits.append(max(0., -float(trajectory[key]))/max(1e-9, float(scale)))
    return float(sum(value*value for value in deficits))


def requirement(observation, estimate, parent, geometry, config, report):
    """Translate a supported candidate deficit into one bounded desired region.

    The baseline preserves measured speed, height, vertical speed and lateral
    state. Duration is a current-distance trapezoidal seed, clipped only by the
    existing bounds; archived inverse-arrival rows are not read. Slowing is
    supported only when forward translation contributes positively and more
    than rotation to a violating point's tangential speed. More time and signed
    edge corrections remain requests whose benefit has to be checked again.
    """
    state, target = observation.vehicle, observation.target
    if state.source not in _SENSOR_SOURCES:
        raise ValueError('SENSOR_STATE_REQUIRED')
    axis = -np.r_[target.normal[:2], 0.]
    length = float(np.linalg.norm(axis))
    if not np.isfinite(length) or length <= 1e-10:
        raise ValueError('SINGULAR_APPROACH_AXIS')
    axis = axis/length
    across = np.cross([0., 0., 1.], axis)
    p = np.asarray(state.position, dtype=float)
    v = np.asarray(state.velocity, dtype=float)
    if not np.isfinite(np.r_[p, v]).all():
        raise ValueError('NONFINITE_APPROACH_STATE')
    measured_speed = float(v@axis)
    measured_distance = float((target.position-p)@axis)
    height = float(p[2]-target.position[2])
    vz = float(v[2])
    terminal_position, terminal_velocity, _, _ = geometry.terminal(target, config)
    terminal_distance = float((np.asarray(terminal_position)-p)@axis)
    raw_duration = 2*max(0., terminal_distance)/max(.1,
        measured_speed+float(np.asarray(terminal_velocity)@axis))
    bounds = config['green_guidance']['inverse_arrival']['duration_bounds_s']
    duration = float(np.clip(raw_duration, *bounds))
    base_duration = duration
    # Measured tracking overshoot is not a new navigation speed command.
    # Retain the existing approach request instead of ratcheting it upward
    # at every receding-horizon replacement.
    requested_speed = min(measured_speed,
        float(config['green_guidance'].get('approach_speed_m_s', measured_speed)))
    feedback = config['green_guidance'].get('contact_feedback', {})
    speed_request = feedback.get('forward_speed_request_m_s')
    if speed_request is not None:
        speed_request = float(speed_request)
        minimum = float(config['green_guidance'].get('minimum_moving_speed_m_s', .3))
        cap = float(config['green_guidance']['approach_speed_m_s'])
        if not (np.isfinite([speed_request, minimum, cap]).all()
                and minimum <= speed_request <= cap <= config['maximum_speed_m_s']):
            raise ValueError('INVALID_FORWARD_SPEED_REQUEST')
        # An absolute navigation desire, never substituted for measured state.
        requested_speed = speed_request
    navigation_speed = requested_speed
    translation = np.zeros(3)
    corrections, actions, basis = [], [], []
    candidates = []
    for index, row in enumerate(report.get('candidates', [])):
        diagnostic = row.get('contact_diagnostic')
        if (not row.get('generated', False) or not isinstance(diagnostic, dict)
                or diagnostic.get('status') != 'DIAGNOSTIC_COMPLETE'
                or diagnostic.get('source') != 'REJECTED_REFERENCE_DIAGNOSTIC_NOT_ADOPTABLE'
                or diagnostic.get('contact_margins', {}).get('status') != 'OBSERVED'
                or diagnostic.get('peak_contact_point', {}).get('status') != 'OBSERVED'):
            continue
        score = _score(diagnostic, config)
        if np.isfinite(score):
            candidates.append((score, index, row, diagnostic))
    if candidates:
        score, _, row, diagnostic = min(candidates, key=lambda item:item[:2])
        margins = diagnostic['contact_margins']
        peak = diagnostic['peak_contact_point']
        frame = np.asarray(diagnostic['target_frame_world'], dtype=float)
        tangent_axes = np.asarray(peak['point_tangent_axes_m_s'], dtype=float)
        tangent_norm = float(np.linalg.norm(tangent_axes))
        direction = tangent_axes/tangent_norm if tangent_norm > 0. else np.zeros(2)
        com_part = float(np.asarray(peak['com_tangent_axes_m_s'])@direction)
        rotation_part = float(np.asarray(peak['rotation_tangent_axes_m_s'])@direction)
        forward_sensitivity = float(axis@(frame[:, :2]@direction))
        excess = max(0., -float(margins['tangent_speed_m_s']))
        minimum_speed = float(config['green_guidance'].get('minimum_moving_speed_m_s', .3))
        if excess > 0. and com_part > max(0., rotation_part) and forward_sensitivity > 1e-9:
            if speed_request is not None:
                # A supported slowdown overrides acceleration in BOTH full and
                # half-strength proposals, including their common baseline.
                navigation_speed = requested_speed = min(requested_speed, measured_speed)
            reduction = min(MAX_SPEED_CORRECTION_M_S, excess/forward_sensitivity,
                            max(0., measured_speed-minimum_speed))
            if reduction > 0.:
                requested_speed -= reduction
                actions.append('SLOW')
                corrections.append(dict(kind='SLOW', delta_m_s=-reduction,
                    reason='COM_DOMINATED_TANGENT_EXCESS', tangent_excess_m_s=excess,
                    com_along_point_tangent_m_s=com_part,
                    rotation_along_point_tangent_m_s=rotation_part,
                    forward_speed_to_tangent_sensitivity=forward_sensitivity))
        reasons_for_time = []
        if float(margins.get('attitude_deg', 0.)) < 0.:
            reasons_for_time.append('NEAR_ATTITUDE_DEFICIT')
        if float(margins.get('normal_alignment_deg', 0.)) < 0.:
            reasons_for_time.append('NEAR_NORMAL_ALIGNMENT_DEFICIT')
        if excess > 0. and rotation_part >= max(0., com_part):
            reasons_for_time.append('ROTATION_DOMINATED_TANGENT_EXCESS')
        if reasons_for_time:
            duration = min(float(bounds[1]), duration+MAX_DURATION_CORRECTION_S)
            if duration > base_duration:
                actions.append('DELAY')
                corrections.append(dict(kind='DELAY', delta_s=duration-base_duration,
                    reasons=reasons_for_time, meaning='REQUEST_MORE_TERMINAL_TIME_NOT_PROVEN_ALIGNMENT'))
        signed_edges = np.asarray(margins.get('axis_edge_m', []), dtype=float)
        world_request = margins.get('world_correction_m')
        if (signed_edges.shape == (2,) and np.any(signed_edges < 0.)
                and world_request is not None):
            world_request = np.asarray(world_request, dtype=float)
            if world_request.shape == (3,) and np.isfinite(world_request).all():
                height_step = float(np.clip(world_request[2], -MAX_HEIGHT_CORRECTION_M,
                                             MAX_HEIGHT_CORRECTION_M))
                lateral_step = float(np.clip(world_request@across, -MAX_LATERAL_CORRECTION_M,
                                              MAX_LATERAL_CORRECTION_M))
                if height_step != 0.:
                    translation[2] = height_step
                    actions.append('HEIGHT')
                    corrections.append(dict(kind='HEIGHT', delta_m=height_step,
                        reason='SIGNED_FINITE_EDGE_DEFICIT', requested_world_delta_m=world_request.tolist()))
                if lateral_step != 0.:
                    translation += lateral_step*across
                    actions.append('LATERAL')
                    corrections.append(dict(kind='LATERAL', delta_m=lateral_step,
                        reason='SIGNED_FINITE_EDGE_DEFICIT', requested_world_delta_m=world_request.tolist()))
        tracking = row.get('tracking_before_generation', {})
        if tracking.get('passed') is False:
            # An ideal reference can fit while observed tracking error consumes
            # its reserve. Use the original measured residual/allowance, asking
            # only to remove the excess. Do not zero it or call it covariance.
            residual = np.asarray(tracking['position_residual_m'],dtype=float)
            rate_residual = np.asarray(tracking['velocity_residual_m_s'],dtype=float)
            horizon = float(tracking['horizon_s'])
            axes = frame[:,:2]
            available = np.asarray(tracking['axis_available_m'],dtype=float)
            position_allowance = np.maximum(0.,available-np.abs(rate_residual@axes)*horizon)
            signed = (residual+translation)@axes
            needed = np.clip(signed,-position_allowance,position_allowance)-signed
            lateral_needed = float((axes@needed)@across)
            previous_lateral = float(translation@across)
            lateral_total = float(np.clip(previous_lateral+lateral_needed,
                -MAX_LATERAL_CORRECTION_M,MAX_LATERAL_CORRECTION_M))
            lateral_delta = lateral_total-previous_lateral
            if abs(lateral_delta)>1e-12:
                translation += lateral_delta*across
                actions.append('LATERAL_TRACKING')
                corrections.append(dict(kind='LATERAL',delta_m=lateral_delta,
                    reason='OBSERVED_TRACKING_CONSUMES_EXISTING_RESERVE',
                    axis_used_m=tracking['axis_used_m'],axis_available_m=tracking['axis_available_m'],
                    removes_only_excess_not_zero_error=True))
            normal = frame[:,2]
            normal_allowance = max(0.,float(tracking['normal_available_m'])
                -abs(float(rate_residual@normal))*horizon)
            normal_residual = float((residual+translation)@normal)
            normal_needed = float(np.clip(normal_residual,-normal_allowance,normal_allowance)-normal_residual)
            if abs(normal[2])>1e-8:
                height_total = float(np.clip(translation[2]+normal_needed/normal[2],
                    -MAX_HEIGHT_CORRECTION_M,MAX_HEIGHT_CORRECTION_M))
                height_delta = height_total-translation[2]
                if abs(height_delta)>1e-12:
                    translation[2] = height_total
                    actions.append('HEIGHT_TRACKING')
                    corrections.append(dict(kind='HEIGHT',delta_m=height_delta,
                        reason='OBSERVED_NORMAL_TRACKING_CONSUMES_EXISTING_RESERVE',
                        normal_used_m=tracking['normal_used_m'],
                        normal_available_m=tracking['normal_available_m'],
                        removes_only_excess_not_zero_error=True))
        basis.append(dict(candidate_id=row.get('identity'), original_rejection=row.get('reason'),
            reference_start_s=diagnostic.get('reference_start_s'),
            reference_end_s=diagnostic.get('reference_end_s'), diagnostic_score=score,
            first_near=diagnostic.get('first_near'), contact_margins=dict(margins),
            com_along_point_tangent_m_s=com_part, rotation_along_point_tangent_m_s=rotation_part,
            forward_speed_to_tangent_sensitivity=forward_sensitivity,
            original_forward_policy=diagnostic.get('forward_reacceleration_policy'),
            observed_tracking=tracking,
            command_derived_motor_activation_N=row.get('motor_activation_N'),
            unaddressed_time_reasons=reasons_for_time if duration == base_duration else [],
            motor_and_parent_require_fresh_revalidation=True))
    # The request remains in front of the measured vehicle. A slower request
    # spends less distance before the next query; it does not command reversal.
    requested_distance = measured_distance-max(0., requested_speed)*config['plan_period_s']
    goal = p+max(0., requested_speed)*config['plan_period_s']*axis+translation
    parent_p, parent_v, parent_a, parent_j = parent.at(state.timestamp)
    feedback = config['green_guidance'].get('contact_feedback', {})
    direct = feedback.get('moving_splice')=='DIRECT_PARENT_C3'
    if direct:
        # A C3 child starts on its parent reference. Corrections of observed
        # tracking error must therefore move that reference, not re-anchor its
        # goal to the already drifting measurement and ratify the drift.
        transverse = np.asarray(parent_p)-p
        goal += transverse-float(transverse@axis)*axis
        height = float(parent_p[2]-target.position[2])
        # Terminal timing requests an upstream region. A longer maneuver needs
        # more distance; do not recreate it by flying backwards when missed.
        entry_distance = (float((target.position-np.asarray(terminal_position))@axis)
            +.5*(requested_speed+float(np.asarray(terminal_velocity)@axis))*duration)
        requested_distance = min(requested_distance, entry_distance)
        goal += (float((target.position-goal)@axis)-requested_distance)*axis
    velocity_goal = v+(requested_speed-measured_speed)*axis
    reasons = sorted(set(row['reason'] for row in report.get('candidates', []) if row.get('reason')))
    return dict(source='CONTACT_CONSTRAINT_FEEDBACK', desired_not_observed=True,
        query_s=float(state.timestamp), state_time_s=estimate['state_time_s'], epoch=estimate['epoch_id'],
        expires_s=float(state.timestamp)+config['plan_period_s'], parent_start_s=float(parent.start),
        distance_m=float(requested_distance), position_m=goal.tolist(), velocity_m_s=velocity_goal.tolist(),
        baseline_parameters=[navigation_speed, height, vz, base_duration],
        parameters=[requested_speed, height+float(translation[2]), vz, duration],
        action='+'.join(actions) if actions else 'KEEP_NO_SUPPORTED_CORRECTION', actions=actions,
        corrections=corrections, diagnostic_basis=basis, limiting_reasons=reasons,
        measured_deficit=dict(distance_to_requested_region_m=measured_distance-requested_distance,
            forward_speed_m_s=measured_speed-requested_speed, height_m=-float(translation[2]),
            vertical_speed_m_s=0., lateral_m=-float(translation@across)),
        duration_seed=dict(source='CURRENT_DISTANCE_AND_TERMINAL_VELOCITY_TRAPEZOID',
            raw_s=raw_duration, clipped_s=base_duration, bounds_s=list(bounds)),
        entry_region_model=(dict(distance_m=entry_distance,
            source='CURRENT_REQUEST_SPEED_AND_TERMINAL_TIME_TRAPEZOID',
            qualification='DESIRED_REGION_REQUIRES_ORIGINAL_CHECKS',
            missed=bool(measured_distance<entry_distance)) if direct else None),
        request_bounds=dict(speed_delta_m_s=MAX_SPEED_CORRECTION_M_S,
            height_delta_m=MAX_HEIGHT_CORRECTION_M, lateral_delta_m=MAX_LATERAL_CORRECTION_M,
            duration_delta_s=MAX_DURATION_CORRECTION_S),
        parent_boundary=dict(acceleration_m_s2=np.asarray(parent_a).tolist(),
            jerk_m_s3=np.asarray(parent_j).tolist(), role='PRESERVED_BY_GENERATOR_NOT_RESET_BY_REQUEST'),
        old_inverse_rows_role='NOT_READ', confidence='UNCALIBRATED_MODEL_REQUEST',
        physical_reachability='NOT_RUN', recovery='NOT_RUN', motor_feasibility='NOT_RUN',
        dynamic_revalidation='REQUIRED_EACH_QUERY_AND_BEFORE_APPLICATION',
        qualification='NO_GATE_RELAXATION_NO_REFERENCE_ADOPTION_AUTHORITY')
