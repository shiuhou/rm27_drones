"""Inverse arrival requirements for the existing terminal trajectory family.

The optimizer proposes navigation requirements; only independent original
screens can qualify a proposal. It has no plant state or integration access.
"""
from dataclasses import replace

import numpy as np
from scipy.optimize import minimize_scalar
from rm27_contact_physics.control import Septic

from . import asm2_contact_control as control
from .candidate_f import generate


def arrival_reference(observation, geometry, config, distance, parameters):
    speed, height, vertical_speed, duration = np.asarray(parameters, dtype=float)
    if observation.vehicle.source not in ('SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE'):
        raise ValueError('SENSOR_STATE_REQUIRED')
    if not np.isfinite([distance, speed, height, vertical_speed, duration]).all():
        raise ValueError('NONFINITE_ARRIVAL')
    axis = -np.r_[observation.target.normal[:2], 0.]
    axis /= np.linalg.norm(axis)
    position = observation.target.position-distance*axis
    position[2] += height
    velocity = speed*axis+np.array([0., 0., vertical_speed])
    state = replace(observation.vehicle, position=position, velocity=velocity,
                    rotation=np.eye(3), omega_body=np.zeros(3))
    proposed = control.Observation(state, observation.target)
    parameters_config = dict(config, plan_durations_s=[duration])
    return proposed, generate(proposed, geometry, parameters_config), parameters_config


def arrival_residual(reference, observation, geometry, config):
    times = np.linspace(reference.start, reference.end, 161)
    p, v, a, j = reference.samples(times)
    rotations, rates = control._reference_attitude_and_rate(a, j)
    force = a+control.GRAVITY
    axis = reference.forward_axis
    normal = observation.target.normal
    arm = np.einsum('tij,kj->tki', rotations, geometry.pads)
    gap = (p[:, None, :]+arm-observation.target.position)@normal
    point_velocity = v[:, None, :]+np.cross(rates[:, None, :], arm)
    closing = -(point_velocity@normal)
    tangent = np.linalg.norm(point_velocity+closing[..., None]*normal, axis=-1)
    support = gap <= gap.min(axis=1)[:, None]+.00015
    near_weight = (gap.min(axis=1) <= config['contact_planning']['contact_lead_clearance_m'])[:, None]*support
    angle = np.degrees(np.arccos(np.clip(rotations[:, :, 2]@normal, -1., 1.)))
    tilt = np.degrees(np.arctan2(np.linalg.norm(force[:, :2], axis=1), force[:, 2]))
    bounds = np.asarray(config['flight_box_relative_m'])+observation.target.position
    excess = lambda value: np.maximum(value, 0.).ravel()
    return np.concatenate((
        excess((a@axis-.008)/.1),
        excess((v@axis-np.minimum.accumulate(v@axis)-.0008)/.01),
        excess((np.linalg.norm(v, axis=1)-.85*config['maximum_speed_m_s'])/.1),
        excess((tilt-config['maximum_tilt_deg']+5.)/5.),
        excess((3.-force[:, 2])/.5),
        excess((bounds[0]-p)/.01), excess((p-bounds[1])/.01),
        excess((tangent-config['contact_max_tangent_speed_m_s'])*near_weight/.05),
        excess((closing-config['contact_max_normal_speed_m_s'])*near_weight/.05),
        excess(-closing*near_weight/.05),
        excess((angle-config['contact_surface_normal_error_deg'])*near_weight.max(axis=1)/5.)))


def entry_duration_seed(observation, previous, config, *, require_forward_motion=True):
    """Existing inverse-arrival guess, with desired-state provenance.

    Parent p/v define a continuous reference boundary. The observation and
    actuator history still enter the original tracking and feasibility checks;
    this requirement is neither a fabricated measurement nor a reachable-set
    certificate. Parent a/j are retained, not zeroed to improve the seed.
    """
    state, target = observation.vehicle, observation.target
    if state.source not in ('SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE', 'SENSOR_ESTIMATED_SYNTHETIC'):
        raise ValueError('SENSOR_STATE_REQUIRED')
    settings = config.get('green_guidance', {}).get('inverse_arrival', {})
    contracts = [r for r in settings.get('contracts', []) if r['eligible']]
    if not contracts:
        raise ValueError('NO_INVERSE_REQUIREMENTS')
    axis = -np.r_[target.normal[:2], 0.]
    axis /= np.linalg.norm(axis)
    p, v, a, j = previous.at(state.timestamp)
    speed = float(v@axis)
    distance = float((target.position-p)@axis)
    if (not np.isfinite(np.r_[p, v, a, j, speed, distance]).all()
            or (require_forward_motion and speed <= 0.)):
        raise ValueError('NONPOSITIVE_APPROACH_SPEED')
    nearest = min(contracts, key=lambda r:abs(r['distance_m']-distance)+abs(r['parameters'][0]-speed))
    base_speed, height, vertical_speed, base_duration = nearest['parameters']
    braking = config['forward_braking_s']+config['contact_alignment_s']
    raw = (base_duration+(distance-nearest['distance_m'])/max(speed, .1)
           +(base_duration-braking)*(base_speed/max(speed, .1)-1.))
    duration = float(np.clip(raw, *settings['duration_bounds_s']))
    goal = np.asarray(target.position)-nearest['distance_m']*axis
    goal[2] += height
    velocity = base_speed*axis+np.array([0., 0., vertical_speed])
    return duration, dict(policy='EXISTING_INVERSE_SEED', duration_s=duration,
        unclipped_duration_s=float(raw), distance_m=distance, forward_speed_m_s=speed,
        parent_acceleration_forward_m_s2=float(a@axis), parent_jerk_forward_m_s3=float(j@axis),
        source_contract_distance_m=nearest['distance_m'], required_position_m=goal.tolist(),
        required_velocity_m_s=velocity.tolist(), source_terminal_duration_s=base_duration,
        estimated_position_residual_m=(state.position-goal).tolist(),
        estimated_velocity_residual_m_s=(state.velocity-velocity).tolist(),
        source='OFFLINE_INVERSE_TERMINAL_REQUIREMENT',
        actual_state_requires_revalidation=True, uncertainty='UNCALIBRATED_REQUIREMENT',
        parent_boundary='PRESERVED_P_V_A_J', physical_reachability='NOT_RUN')


def adaptive_duration(observation, previous, geometry, config, deadline, clock):
    state = observation.vehicle
    endpoint, velocity, acceleration, _ = geometry.terminal(observation.target, config)
    aligned = config['contact_alignment_s']
    end = (endpoint-aligned*velocity+.5*aligned**2*acceleration,
           velocity-aligned*acceleration, acceleration, np.zeros(3))
    start = previous.at(state.timestamp)
    best = None
    calls = 0
    def objective(duration):
        nonlocal best, calls
        if clock() >= deadline:
            raise TimeoutError('SOLVER_DEADLINE')
        ref = control.Reference(Septic(start, end, duration-aligned), state.timestamp,
            previous, config['plan_blend_s'][0], aligned, blend_delay_s=config['control_dt_s'])
        ref = control.coordinate_braking(ref, start, end, observation.target.normal, config)
        _, v, a, _ = ref.samples(state.timestamp+np.linspace(0., duration, 101))
        forward = v@ref.forward_axis
        score = float(max((a@ref.forward_axis).max()-.008, 0.)**2+
                      100*max((forward-np.minimum.accumulate(forward)).max()-.0008, 0.)**2)
        calls += 1
        if best is None or score < best[0]:
            best = (score, duration)
        return score
    try:
        guess, _ = entry_duration_seed(observation, previous, config, require_forward_motion=False)
        if objective(guess) <= 1e-14:
            return [guess],dict(calls=calls,forward_residual_squared=best[0],duration_s=guess)
        minimize_scalar(objective, bounds=config['green_guidance']['inverse_arrival']['duration_bounds_s'],
                        method='bounded', options=dict(maxiter=13, xatol=.0002))
    except TimeoutError:
        return [], dict(reason='SOLVER_DEADLINE', calls=calls)
    return [best[1]], dict(calls=calls, forward_residual_squared=best[0], duration_s=best[1])


def tracking_margin(observation, guide, config, reserve=None):
    state, target = observation.vehicle, observation.target
    if state.source not in ('SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE', 'SENSOR_ESTIMATED_SYNTHETIC'):
        raise ValueError('SENSOR_STATE_REQUIRED')
    position, velocity = guide.at(state.timestamp)[:2]
    error_p, error_v = state.position-position, state.velocity-velocity
    normal = target.normal/np.linalg.norm(target.normal)
    across = np.cross(normal, [1., 0., 0.]); across /= np.linalg.norm(across)
    axes = np.array([np.cross(across,normal),across])
    if reserve is None:
        reserves = [r['independent']['footprint_reserve'] for r in
            config['green_guidance']['inverse_arrival']['contracts'] if r['eligible']]
        limits = np.min([r['axis_reserve_m'] for r in reserves], axis=0)
        horizon = max(r['horizon_s'] for r in reserves)
    else:
        limits = np.array(reserve['axis_reserve_m'])
        horizon = reserve['horizon_s']
    used = abs(axes@error_p)+horizon*abs(axes@error_v)
    normal_used = abs(normal@error_p)+horizon*abs(normal@error_v)
    finite = np.isfinite(np.r_[error_p,error_v,used,normal_used]).all()
    return dict(passed=bool(finite and np.all(used <= limits) and normal_used <= config['contact_plane_error_m']),
        position_residual_m=error_p.tolist(),velocity_residual_m_s=error_v.tolist(),
        axis_used_m=used.tolist(),axis_available_m=limits.tolist(),normal_used_m=float(normal_used),
        normal_available_m=config['contact_plane_error_m'],horizon_s=horizon,
        meaning='Observed tracking residual; not calibrated uncertainty or a future clearance guarantee')


def correction_reference(observation, tracker, config, previous, *, brake=False):
    from .asm2_guidance import parent_support
    state, target = observation.vehicle, observation.target
    if not parent_support(previous, state.timestamp, config['plan_blend_s'][0], tracker.dt)['passed']:
        return None
    duration = config['green_guidance']['guidance_duration_s']
    axis = -np.r_[target.normal[:2],0.]; axis /= np.linalg.norm(axis)
    # Use the measured boundary and target requirement. The old finite reference
    # need only cover the splice, never the new correction's complete duration.
    endpoint = state.position + duration*state.velocity
    velocity = np.array(state.velocity, copy=True)
    endpoint[1] = target.position[1]
    velocity[1] = 0.
    contracts = [r for r in config['green_guidance']['inverse_arrival']['contracts'] if r['eligible']]
    requirement = min(contracts,key=lambda r:abs(r['parameters'][0]-state.velocity@axis))
    velocity += (requirement['parameters'][0]-velocity@axis)*axis
    endpoint[2] = target.position[2]+requirement['parameters'][1]
    velocity[2] = requirement['parameters'][2]
    edge = min(r['distance_m'] for r in config['green_guidance']['inverse_arrival']['contracts'] if r['eligible'])
    available = (target.position-state.position)@axis-edge
    moving_speed = min(float(velocity@axis), 2*available/duration-float(state.velocity@axis))
    if not brake and moving_speed < config['green_guidance']['minimum_moving_speed_m_s']:
        return None
    if brake:
        endpoint = state.position+.5*duration*state.velocity
        velocity = np.zeros(3)
    else:
        velocity += (moving_speed-velocity@axis)*axis
        endpoint += ((state.position+.5*duration*(state.velocity+velocity)-endpoint)@axis)*axis
    acceleration, jerk = previous.at(state.timestamp)[2:]
    return control.Reference(Septic((state.position,state.velocity,acceleration,jerk),
        (endpoint,velocity,np.zeros(3),np.zeros(3)),duration),state.timestamp,
        previous,config['plan_blend_s'][0],blend_delay_s=tracker.dt)


def _direct_parent_guidance(state, previous, endpoint, velocity, axis, duration, settling, dt):
    """Existing guidance pieces with a one-tick exact parent/C3 boundary.

    End and transverse-settling clocks stay at the requested absolute times.
    The parent boundary is a reference, not a substitute measurement; its
    difference from the actual estimate remains recorded and must still pass
    the unchanged tracking/dynamics/application checks.
    """
    from .minco_terminal import DeferredReference
    adoption = float(state.timestamp)
    delay = float(dt)
    if (not np.isfinite([adoption, duration, settling, delay]).all()
            or delay <= 0. or duration <= delay or settling <= delay):
        raise ValueError('DIRECT_GUIDANCE_TIMING')
    departure = adoption+delay
    start = previous.at(departure)
    end = (endpoint, velocity, np.zeros(3), np.zeros(3))
    motion_duration = duration-delay
    motion_settling = settling-delay
    longitudinal = Septic(start, end, motion_duration)
    motion = control.Reference(longitudinal, departure)
    if settling < duration:
        across = np.cross([0., 0., 1.], axis)
        middle = [np.array(value, copy=True) for value in longitudinal.sample(motion_settling)]
        for order, value in enumerate(middle):
            value += ((endpoint if order == 0 else np.zeros(3))-value)@across*across
            value[2] = endpoint[2] if order == 0 else 0.
        boundary = lambda values: tuple(np.asarray([value]) for value in values)
        motion = replace(motion, trajectory=Septic(start, middle, motion_settling),
            aligned=duration-settling, forward_axis=axis,
            forward_segments=(Septic(boundary(value@axis for value in start),
                boundary(value@axis for value in middle), motion_settling),
                Septic(boundary(value@axis for value in middle),
                    boundary(value@axis for value in end), duration-settling)),
            vertical_segments=(Septic(boundary(value[2] for value in start),
                boundary(value[2] for value in middle), motion_settling),
                Septic(boundary(value[2] for value in middle),
                    boundary(value[2] for value in end), duration-settling)))
    actual_start = previous.at(adoption)
    receipt = dict(generator='DIRECT_PARENT_C3_GUIDANCE',
        construction='EXISTING_GUIDED_ARRIVAL_WITH_PARENT_C3_BOUNDARY',
        adoption_s=adoption, departure_s=departure, parent_prefix_s=delay,
        requested_total_duration_s=float(duration), requested_end_s=adoption+duration,
        actual_weighted_blend_s=0., motion_duration_s=motion_duration,
        transverse_settling_at_s=adoption+settling,
        motion_transverse_settling_s=motion_settling,
        requested_endpoint_position_m=np.asarray(endpoint).tolist(),
        requested_endpoint_velocity_m_s=np.asarray(velocity).tolist(),
        boundary_source='PARENT_REFERENCE_AT_DYNAMIC_DEPARTURE',
        adoption_estimate_reference_position_residual_m=(
            state.position-actual_start[0]).tolist(),
        adoption_estimate_reference_velocity_residual_m_s=(
            state.velocity-actual_start[1]).tolist(),
        residual_role='PRESERVED_OBSERVATION_NOT_ZEROED_OR_CALIBRATED_UNCERTAINTY',
        qualification='NOT_CHECKED')
    # The header remains serialization metadata; DeferredReference executes
    # its exact parent prefix and the independently stored piecewise motion.
    return DeferredReference(Septic(actual_start, end, duration), adoption,
        previous=previous, blend=0., blend_delay_s=delay,
        forward_segments=motion.forward_segments, forward_axis=motion.forward_axis,
        vertical_segments=motion.vertical_segments, motion=motion,
        construction_receipt=receipt)


def guided_arrival(observation, tracker, config, previous=None, *, limit=None):
    from .asm2_guidance import parent_support
    state, target = observation.vehicle, observation.target
    if previous is not None and not parent_support(
            previous, state.timestamp, config['plan_blend_s'][0], tracker.dt)['passed']:
        return []
    feedback = config['green_guidance'].get('contact_feedback', {})
    direct_splice = (previous is not None
        and config['green_guidance'].get('state_conditioned') is True
        and feedback.get('enabled') is True
        and feedback.get('moving_splice') == 'DIRECT_PARENT_C3')
    settings = config['green_guidance']['inverse_arrival']
    axis = -np.r_[target.normal[:2], 0.]
    axis /= np.linalg.norm(axis)
    requirements = []
    for row in settings['contracts']:
        if not row['eligible']:
            continue
        speed, height, vz, terminal_duration = row['parameters']
        endpoint = target.position-row['distance_m']*axis
        endpoint[2] += height
        velocity = speed*axis+np.array([0., 0., vz])
        if row.get('source')=='CONTACT_CONSTRAINT_FEEDBACK':
            endpoint = np.asarray(row['position_m'],dtype=float).copy()
            velocity = np.asarray(row['velocity_m_s'],dtype=float).copy()
            if not np.isfinite(np.r_[endpoint,velocity]).all():
                continue
        distance = (endpoint-state.position)@axis
        duration = 2*distance/(speed+state.velocity@axis)
        if not settings['guidance_duration_bounds_s'][0] <= duration <= settings['guidance_duration_bounds_s'][1]:
            continue
        cost = np.linalg.norm(velocity-state.velocity)**2+((endpoint[2]-state.position[2])/duration)**2
        requirements.append((float(cost), endpoint, velocity, dict(distance_m=row['distance_m'],
            position_m=endpoint.tolist(), velocity_m_s=velocity.tolist(), terminal_duration_s=terminal_duration,
            guidance_duration_s=duration, source=row.get('source','OFFLINE_INVERSE_TERMINAL_REQUIREMENT'),
            actual_state_requires_revalidation=True)))
    # Rank requirements before generation: a reserved brake uses one of the
    # three adjustment slots, not an extra fourth reference after slicing.
    requirements.sort(key=lambda item:item[0])
    acceleration = state.rotation[:, 2]*np.sum(tracker.expected_activation)/tracker.mass-control.GRAVITY
    jerk = state.rotation@np.cross(state.omega_body, [0., 0., np.sum(tracker.expected_activation)/tracker.mass])
    if previous is not None:
        acceleration, jerk = previous.at(state.timestamp)[2:]
    start = (state.position, state.velocity, acceleration, jerk)
    choices = []
    for cost, endpoint, velocity, requirement in requirements[:limit]:
        duration = requirement['guidance_duration_s']
        end = (endpoint, velocity, np.zeros(3), np.zeros(3))
        if direct_splice:
            settling = min(config['green_guidance']['guidance_duration_s'], duration)
            ref = _direct_parent_guidance(state, previous, endpoint, velocity, axis,
                                         duration, settling, tracker.dt)
            requirement.update(transverse_settling_s=settling,
                               moving_splice='DIRECT_PARENT_C3')
            choices.append((cost, ref, requirement))
            continue
        longitudinal = Septic(start, end, duration)
        settling = min(config['green_guidance']['guidance_duration_s'], duration)
        ref = control.Reference(longitudinal, state.timestamp, previous,
            config['plan_blend_s'][0] if previous is not None else 0.,
            blend_delay_s=tracker.dt if previous is not None else 0.)
        if settling < duration:
            # Longitudinal travel time must not stretch transient transverse
            # a/j into large excursions. Reuse the existing C3 segment format:
            # settle laterally then hold; settle altitude then build final vz.
            across = np.cross([0., 0., 1.], axis)
            middle = [np.array(value, copy=True) for value in longitudinal.sample(settling)]
            for order, value in enumerate(middle):
                value += ((endpoint if order == 0 else np.zeros(3))-value)@across*across
                value[2] = endpoint[2] if order == 0 else 0.
            boundary = lambda values: tuple(np.asarray([value]) for value in values)
            ref = replace(ref, trajectory=Septic(start, middle, settling), aligned=duration-settling,
                forward_axis=axis,
                forward_segments=(Septic(boundary(value@axis for value in start),
                    boundary(value@axis for value in middle), settling),
                    Septic(boundary(value@axis for value in middle),
                        boundary(value@axis for value in end), duration-settling)),
                vertical_segments=(Septic(boundary(value[2] for value in start),
                    boundary(value[2] for value in middle), settling),
                    Septic(boundary(value[2] for value in middle),
                        boundary(value[2] for value in end), duration-settling)))
        requirement['transverse_settling_s'] = settling
        choices.append((cost, ref, requirement))
    return choices
