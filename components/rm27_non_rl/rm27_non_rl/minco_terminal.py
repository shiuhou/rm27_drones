"""Finite, current-boundary minimum-snap terminal construction.

This module generates references only. It does not integrate a plant, read
simulator state, optimize a flight, or grant a candidate qualification. The
existing dynamics, tracking, geometry and authority checks still apply to the
complete returned reference, including its retained parent prefix.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import factorial

import numpy as np

from rm27_contact_physics.control import Septic

from .asm2_contact_control import Reference, _profile_boundary


_CONDITION_LIMIT = 1.e12
_PVAJ_TOLERANCE = 1.e-8
_SNAP_TOLERANCE = 1.e-6
_HIGH_DERIVATIVE_SCALED_TOLERANCE = 1.e-9
_BASIS_WEIGHTS = tuple(np.asarray([
    0. if power < order else factorial(power) / factorial(power-order)
    for power in range(8)
]) for order in range(7))


def _finite_array(value, shape, reason):
    array = np.asarray(value, dtype=float)
    if array.shape != shape or not np.isfinite(array).all():
        raise ValueError(reason)
    return array.copy()


def _basis(fraction, order):
    powers = np.maximum(np.arange(8)-order, 0)
    return _BASIS_WEIGHTS[order] * float(fraction)**powers


def _derivative(coefficients, fraction, order, duration):
    return (_basis(fraction, order) @ coefficients) / duration**order


def _polynomial(coefficients, duration):
    """Build the existing normalized Septic without a second interpolation."""
    result = Septic.__new__(Septic)
    result.c = np.asarray(coefficients, dtype=float).copy()
    result.duration = float(duration)
    return result


def minimum_snap_two_piece(head, tail, middle, durations):
    """Return ``((first, second), receipt)`` for a fixed-position inner knot.

    ``head`` and ``tail`` have shape (4, 3), with physical p/v/a/j rows;
    ``middle`` is a position of shape (3,), and ``durations`` are two positive
    seconds. The two normalized seventh-order polynomials satisfy the boundary
    states and C0--C6 continuity. These are the fixed-time minimum-snap
    stationarity conditions, not a solver success or a flight certificate.

    All three coordinates share a row-normalized 16 x 16 linear system. The
    returned ordinary :class:`Septic` objects store ascending normalized-time
    coefficients, matching the existing reference sampler.
    """
    head = _finite_array(head, (4, 3), 'MINCO_INVALID_HEAD')
    tail = _finite_array(tail, (4, 3), 'MINCO_INVALID_TAIL')
    middle = _finite_array(middle, (3,), 'MINCO_INVALID_MIDDLE')
    durations = _finite_array(durations, (2,), 'MINCO_INVALID_DURATIONS')
    if np.any(durations <= 0.):
        raise ValueError('MINCO_POSITIVE_DURATIONS_REQUIRED')

    # Translation removes an irrelevant world-coordinate offset from the solve.
    origin = head[0].copy()
    local_head, local_tail = head.copy(), tail.copy()
    local_head[0] -= origin
    local_tail[0] -= origin
    matrix = np.zeros((16, 16))
    values = np.zeros((16, 3))
    with np.errstate(over='ignore', divide='ignore', invalid='ignore'):
        for order in range(4):
            matrix[order, :8] = _basis(0., order)/durations[0]**order
            values[order] = local_head[order]
            matrix[4+order, 8:] = _basis(1., order)/durations[1]**order
            values[4+order] = local_tail[order]
        for order in range(7):
            matrix[8+order, :8] = _basis(1., order)/durations[0]**order
            matrix[8+order, 8:] = -_basis(0., order)/durations[1]**order
        matrix[15, :8] = _basis(1., 0)
        values[15] = middle-origin
    if not np.isfinite(matrix).all():
        raise ValueError('MINCO_NONFINITE_LINEAR_SYSTEM')
    row_scale = np.max(np.abs(matrix), axis=1)
    if np.any(row_scale <= 0.):
        raise ValueError('MINCO_SINGULAR_LINEAR_SYSTEM')
    scaled_matrix = matrix/row_scale[:, None]
    scaled_values = values/row_scale[:, None]
    try:
        condition = float(np.linalg.cond(scaled_matrix))
        if not np.isfinite(condition) or condition > _CONDITION_LIMIT:
            raise ValueError('MINCO_ILL_CONDITIONED_LINEAR_SYSTEM')
        coefficients = np.linalg.solve(scaled_matrix, scaled_values)
    except np.linalg.LinAlgError as error:
        raise ValueError('MINCO_SINGULAR_LINEAR_SYSTEM') from error
    if not np.isfinite(coefficients).all():
        raise ValueError('MINCO_NONFINITE_COEFFICIENTS')
    coefficients[0] += origin
    coefficients[8] += origin
    first, second = (_polynomial(coefficients[8*index:8*(index+1)], durations[index])
                     for index in range(2))

    # Re-evaluate physical derivatives independently of the assembled system.
    endpoint_errors = {}
    for name, segment, fraction, expected in (
            ('head', first, 0., head), ('tail', second, 1., tail)):
        for order in range(4):
            error = float(np.max(np.abs(_derivative(segment.c, fraction, order,
                                                    segment.duration)-expected[order])))
            endpoint_errors[f'{name}_{order}'] = error
    middle_error = float(np.max(np.abs(_derivative(first.c, 1., 0,
                                                   first.duration)-middle)))
    join_errors, join_scaled_errors = [], []
    for order in range(7):
        left = _derivative(first.c, 1., order, first.duration)
        right = _derivative(second.c, 0., order, second.duration)
        error = float(np.max(np.abs(left-right)))
        scale = max(1., float(np.max(np.abs(left))), float(np.max(np.abs(right))))
        join_errors.append(error)
        join_scaled_errors.append(error/scale)
    if (not np.isfinite(list(endpoint_errors.values()) + [middle_error]
                        + join_errors + join_scaled_errors).all()
            or max(endpoint_errors.values()) > _PVAJ_TOLERANCE
            or middle_error > _PVAJ_TOLERANCE
            or max(join_errors[:4]) > _PVAJ_TOLERANCE
            or join_errors[4] > _SNAP_TOLERANCE
            or max(join_scaled_errors[5:]) > _HIGH_DERIVATIVE_SCALED_TOLERANCE):
        raise ValueError('MINCO_DERIVATIVE_RESIDUAL')
    receipt = dict(
        construction='NORMALIZED_TWO_PIECE_MINIMUM_SNAP_LINEAR_SYSTEM',
        durations_s=durations.tolist(), row_scaled_condition=condition,
        endpoint_max_abs_errors=endpoint_errors, middle_position_max_abs_error=middle_error,
        join_derivative_max_abs_errors=join_errors,
        join_derivative_scaled_errors=join_scaled_errors,
        numerical_tolerances=dict(pvaj_abs=_PVAJ_TOLERANCE, snap_abs=_SNAP_TOLERANCE,
                                  high_derivative_scaled=_HIGH_DERIVATIVE_SCALED_TOLERANCE,
                                  condition_limit=_CONDITION_LIMIT),
        flight_qualification='NOT_CHECKED')
    return (first, second), receipt


@dataclass(frozen=True)
class DeferredReference(Reference):
    """Exact parent prefix followed by its independently stored C3 child.

    The inherited polynomial is a header interpolant, not the piecewise motion.
    Serializers must preserve ``motion`` and ``previous`` explicitly. A wrapper
    preview can be replaced with ``dataclasses.replace`` without changing either.
    """
    motion: Reference | None = None
    construction_receipt: dict | None = None

    @property
    def departure(self):
        return self.motion.start

    @property
    def end(self):
        return self.motion.end

    def at(self, now):
        reference = self.previous if self.previous is not None and now <= self.departure else self.motion
        return reference.at(now)

    def samples(self, times):
        times = np.asarray(times, dtype=float)
        if self.previous is None or not len(times):
            return self.motion.samples(times)
        prefix = times <= self.departure
        if np.all(prefix):
            return self.previous.samples(times)
        if not np.any(prefix):
            return self.motion.samples(times)
        # A mixed grid must also evaluate each branch only on its own times.
        # Evaluating the full child then overwriting its prefix repeats work
        # through every successor in a piecewise terminal reference.
        values = np.empty((4, len(times), 3))
        values[:, prefix] = self.previous.samples(times[prefix])
        values[:, ~prefix] = self.motion.samples(times[~prefix])
        return values

    def forward_values(self, times, segments=None):
        # Keep the scalar helper consistent with the wrapper's actual clock.
        if segments is None or segments is self.forward_segments:
            return self.samples(times) @ self.forward_axis
        if segments is self.vertical_segments:
            return self.samples(times)[:, :, 2]
        raise ValueError('DEFERRED_REFERENCE_UNKNOWN_SEGMENTS')


def generate(observation, config, geometry, tracker, previous, duration, blend,
             *, prepared_boundary=None):
    """Construct one state-conditioned terminal reference without qualifying it.

    ``duration`` spans adoption to the end of the unchanged alignment tail. With
    a parent, one real control tick remains on that parent; the child begins at
    its full p/v/a/j boundary. ``blend`` remains an API argument for the finite
    caller, but this Direct C3 family uses no weighted blend or blend cross terms.
    """
    adoption = float(observation.vehicle.timestamp)
    duration, requested_blend = float(duration), float(blend)
    dt = float(tracker.dt)
    alignment = float(config['contact_alignment_s'])
    if (not np.isfinite([adoption, duration, requested_blend, dt, alignment]).all()
            or duration <= 0. or requested_blend < 0. or dt <= 0. or alignment < 0.):
        raise ValueError('MINCO_INVALID_REFERENCE_TIMING')
    delay = dt if previous is not None else 0.
    departure = adoption+delay
    main_duration = duration-delay-alignment
    braking = float(config['forward_braking_s'])
    if not np.isfinite(braking) or braking <= 0. or main_duration <= braking:
        raise ValueError('MINCO_TWO_PIECE_TIME_ALLOCATION')
    first_duration = main_duration-braking

    # The original terminal geometry and reverse-propagated alignment boundary
    # remain unchanged. Only a missing parent uses an estimated initial p/v.
    cfg = dict(config, initialize_reference_from_estimate=True)
    start, end, _ = (_profile_boundary(observation, cfg, geometry, previous)
                     if prepared_boundary is None else prepared_boundary)
    if previous is not None:
        start = previous.at(departure)
    head = _finite_array(start, (4, 3), 'MINCO_INVALID_PARENT_BOUNDARY')
    tail = _finite_array(end, (4, 3), 'MINCO_INVALID_TERMINAL_BOUNDARY')
    normal = _finite_array(observation.target.normal, (3,), 'MINCO_INVALID_TARGET_NORMAL')
    axis = -np.r_[normal[:2], 0.]
    axis_norm = float(np.linalg.norm(axis))
    if axis_norm <= 1.e-12:
        raise ValueError('MINCO_UNDEFINED_FORWARD_AXIS')
    axis /= axis_norm

    seed = Septic(head, tail, main_duration)
    middle = np.asarray(seed.sample(first_duration)[0]).copy()
    forward_waypoint = _finite_array(config.get('braking_forward_waypoint', [0., 0., 0., 0.]),
                                     (4,), 'MINCO_INVALID_FORWARD_WAYPOINT')
    middle += forward_waypoint[0]*axis
    vertical_waypoint = config.get('braking_vertical_waypoint')
    if vertical_waypoint is not None:
        middle[2] += _finite_array(vertical_waypoint, (4,),
                                   'MINCO_INVALID_VERTICAL_WAYPOINT')[0]
    pieces, numerical = minimum_snap_two_piece(head, tail, middle,
                                               [first_duration, braking])
    forward = tuple(_polynomial((piece.c @ axis)[:, None], piece.duration) for piece in pieces)
    vertical = tuple(_polynomial(piece.c[:, 2:3], piece.duration) for piece in pieces)
    # The untouched lateral coordinate comes from the global same-endpoint seed.
    motion = Reference(seed, departure, aligned=alignment, forward_segments=forward,
                       forward_axis=axis, vertical_segments=vertical)
    receipt = dict(numerical, generator='DYNAMIC_PARENT_C3_MINIMUM_SNAP',
        adoption_s=adoption, departure_s=departure,
        requested_total_duration_s=duration, requested_blend_s=requested_blend,
        actual_weighted_blend_s=0., parent_prefix_s=delay,
        main_duration_s=main_duration, alignment_s=alignment,
        middle_position_m=middle.tolist(), boundary_source=(
            'PARENT_REFERENCE_AT_DYNAMIC_DEPARTURE' if previous is not None else 'CURRENT_ESTIMATED_STATE'),
        lateral_source='SAME_ENDPOINT_GLOBAL_SEPTIC',
        middle_derivatives='MINIMUM_SNAP_C6_NOT_SAVED_WAYPOINT_DERIVATIVES')
    if previous is None:
        # Keep one public type/receipt contract on both cold and parent paths.
        return DeferredReference(seed, adoption, aligned=alignment,
            forward_segments=forward, forward_axis=axis, vertical_segments=vertical,
            motion=motion, construction_receipt=receipt)
    actual_start = _finite_array(previous.at(adoption), (4, 3), 'MINCO_INVALID_PARENT_BOUNDARY')
    receipt['adoption_estimate_reference_position_error_m'] = float(np.linalg.norm(
        observation.vehicle.position-actual_start[0]))
    receipt['adoption_estimate_reference_velocity_error_m_s'] = float(np.linalg.norm(
        observation.vehicle.velocity-actual_start[1]))
    header = Septic(actual_start, tail, duration-alignment)
    return DeferredReference(header, adoption, previous=previous, blend=0., aligned=alignment,
        blend_delay_s=delay, forward_segments=forward, forward_axis=axis,
        vertical_segments=vertical, motion=motion, construction_receipt=receipt)
