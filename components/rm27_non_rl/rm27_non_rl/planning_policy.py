"""Explicit scope for the historical monotonic-forward reference policy.

This is a trajectory-shape policy, not a replacement for dynamics, contact,
geometry, tracking or adoption checks. Its legacy measurements are retained
even when an identified contact-feedback MINCO reference opts out of the shape
restriction. Unrecognized policies and candidate families fail closed.
"""
from collections.abc import Mapping

import numpy as np


LEGACY_FORWARD_POLICY = 'LEGACY_MONOTONIC_FORWARD'
CONTACT_FEEDBACK_FORWARD_POLICY = 'CONTACT_FEEDBACK_PHYSICAL_GATES'
MINCO_GENERATOR = 'DYNAMIC_PARENT_C3_MINIMUM_SNAP'
MINCO_CONSTRUCTION = 'NORMALIZED_TWO_PIECE_MINIMUM_SNAP_LINEAR_SYSTEM'
C5_GENERATOR = 'DYNAMIC_PARENT_C5_TERMINAL'
C5_CONSTRUCTIONS = frozenset((
    'THREE_SEPTIC_C5_ENDPOINT_LINEAR_SYSTEM',
    'FOUR_SEPTIC_C5_TWO_SAVED_WAYPOINTS',
    'FOUR_SEPTIC_C5_CONSTRAINED_SHAPE',
    'LOCAL_C5_COLLARS_OF_SAVED_C4',
    'LOCAL_C5_COLLARS_OF_FRESH_QUERY_C4',
))


def is_contact_feedback_family(generator, construction):
    """Return whether ``(generator, construction)`` is an explicitly opted-in family."""
    return (
        (generator == MINCO_GENERATOR and construction == MINCO_CONSTRUCTION)
        or (generator == C5_GENERATOR and construction in C5_CONSTRUCTIONS)
    )


def forward_policy(reference, velocity, acceleration, config):
    """Evaluate scope and report the unchanged .010/.001 legacy thresholds.

    Inputs are samples of the actual complete reference, including its parent
    prefix. A successful result here authorizes only continuing the remaining
    checks; it never qualifies a trajectory or authorizes a flight.
    """
    feedback = config.get('green_guidance', {}).get('contact_feedback', {})
    requested = feedback.get('forward_policy', LEGACY_FORWARD_POLICY)
    receipt = getattr(reference, 'construction_receipt', None)
    receipt = receipt if isinstance(receipt, Mapping) else {}
    result = dict(requested_policy=requested, applied_policy=None,
        candidate_generator=receipt.get('generator'),
        candidate_construction=receipt.get('construction'),
        maximum_forward_acceleration_m_s2=None, speed_regain_m_s=None,
        acceleration_limit_m_s2=.010, speed_regain_limit_m_s=.001,
        acceleration_margin_m_s2=None, speed_regain_margin_m_s=None,
        legacy_pass=None, legacy_failure=None, passed=False, reason=None,
        scope='COMPLETE_REFERENCE_INCLUDING_RETAINED_PARENT_PREFIX',
        qualification='POLICY_ONLY_ALL_OTHER_CHECKS_STILL_REQUIRED')

    def reject(reason):
        result['reason'] = reason
        result['policy_reason'] = reason
        return result

    # This is deliberate opt-in, not a general config-controlled bypass.
    if requested not in (LEGACY_FORWARD_POLICY, CONTACT_FEEDBACK_FORWARD_POLICY):
        return reject('UNKNOWN_FORWARD_POLICY')
    if requested == CONTACT_FEEDBACK_FORWARD_POLICY:
        if feedback.get('enabled') is not True:
            return reject('FORWARD_POLICY_CONTACT_FEEDBACK_DISABLED')
        if not is_contact_feedback_family(receipt.get('generator'), receipt.get('construction')):
            return reject('FORWARD_POLICY_FAMILY_MISMATCH')
    result['applied_policy'] = requested

    axis = getattr(reference, 'forward_axis', None)
    if axis is None:
        if requested == CONTACT_FEEDBACK_FORWARD_POLICY:
            return reject('FORWARD_POLICY_AXIS_REQUIRED')
        result.update(passed=True, policy_reason='LEGACY_NO_FORWARD_SHAPE_AXIS')
        return result
    velocity = np.asarray(velocity, dtype=float)
    acceleration = np.asarray(acceleration, dtype=float)
    axis = np.asarray(axis, dtype=float)
    if (axis.shape != (3,) or velocity.ndim != 2 or velocity.shape[1:] != (3,)
            or acceleration.shape != velocity.shape or not len(velocity)
            or not np.isfinite(axis).all() or np.linalg.norm(axis) <= 0.
            or not np.isfinite(velocity).all() or not np.isfinite(acceleration).all()):
        return reject('FORWARD_POLICY_INVALID_SAMPLES')
    projected = velocity @ axis
    maximum_acceleration = float((acceleration @ axis).max())
    regain = float((projected-np.minimum.accumulate(projected)).max())
    legacy_pass = maximum_acceleration <= .010 and regain <= .001
    result.update(maximum_forward_acceleration_m_s2=maximum_acceleration,
        speed_regain_m_s=regain, acceleration_margin_m_s2=.010-maximum_acceleration,
        speed_regain_margin_m_s=.001-regain, legacy_pass=bool(legacy_pass),
        legacy_failure=None if legacy_pass else 'FORWARD_REACCELERATION')
    if requested == LEGACY_FORWARD_POLICY and not legacy_pass:
        return reject('FORWARD_REACCELERATION')
    if requested == CONTACT_FEEDBACK_FORWARD_POLICY:
        policy_reason = ('VERIFIED_C5_LEGACY_SHAPE_REPORTED_ONLY'
                         if receipt.get('generator') == C5_GENERATOR
                         else 'VERIFIED_MINCO_LEGACY_SHAPE_REPORTED_ONLY')
    else:
        policy_reason = 'LEGACY_FORWARD_SHAPE_PASS'
    result.update(passed=True, policy_reason=policy_reason)
    return result
