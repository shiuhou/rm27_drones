"""Offline fixed-time joint terminal/midpoint experiment; no runtime integration."""
from copy import deepcopy
from itertools import product

import numpy as np

from rm27_contact_physics.control import Septic
from . import asm2_contact_control as control
from .terminal_selection import tangent_config, sampled_screen


def grid(settings):
    values = list(product(settings['terminal_tangent_m_s'],
                          settings['midpoint_position_delta_m'],
                          settings['midpoint_velocity_delta_m_s']))
    if len(values) > settings['maximum_candidates'] or len(values) > 200:
        raise ValueError('CANDIDATE_BUDGET')
    if not np.isfinite(values).all() or len(set(values)) != len(values):
        raise ValueError('INVALID_GRID')
    return values


def configuration(baseline, parameters, profile_index=0):
    speed, delta_p, delta_v = parameters
    config = tangent_config(baseline, speed)
    profile = config['release_profiles'][profile_index]
    config.update(contact_reference_speed_m_s=profile['normal_speed_m_s'],
                  contact_reference_depth_m=profile['depth_m'],
                  contact_alignment_s=profile['alignment_s'],
                  plan_durations_s=list(profile['durations_s']), release_profiles=[])
    config['contact_planning'].update(surface_alignment=deepcopy(profile['surface_alignment']))
    config['braking_forward_waypoint'][0] += delta_p
    config['braking_forward_waypoint'][1] += delta_v
    return config


def generate(observation, geometry, config):
    if observation.vehicle.source not in ('SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE'):
        raise ValueError('Sensor-derived state required')
    state = observation.vehicle
    p, v, a, _ = geometry.terminal(observation.target, config)
    aligned = config['contact_alignment_s']
    end = (p-aligned*v+.5*aligned**2*a, v-aligned*a, a, np.zeros(3))
    start = (state.position, state.velocity, np.zeros(3), np.zeros(3))
    ref = control.Reference(Septic(start, end, config['plan_durations_s'][0]-aligned),
                            state.timestamp, aligned=aligned)
    return control.coordinate_braking(ref, start, end, observation.target.normal, config)


def measurements(reference, observation, geometry, tracker, config, activation, dt):
    times = np.linspace(reference.start, reference.end,
                        int(np.ceil((reference.end-reference.start)/dt))+1)
    p, v, a, j = reference.samples(times)
    rotation, rate = control._reference_attitude_and_rate(a, j)
    arms = np.einsum('tij,kj->tki', rotation, geometry.pads)
    point_v = v[:, None, :] + np.cross(rate[:, None, :], arms)
    normal = observation.target.normal / np.linalg.norm(observation.target.normal)
    tangent = point_v - (point_v@normal)[:, :, None]*normal
    hull = p[:, None, :] + np.einsum('tij,kj->tki', rotation, geometry.airframe)-observation.target.position
    joins = {}
    for name in ('forward_segments', 'vertical_segments'):
        first, second = getattr(reference, name)
        joins[name] = np.abs(np.asarray(first.sample(first.duration))-np.asarray(second.sample(0.))).ravel().tolist()
    target_p, target_v, target_a, _ = geometry.terminal(observation.target, config)
    terminal = reference.at(reference.end)
    initial = reference.at(reference.start)
    errors = dict(initial_p=float(np.max(np.abs(initial[0]-observation.vehicle.position))),
                  initial_v=float(np.max(np.abs(initial[1]-observation.vehicle.velocity))),
                  terminal_p=float(np.max(np.abs(terminal[0]-target_p))),
                  terminal_v=float(np.max(np.abs(terminal[1]-target_v))),
                  terminal_a=float(np.max(np.abs(terminal[2]-target_a))),
                  terminal_main_jerk=float(np.max(np.abs(reference.at(reference.start+reference.trajectory.duration)[3]))))
    screen = sampled_screen(reference, observation, geometry, deepcopy(tracker), config, activation, dt)
    return dict(independent_screen=screen, continuity_pvaj=joins, boundary_errors=errors,
        continuity_pass=max([*errors.values(), *sum(joins.values(), [])]) <= 1e-8,
        maximum_forward_acceleration_m_s2=float((a@reference.forward_axis).max()),
        minimum_forward_acceleration_m_s2=float((a@reference.forward_axis).min()),
        maximum_forward_speed_rebound_m_s=float(np.max(v@reference.forward_axis-np.minimum.accumulate(v@reference.forward_axis))),
        peak_speed_m_s=float(np.linalg.norm(v, axis=1).max()),
        peak_analytic_rate_rad_s=float(np.linalg.norm(rate, axis=1).max()),
        collective_force_range_N=(tracker.mass*np.array([np.linalg.norm(a+control.GRAVITY, axis=1).min(),
                                                        np.linalg.norm(a+control.GRAVITY, axis=1).max()])).tolist(),
        entire_nominal_reference_hull_plane_min_m=float((hull@normal).min()),
        terminal_com_velocity_m_s=v[-1].tolist(), terminal_body_rates_rad_s=(rotation[-1].T@rate[-1]).tolist(),
        terminal_pad_normal_m_s=(-(point_v[-1]@normal)).tolist(),
        terminal_pad_tangent_m_s=np.linalg.norm(tangent[-1], axis=1).tolist(),
        postimpact='UNKNOWN_NOT_SIMULATED', whole_scene_minimum_clearance_m=None)
