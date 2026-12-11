"""Declared initial conditions for the approved front-side entry study."""
from itertools import product

import numpy as np


def entry_matrix(mapping, *, stand_off_m, height_m, confirmation=False):
    """Place starts on a horizontal arc around the registered plate centre.

    These are experiment initial conditions. Controllers must acquire their
    state through the estimator after normal navigation reaches the entry.
    """
    center = np.asarray(mapping['armor_surface_center_m'], dtype=float)
    normal = np.asarray(mapping['armor_normal'], dtype=float)
    if (center.shape != (3,) or normal.shape != (3,)
            or not np.isfinite(np.r_[center, normal, stand_off_m, height_m]).all()
            or stand_off_m <= 0. or np.linalg.norm(normal[:2]) < 1.e-8):
        raise ValueError('INVALID_ENTRY_GEOMETRY')
    outward = np.r_[normal[:2] / np.linalg.norm(normal[:2]), 0.]
    lateral = np.cross([0., 0., 1.], outward)
    angles = (-30., 0., 30.) if confirmation else (-45., 0., 45.)
    speeds = (.25, .40, .45) if confirmation else (.20, .35, .50)
    cases = []
    for angle, speed in product(angles, speeds):
        radians = np.deg2rad(angle)
        radial = np.cos(radians)*outward + np.sin(radians)*lateral
        position = center + stand_off_m*radial
        position[2] = height_m
        velocity = -speed*radial
        yaw = float(np.arctan2(velocity[1], velocity[0]))
        cases.append(dict(
            id=f'angle_{angle:+03.0f}_speed_{speed:.2f}', angle_deg=angle,
            speed_m_s=speed, position_nwu_m=position.tolist(),
            velocity_nwu_m_s=velocity.tolist(), yaw_rad=yaw,
            orientation_wxyz=[float(np.cos(yaw/2.)), 0., 0., float(np.sin(yaw/2.))],
            roll_pitch_limit_deg=5., source='EXPERIMENT_INITIAL_CONDITION',
            domain='CONFIRMATION' if confirmation else 'DEVELOPMENT'))
    return cases
