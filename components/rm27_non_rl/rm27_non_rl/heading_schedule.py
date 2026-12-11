"""Smooth heading selection for a moving approach reference."""
from dataclasses import dataclass

import numpy as np
from numpy.polynomial.polynomial import polyder, polyval


@dataclass(frozen=True)
class HeadingSchedule:
    start_s: float
    duration_s: float
    initial_yaw_rad: float
    final_yaw_rad: float

    def __post_init__(self):
        if (not np.isfinite([self.start_s, self.duration_s, self.initial_yaw_rad,
                             self.final_yaw_rad]).all() or self.duration_s <= 0.):
            raise ValueError('INVALID_HEADING_SCHEDULE')

    def derivatives(self, times):
        """Yaw and three time derivatives with stationary endpoints."""
        times = np.asarray(times, dtype=float)
        if not np.isfinite(times).all():
            raise ValueError('INVALID_HEADING_TIME')
        phase = np.clip((times-self.start_s)/self.duration_s, 0., 1.)
        delta = np.arctan2(np.sin(self.final_yaw_rad-self.initial_yaw_rad),
                           np.cos(self.final_yaw_rad-self.initial_yaw_rad))
        coefficients = delta*np.array([0., 0., 0., 0., 35., -84., 70., -20.])
        coefficients[0] = self.initial_yaw_rad
        yaw = [polyval(phase, coefficients)]
        interior = (times > self.start_s) & (times < self.start_s+self.duration_s)
        for order in range(1, 4):
            yaw.append(np.where(interior, polyval(phase, polyder(coefficients, order))
                                / self.duration_s**order, 0.))
        return np.stack(yaw)

    def heading_series(self, times):
        """Taylor coefficients of the horizontal heading through order three."""
        yaw, rate, acceleration, jerk = self.derivatives(times)
        h = np.stack((np.cos(yaw), np.sin(yaw), np.zeros_like(yaw)), axis=-1)
        tangent = np.stack((-np.sin(yaw), np.cos(yaw), np.zeros_like(yaw)), axis=-1)
        return np.stack((h, rate[..., None]*tangent,
            (acceleration[..., None]*tangent-rate[..., None]**2*h)/2.,
            ((jerk-rate**3)[..., None]*tangent-3.*(rate*acceleration)[..., None]*h)/6.))
