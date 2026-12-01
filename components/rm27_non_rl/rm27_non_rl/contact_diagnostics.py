"""Read-only geometry/kinematics of a proposed or rejected reference.

These sampled diagnostics are never an adoption certificate. They retain the
independent screen's complete-reference near window, including samples after
the first pad-plane crossing. No plant, optimizer, motor simulation or outgoing
recovery model is constructed here.
"""
import numpy as np

from .asm2_contact_control import _reference_attitude_and_rate


SOURCE = 'REJECTED_REFERENCE_DIAGNOSTIC_NOT_ADOPTABLE'
_FRAME_EPS = 1e-8  # Numerical diagnostic guard, not a new flight safety gate.


def _invalid(result, reason, **details):
    result.update(status='INVALID', reasons=[reason], **details)
    return result


def diagnose(reference, observation, geometry, config, dt=.005):
    """Return JSON-compatible sampled deficits without qualifying a reference.

    Positive margins mean room to the named original sampled-screen bound.
    Target-frame axes match ``terminal_selection.sampled_screen``. Signed edge
    corrections are translations of the sampled footprint, not demonstrated
    reachable guidance actions; no center correction is requested for a valid
    footprint. Actual motor feasibility remains the original tracker's job.
    """
    result = dict(source=SOURCE, status='NOT_RUN', reasons=[], adoptable=False,
        replaces_original_checks=False, runtime_measurement=False,
        near_scope='FULL_REFERENCE_THROUGH_END_AS_IN_SAMPLED_SCREEN',
        rate_source='ANALYTIC_REFERENCE_FORCE_FRAME_FROM_ACCELERATION_AND_JERK',
        first_near=dict(status='NOT_OBSERVED'),
        peak_contact_point=dict(status='NOT_OBSERVED'),
        contact_margins=dict(status='NOT_OBSERVED'),
        motor_feasibility=dict(status='NOT_RUN', reason='NO_TRACKER_OR_ACTUATOR_HISTORY_ARGUMENT'),
        recovery=dict(status='NOT_RUN', outgoing_margin=None,
            reason='NO_INDEPENDENTLY_REVALIDATED_FOOTPRINT_OR_OUTGOING_MODEL'),
        surrounding_scene_clearance='NOT_RUN', continuous_swept_certificate=False)
    if not np.isfinite(dt) or dt <= 0.:
        return _invalid(result, 'INVALID_SAMPLE_INTERVAL')
    start, end = float(reference.start), float(reference.end)
    if not np.isfinite([start, end]).all() or end <= start:
        return _invalid(result, 'INVALID_REFERENCE_INTERVAL')
    times = np.linspace(start, end, int(np.ceil((end-start)/dt))+1)
    p, v, a, j = (np.asarray(value, dtype=float) for value in reference.samples(times))
    if any(value.shape != (len(times), 3) for value in (p, v, a, j)):
        return _invalid(result, 'INVALID_REFERENCE_SAMPLE_SHAPE')
    if not all(np.isfinite(value).all() for value in (p, v, a, j)):
        return _invalid(result, 'NONFINITE_REFERENCE')
    normal = np.asarray(observation.target.normal, dtype=float)
    center = np.asarray(observation.target.position, dtype=float)
    pads = np.asarray(geometry.pads, dtype=float)
    hull = np.asarray(geometry.airframe, dtype=float)
    halfwidth = np.broadcast_to(np.asarray(geometry.halfwidth, dtype=float), (2,))
    if (normal.shape != (3,) or center.shape != (3,)
            or pads.ndim != 2 or pads.shape[1:] != (3,) or not len(pads)
            or hull.ndim != 2 or hull.shape[1:] != (3,) or not len(hull)
            or not all(np.isfinite(value).all() for value in (normal, center, pads, hull, halfwidth))
            or np.any(halfwidth <= 0.)):
        return _invalid(result, 'INVALID_TARGET_OR_GEOMETRY')
    normal_length = float(np.linalg.norm(normal))
    if normal_length <= _FRAME_EPS:
        return _invalid(result, 'SINGULAR_TARGET_NORMAL')
    normal = normal/normal_length
    lateral = np.cross(normal, [1., 0., 0.])
    lateral_length = float(np.linalg.norm(lateral))
    if lateral_length <= _FRAME_EPS:
        return _invalid(result, 'SINGULAR_TARGET_FRAME')
    lateral = lateral/lateral_length
    frame = np.column_stack((np.cross(lateral, normal), lateral, normal))
    force = a+np.array([0., 0., 9.81])
    force_norm = np.linalg.norm(force, axis=1)
    singular_force = np.flatnonzero(force_norm <= _FRAME_EPS)
    if len(singular_force):
        return _invalid(result, 'SINGULAR_THRUST_FRAME',
            first_invalid_s=float(times[singular_force[0]]),
            minimum_force_norm_m_s2=float(force_norm.min()))
    z = force/force_norm[:, None]
    heading_sine = np.linalg.norm(np.cross(z, [1., 0., 0.]), axis=1)
    singular_heading = np.flatnonzero(heading_sine <= _FRAME_EPS)
    if len(singular_heading):
        return _invalid(result, 'SINGULAR_HEADING_FRAME',
            first_invalid_s=float(times[singular_heading[0]]),
            minimum_heading_sine=float(heading_sine.min()))
    rotations, rates = _reference_attitude_and_rate(a, j)
    if not np.isfinite(rotations).all() or not np.isfinite(rates).all():
        return _invalid(result, 'NONFINITE_FORCE_FRAME_OR_RATE')
    plane_offset = (p-center)@normal
    local_normal = np.einsum('nij,i->nj', rotations, normal)
    # The complete N x K x 3 world-arm tensor is unnecessary for plane
    # distances. Keep every time/pad sample, rotating only active arms below.
    gaps = local_normal@pads.T+plane_offset[:, None]
    minimum_pad = gaps.min(axis=1)
    hull_gap = (local_normal@hull.T).min(axis=1)+plane_offset
    crossings = np.flatnonzero(minimum_pad <= 0.)
    crossing = int(crossings[0]) if len(crossings) else None
    precontact = np.arange(len(times)) <= (crossing if crossing is not None else len(times)-1)
    near = minimum_pad <= config['contact_planning']['contact_lead_clearance_m']
    support = gaps <= minimum_pad[:, None]+.00015
    active_times, active_vertices = np.nonzero(near[:, None] & support)
    normal_angle = np.degrees(np.arccos(np.clip(z@normal, -1., 1.)))
    attitude = np.degrees(np.arccos(np.clip(
        (np.einsum('ij,nij->n', frame, rotations)-1.)/2., -1., 1.)))
    speed = np.linalg.norm(v, axis=1)
    rate = np.linalg.norm(rates, axis=1)
    tilt = np.degrees(np.arctan2(np.linalg.norm(force[:, :2], axis=1), force[:, 2]))
    maximum_speed = float(config['maximum_speed_m_s'])
    rate_limit = .95*float(config['maximum_rate_rad_s'])
    tilt_limit = float(config['maximum_tilt_deg'])-5.
    result.update(status='DIAGNOSTIC_COMPLETE', sample_count=len(times),
        maximum_sample_dt_s=float(np.diff(times).max()),
        target_frame_world=frame.tolist(), target_frame_axis_names=['along_plate', 'lateral', 'normal'],
        reference_start_s=start, reference_end_s=end,
        first_sampled_plane_crossing_s=None if crossing is None else float(times[crossing]),
        first_plane_crossing_method='SAMPLED_NO_ROOT_REFINEMENT',
        minimum_pad_plane_gap_m=float(minimum_pad.min()),
        minimum_hull_plane_gap_m=float(hull_gap.min()),
        minimum_precontact_hull_plane_gap_m=float(hull_gap[precontact].min()),
        minimum_hull_vs_pad_lead_margin_m=float((hull_gap-np.minimum(minimum_pad, 0.)).min()),
        trajectory_margins=dict(
            speed_m_s=.85*maximum_speed-float(speed.max()),
            flight_speed_m_s=maximum_speed-float(speed.max()),
            rate_rad_s=rate_limit-float(rate.max()),
            tilt_deg=tilt_limit-float(tilt.max()),
            vertical_force_m_s2=float(force[:, 2].min())-3.,
            speed_limit_m_s=.85*maximum_speed, reference_rate_limit_rad_s=rate_limit,
            tilt_limit_deg=tilt_limit, vertical_force_lower_m_s2=3.,
            peak_speed_m_s=float(speed.max()), peak_rate_rad_s=float(rate.max()),
            peak_tilt_deg=float(tilt.max()), minimum_vertical_force_m_s2=float(force[:, 2].min()),
            peak_angular_acceleration_rad_s2=float(np.linalg.norm(
                np.diff(rates, axis=0)/np.diff(times)[:, None], axis=1).max()),
            angular_acceleration_authority='NOT_RUN_WITHOUT_TRACKER_RATE_GAIN'))
    axis = getattr(reference, 'forward_axis', None)
    if axis is not None:
        forward = v@np.asarray(axis)
        forward_acceleration = float((a@np.asarray(axis)).max())
        rebound = float((forward-np.minimum.accumulate(forward)).max())
        result['forward_reacceleration_policy'] = dict(
            maximum_acceleration_m_s2=forward_acceleration,
            speed_rebound_m_s=rebound, acceleration_margin_m_s2=.01-forward_acceleration,
            rebound_margin_m_s=.001-rebound,
            scope='ORIGINAL_PROFILE_POLICY_REPORTED_SEPARATELY_NOT_PHYSICAL_INFEASIBILITY')
    if not len(active_times):
        return result
    first = int(active_times[0])
    first_vertices = np.flatnonzero(support[first])
    selected_arms = (rotations[active_times]@pads[active_vertices,:,None]).squeeze(-1)
    rotational_velocity = np.cross(rates[active_times], selected_arms)
    point_velocity = v[active_times]+rotational_velocity
    com_axes = v[active_times]@frame[:, :2]
    rotational_axes = rotational_velocity@frame[:, :2]
    point_axes = point_velocity@frame[:, :2]
    tangent = np.linalg.norm(point_axes, axis=1)
    closing = -(point_velocity@normal)
    coordinates = (p[active_times]+selected_arms-center)@frame[:, :2]
    edges = halfwidth-np.abs(coordinates)
    axis_edges = edges.min(axis=0)
    lower_shift = -halfwidth-coordinates.min(axis=0)
    upper_shift = halfwidth-coordinates.max(axis=0)
    corrections = [float(np.clip(0., lower, upper)) if lower <= upper else None
                   for lower, upper in zip(lower_shift, upper_shift)]
    world_correction = (frame[:, :2]@np.asarray(corrections)).tolist() if all(
        value is not None for value in corrections) else None
    worst = int(np.argmax(tangent))
    tangent_direction = point_axes[worst]/tangent[worst] if tangent[worst] > 0. else np.zeros(2)
    result['first_near'] = dict(status='OBSERVED', time_s=float(times[first]),
        minimum_pad_gap_m=float(minimum_pad[first]),
        support_vertex_indices=first_vertices.tolist(),
        attitude_error_deg=float(attitude[first]), normal_error_deg=float(normal_angle[first]),
        attitude_margin_deg=float(config['contact_attitude_error_deg'])-float(attitude[first]),
        normal_margin_deg=float(config['contact_surface_normal_error_deg'])-float(normal_angle[first]))
    result['near_window'] = dict(status='OBSERVED', first_s=float(times[first]),
        last_s=float(times[active_times[-1]]), active_support_samples=len(active_times),
        includes_postcrossing_samples=bool(crossing is not None and np.any(active_times > crossing)),
        precontact_near_samples=int(np.count_nonzero(near & precontact)),
        maximum_attitude_error_deg=float(attitude[near].max()),
        maximum_normal_error_deg=float(normal_angle[near].max()))
    result['peak_contact_point'] = dict(status='OBSERVED',
        time_s=float(times[active_times[worst]]), vertex_index=int(active_vertices[worst]),
        tangent_m_s=float(tangent[worst]), closing_m_s=float(closing[worst]),
        point_tangent_axes_m_s=point_axes[worst].tolist(),
        com_tangent_axes_m_s=com_axes[worst].tolist(),
        rotation_tangent_axes_m_s=rotational_axes[worst].tolist(),
        com_along_point_tangent_m_s=float(com_axes[worst]@tangent_direction),
        rotation_along_point_tangent_m_s=float(rotational_axes[worst]@tangent_direction),
        com_world_m_s=v[active_times[worst]].tolist(),
        rotation_world_m_s=rotational_velocity[worst].tolist(),
        point_world_m_s=point_velocity[worst].tolist())
    result['contact_margins'] = dict(status='OBSERVED',
        tangent_speed_m_s=float(config['contact_max_tangent_speed_m_s'])-float(tangent.max()),
        normal_lower_m_s=float(closing.min()),
        normal_upper_m_s=float(config['contact_max_normal_speed_m_s'])-float(closing.max()),
        normal_min_m_s=float(closing.min()), normal_max_m_s=float(closing.max()),
        attitude_deg=float(config['contact_attitude_error_deg'])-float(attitude[near].max()),
        normal_alignment_deg=float(config['contact_surface_normal_error_deg'])-float(normal_angle[near].max()),
        axis_edge_m=axis_edges.tolist(), axis_correction_m=corrections,
        axis_correction_interval_m=np.column_stack((lower_shift, upper_shift)).tolist(),
        axis_translation_feasible=(lower_shift <= upper_shift).tolist(),
        world_correction_m=world_correction,
        correction_meaning='CLOSEST_ZERO_FOOTPRINT_TRANSLATION_ONLY_FOR_NEGATIVE_EDGE_MARGIN; NOT_REACHABILITY')
    return result
