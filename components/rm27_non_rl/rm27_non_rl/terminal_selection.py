"""Isolated offline terminal selection; never authorizes flight or native rollout.

Uses RM27's existing polynomial planner. The short coast score does not model
impact, friction, estimator transitions or the complete recovery controller.
"""
from copy import deepcopy
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import brentq

from .asm2_contact_control import plan_reference, _cross3
from .asm2_recoverability import footprint_reserve


def prefix_screening_parameters(config):
    """Own the exact physical/policy inputs used by prefix adoption screening.

    The full candidate remains reproducible from the registered run config and
    selected duration/offset. Bind that config here without carrying unrelated
    navigation tables into every handover request, ACCEPT and ACK.
    """
    import hashlib
    import json
    result = {key: deepcopy(config[key]) for key in (
        'contact_max_tangent_speed_m_s', 'contact_max_normal_speed_m_s',
        'contact_attitude_error_deg', 'contact_surface_normal_error_deg',
        'flight_box_relative_m', 'footprint_reserve', 'maximum_speed_m_s', 'maximum_tilt_deg')}
    result['contact_planning'] = dict(contact_lead_clearance_m=
                                     config['contact_planning']['contact_lead_clearance_m'])
    feedback = config.get('green_guidance', {}).get('contact_feedback', {})
    result['green_guidance'] = dict(contact_feedback={key: deepcopy(feedback[key])
        for key in ('enabled', 'forward_policy') if key in feedback})
    result['full_candidate_config_sha256'] = hashlib.sha256(json.dumps(
        config, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    return result


def tangent_config(config, speed):
    if not np.isfinite(speed) or abs(speed) > config['contact_max_tangent_speed_m_s']:
        raise ValueError('Terminal tangent speed outside original contact limit')
    result = deepcopy(config)
    result['contact_planning']['slope_speed_m_s'] = float(speed)
    for profile in result.get('release_profiles', []):
        profile['slope_speed_m_s'] = float(speed)
    return result


def contact_velocities(velocity, rotation, omega_body, offsets):
    """World velocity at each body-fixed contact vertex, including rotation."""
    return np.asarray(velocity) + (np.cross(omega_body, offsets) @ np.asarray(rotation).T)


def _minimum_support(directions, vertices):
    """Exact linear support with conservative interval pruning."""
    if not len(directions):
        return np.empty(0, dtype=float)
    # Use one global bound first when the direction cone is tight; fall back to
    # chunks only if too many vertices survive.
    anchor = vertices[np.argmin(vertices @ directions.mean(axis=0))]
    delta = vertices - anchor
    lower = np.minimum(delta * directions.min(axis=0), delta * directions.max(axis=0)).sum(axis=1)
    possible = lower <= 1e-12
    if int(np.count_nonzero(possible)) <= 256 or len(directions) <= 128:
        return (directions @ vertices[possible].T).min(axis=1)
    values = []
    for begin in range(0, len(directions), 128):
        block = directions[begin:begin+128]
        anchor = vertices[np.argmin(vertices @ block.mean(axis=0))]
        delta = vertices - anchor
        lower = np.minimum(delta * block.min(axis=0), delta * block.max(axis=0)).sum(axis=1)
        possible = lower <= 1e-12
        values.append((block @ vertices[possible].T).min(axis=1))
    return np.concatenate(values)


def sampled_screen(reference, observation, geometry, tracker, config, activation, dt=.001):
    """Independent sampled geometry/kinematics; no claims about nonsmooth impact."""
    if observation.vehicle.source not in ('SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE', 'SENSOR_ESTIMATED_SYNTHETIC'):
        raise ValueError('Explicit sensor-derived observation required')
    if not np.isfinite(dt) or dt <= 0. or reference.end <= reference.start:
        raise ValueError('Invalid sample interval')
    times = np.linspace(reference.start, reference.end,
                        int(np.ceil((reference.end-reference.start)/dt))+1)
    p, v, a, j = reference.samples(times)
    if not np.isfinite(np.r_[p.ravel(), v.ravel(), a.ravel(), j.ravel()]).all():
        return dict(status='FAIL', failures=['NONFINITE_REFERENCE'])
    force = a + [0., 0., 9.81]
    length = np.linalg.norm(force, axis=1)
    if np.any(length <= 1e-10):
        return dict(status='FAIL', failures=['SINGULAR_THRUST_FRAME'])
    z = force / length[:, None]
    y = _cross3(z, [1., 0., 0.])
    if np.any(np.linalg.norm(y, axis=1) <= 1e-10):
        return dict(status='FAIL', failures=['SINGULAR_HEADING_FRAME'])
    y /= np.linalg.norm(y, axis=1)[:, None]
    rotations = np.stack((_cross3(y, z), y, z), axis=-1)
    intervals = Rotation.from_matrix(rotations[1:] @ rotations[:-1].transpose(0, 2, 1))
    interval_rate = intervals.as_rotvec() / np.diff(times)[:, None]
    world_rate = np.vstack((interval_rate[0], .5*(interval_rate[:-1]+interval_rate[1:]), interval_rate[-1]))
    normal = np.asarray(observation.target.normal)
    normal = normal / np.linalg.norm(normal)
    center = observation.target.position
    frame = np.column_stack((_cross3(_cross3(normal, [1., 0., 0.]), normal),
                             _cross3(normal, [1., 0., 0.]), normal))
    frame[:, :2] /= np.linalg.norm(frame[:, :2], axis=0)
    local_normal = normal @ rotations
    plane_offset = (p-center)@normal
    gaps = local_normal@geometry.pads.T+plane_offset[:, None]
    hull_minimum = _minimum_support(local_normal, geometry.airframe)+plane_offset
    minimum_pad = gaps.min(axis=1)
    crossings = np.flatnonzero(minimum_pad <= 0.)
    failures = []
    if not len(crossings):
        failures.append('NO_SAMPLED_PLANE_CROSSING')
        contact = len(times)-1
    else:
        contact = int(crossings[0])
    crossing_time = None
    crossing_hull_gap = float(hull_minimum[contact])
    if len(crossings) and contact > 0:
        def _leaf_at(ref, t0, t1):
            while hasattr(ref, 'motion') and ref.motion is not None:
                if ref.previous is not None and t1 <= ref.departure:
                    ref = ref.previous
                elif t0 > ref.departure:
                    ref = ref.motion
                else:
                    return None
            if (getattr(ref, 'previous', None) is None
                    and getattr(ref, 'forward_segments', None) is None
                    and getattr(ref, 'vertical_segments', None) is None
                    and hasattr(ref, 'trajectory')):
                start = ref.start
                traj = ref.trajectory
                dur = traj.duration
                def eval_leaf(ts):
                    p, v, a, jerk = traj.sample(ts - start)
                    dt_tail = ts - start - dur
                    if dt_tail > 0.:
                        return p + dt_tail*v + .5*dt_tail*dt_tail*a, v + dt_tail*a, a, np.zeros(3)
                    return p, v, a, jerk
                return eval_leaf
            return None
        fast_at = _leaf_at(reference, times[contact-1], times[contact]) or reference.at
        def at_pose(timestamp):
            position, velocity, acceleration, _ = fast_at(timestamp)
            body_z = acceleration + [0., 0., 9.81]
            body_z /= np.linalg.norm(body_z)
            body_y = _cross3(body_z, [1., 0., 0.])
            body_y /= np.linalg.norm(body_y)
            rotation = np.column_stack((_cross3(body_y, body_z), body_y, body_z))
            return position, velocity, rotation
        def pad_gap(timestamp):
            position, _, rotation = at_pose(timestamp)
            return float(((position-center+geometry.pads@rotation.T)@normal).min())
        left, right = contact-1, contact
        if pad_gap(times[left]) < 0. or pad_gap(times[right]) > 0.:
            # Vector and scalar dot products can disagree at an exact-on-grid
            # crossing by a few ulps. Rebracket the scalar function on the
            # existing grid; never turn a positive gap into contact by tolerance.
            # Adjacent points may belong to another polynomial leaf.
            fast_at = reference.at
            while left > 0 and pad_gap(times[left]) < 0.:
                left -= 1
            while right+1 < len(times) and pad_gap(times[right]) > 0.:
                right += 1
            if pad_gap(times[left]) < 0. or pad_gap(times[right]) > 0.:
                return dict(status='FAIL', failures=['NO_SCALAR_PLANE_CROSSING'])
            contact = right
        crossing_time = brentq(pad_gap, times[left], times[right], xtol=1e-12)
        contact_position, contact_velocity, contact_rotation = at_pose(crossing_time)
        crossing_hull_gap = float(((contact_position-center+geometry.airframe@contact_rotation.T)@normal).min())
    else:
        contact_position, contact_velocity, contact_rotation = p[contact], v[contact], rotations[contact]
        if len(crossings):
            failures.append('INITIAL_INTERPENETRATION')
    if np.any(hull_minimum[:contact] <= np.minimum(minimum_pad[:contact], 0.)) or crossing_hull_gap <= 0.:
        failures.append('AIRFRAME_FIRST_OR_FORBIDDEN_PLANE')
    near = minimum_pad <= config['contact_planning']['contact_lead_clearance_m']
    near_times = np.flatnonzero(near)
    support = gaps[near_times] <= minimum_pad[near_times, None]+.00015
    active_rows, active_vertices = np.nonzero(support)
    active_times = near_times[active_rows]
    has_active = bool(len(active_times))
    arm = (rotations[active_times]@geometry.pads[active_vertices, :, None]).squeeze(-1)
    point_v = v[active_times]+_cross3(world_rate[active_times], arm)
    closing = -(point_v@normal)
    tangent_v = point_v+(closing[:, None]*normal)
    tangent_max = float(np.linalg.norm(tangent_v, axis=-1).max()) if has_active else None
    normal_min = float(closing.min()) if has_active else None
    normal_max = float(closing.max()) if has_active else None
    edge = geometry.halfwidth-np.abs((p[active_times]+arm-center)@frame[:, :2])
    edge_min = float(edge.min()) if has_active else None
    if has_active and (normal_min < 0. or normal_max > config['contact_max_normal_speed_m_s']
                         or tangent_max > config['contact_max_tangent_speed_m_s']):
        failures.append('CONTACT_POINT_VELOCITY')
    if edge_min is not None and edge_min < 0.:
        failures.append('FINITE_PLATE_EDGE')
    attitude = np.degrees(np.arccos(np.clip((np.einsum('ij,nij->n', frame, rotations)-1.)*.5, -1., 1.)))
    normal_angle = np.degrees(np.arccos(np.clip(z@normal, -1., 1.)))
    if near.any() and (attitude[near].max() > config['contact_attitude_error_deg']
                       or normal_angle[near].max() > config['contact_surface_normal_error_deg']):
        failures.append('CONTACT_ALIGNMENT')
    speed = np.linalg.norm(v, axis=1)
    tilt = np.degrees(np.arctan2(np.linalg.norm(force[:, :2], axis=1), force[:, 2]))
    if speed.max() > .85*config['maximum_speed_m_s'] or tilt.max() > config['maximum_tilt_deg']-5. or force[:, 2].min() <= 3.:
        failures.append('SPEED_TILT_VERTICAL_FORCE')
    bounds = np.asarray(config['flight_box_relative_m'])+center
    if np.any(p < bounds[0]) or np.any(p > bounds[1]):
        failures.append('POSITION_ENVELOPE')
    from .planning_policy import forward_policy
    policy = forward_policy(reference, v, a, config)
    if not policy['passed']:
        failures.append(policy['reason'])
    motor_times = np.linspace(reference.start, reference.end,
                             int(np.ceil((reference.end-reference.start)/tracker.dt))+1)
    indices = np.searchsorted(times, motor_times).clip(0, len(times)-1)
    demand = tracker.reference_demand(motor_times, force[indices], rotations[indices],
                                      world_rate[indices], observation.vehicle, activation)
    if demand is None:
        failures.append('RATE_OR_MOTOR_AUTHORITY')
    reserve = footprint_reserve(geometry, observation.target, frame, contact_position, contact_velocity,
                                contact_rotation, world_rate[contact], config['footprint_reserve'])
    if not reserve['accepted']:
        failures.append('FOOTPRINT_RESERVE')
    horizon = config['footprint_reserve']['horizon_s']
    gravity = np.array([0., 0., -9.81])
    coast_velocity = contact_velocity+horizon*(gravity-(gravity@normal)*normal)
    return dict(status='FAIL' if failures else 'SAMPLED_PASS', failures=failures,
        sample_count=len(times), maximum_sample_dt_s=float(np.diff(times).max()),
        forward_policy=policy,
        plane_crossing_s=crossing_time,
        contact_point_tangent_max_m_s=tangent_max, contact_point_normal_range_m_s=[normal_min, normal_max],
        minimum_finite_edge_margin_m=edge_min,
        minimum_precontact_hull_plane_gap_m=min(float(hull_minimum[:contact].min()) if contact else crossing_hull_gap, crossing_hull_gap),
        maximum_contact_attitude_error_deg=float(attitude[near].max()) if near.any() else None,
        peak_reference_speed_m_s=float(speed.max()), peak_reference_tilt_deg=float(tilt.max()),
        minimum_position_margin_m=float(np.minimum(p-bounds[0], bounds[1]-p).min()),
        peak_finite_difference_rate_rad_s=float(np.linalg.norm(world_rate, axis=1).max()),
        motor_demand=demand, motor_model='Original first-order activation and inverse lead; nominal reference, not actual response',
        footprint_reserve=reserve, coast_speed_squared_m2_s2=float(coast_velocity@coast_velocity),
        coast_model='40 ms tangential gravity coast; no impulse, friction or recovery controller',
        continuous_swept_clearance='NOT_CERTIFIED',
        nonsmooth_contact='UNKNOWN', estimated_5mm_gate='UNKNOWN_POSTIMPACT',
        separation_8cm='NOT_RUN', stable_hold_1s='NOT_RUN', sensor_driven_recovery='NOT_RUN')


def select_terminal(observation, geometry, tracker, config, settings, activation, scene_check):
    """Finite, pre-registered one-DOF search with abstention and separate evidence."""
    if observation.vehicle.source not in ('SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE'):
        raise ValueError('Sensor-derived observation required')
    speeds = settings['tangent_speeds_m_s']
    if len(speeds) > settings['maximum_terminal_choices'] or len(set(speeds)) != len(speeds):
        raise ValueError('Invalid bounded candidate set')
    if len(config.get('release_profiles', [])) > settings['maximum_inherited_profiles_per_choice']:
        raise ValueError('Unregistered profile count')
    results, references = [], {}
    for speed in speeds:
        candidate_config = tangent_config(config, speed)
        attempts = []
        reference = plan_reference(observation, candidate_config, geometry, deepcopy(tracker),
                                   activation=np.array(activation, copy=True), diagnostics=attempts)
        result = dict(tangent_speed_m_s=speed, planner_attempts=attempts, planner_pass=reference is not None,
                      independent_screen=None, scene_screen=None, eligible=False)
        if reference is not None:
            screen = sampled_screen(reference, observation, geometry, deepcopy(tracker), candidate_config,
                                    activation, settings['dense_sample_dt_s'])
            scene = scene_check(reference)
            result.update(independent_screen=screen, scene_screen=scene,
                          eligible=screen['status']=='SAMPLED_PASS' and scene['passed'])
            references[speed] = reference
        results.append(result)
    baseline = next((r for r in results if r['tangent_speed_m_s']==settings['baseline_tangent_speed_m_s']), None)
    accepted = [r for r in results if r['eligible']]
    chosen = min(accepted, key=lambda r: (r['independent_screen']['coast_speed_squared_m2_s2'],
        -r['independent_screen']['footprint_reserve']['minimum_reserve_m'])) if accepted else None
    improved = bool(chosen and baseline and baseline['eligible'] and
        chosen['tangent_speed_m_s'] != baseline['tangent_speed_m_s'] and
        chosen['independent_screen']['coast_speed_squared_m2_s2'] < baseline['independent_screen']['coast_speed_squared_m2_s2'])
    return dict(candidates=results, selected_tangent_speed_m_s=chosen['tangent_speed_m_s'] if improved else None,
                proxy_improved=improved, runtime_adoption=False, task_success=False,
                decision='OFFLINE_CANDIDATE_ONLY' if improved else 'NO_GO_NO_VALIDATED_PROXY_GAIN'), references
