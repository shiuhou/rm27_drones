"""Native PX4 kinematics to G0, without authority or actuator reconstruction.

The caller owns the source/identity registrations and simulated ancestry. The
registered source frame is the consumer's local world, not PX4's NED input:
expressing the input there before the existing adapter preserves both the shared
NED state and the consumer's inverse projection. Original native evidence stays
in a versioned extension. Decision-prediction evidence is checked separately;
no transport or control is performed.
"""
import math

import numpy as np
from scipy.spatial.transform import Rotation

from .handover import validate_record
from .offline_contracts import (
    Blocked, ClockRegistration, NativeContext, _epoch, _id, _number, _state_identity, _state_record,
)

EXTENSION = 'rm27.g0.px4_native'


def native_clock_registration(vehicle, decision, registration_id):
    """Bind one original TIMESYNC proof to the existing affine G0 clock.

    Only floating-point serialization roundoff enlarges the single-sample validity
    interval/uncertainty. Source nanoseconds and the exact proof remain unchanged.
    The caller must still enforce its freshness policy and receiver registration.
    """
    from runtime_contracts import SynchronizedTimestamp, Timestamp, VehicleState, timestamp_age

    if (type(vehicle) is not VehicleState or type(decision) is not Timestamp
            or type(vehicle.stamp) is not SynchronizedTimestamp or vehicle.stamp.mapping is None
            or decision.clock_domain != 'linux_monotonic'):
        raise Blocked('typed native PX4 state, host decision and original clock proof required')
    stamp, proof = vehicle.stamp, vehicle.stamp.mapping
    _, minimum, maximum, error = timestamp_age(stamp, decision)
    if error:
        raise Blocked(error)
    native_s, now_s = stamp.timestamp_ns / 1e9, decision.timestamp_ns / 1e9
    offset_s = (proof.h0_ns + proof.h2_ns - 2 * proof.fc_ns) / 2e9
    mapped_s = native_s + offset_s
    roundtrip_s = mapped_s - offset_s
    age_s = now_s - mapped_s
    # Enclose the original age bounds even after G0's float add/subtract. This
    # is representation error only, never a new clock-drift or freshness policy.
    roundoff_s = math.ulp(now_s) + math.ulp(mapped_s)
    uncertainty_s = math.nextafter(max(age_s - minimum, maximum - age_s) + roundoff_s, math.inf)
    return ClockRegistration(_id(registration_id), stamp.clock_epoch, decision.clock_epoch,
        vehicle.source.epoch,
        (math.nextafter(min(native_s, roundtrip_s), -math.inf),
         math.nextafter(max(native_s, roundtrip_s), math.inf)),
        1., offset_s, uncertainty_s)


def adapt_px4_state(vehicle, decision, context, *, frame, clock, expected_identity,
                    observed_identity, current_epoch, max_age_s, expected_source_id, body_origin):
    """Return an EstimatedState; the caller supplies ancestry and G0 admission.

    ``context`` is the existing NativeContext. Its frame names the receiver's local
    consumer world; its clock is the original PX4 clock epoch. ``frame`` maps that
    world/body into this PX4 local NED/FRD registration, with explicit COM origin.
    ``clock`` must enclose the original immutable TIMESYNC proof at this decision.
    Unknown covariance and actuator state are not filled by commands or predictions.
    """
    from runtime_adapters import _unit_quaternion
    from runtime_contracts import Status, contract_to_dict, timestamp_age

    required_clock = native_clock_registration(vehicle, decision, clock.registration_id)
    _state_identity(expected_identity, observed_identity)
    if (_epoch(context.epoch) != _epoch(current_epoch) or context.epoch != vehicle.source.epoch
            or clock.epoch != context.epoch or frame.epoch != context.epoch
            or context.sequence != vehicle.source.sequence
            or vehicle.source.id != _id(expected_source_id) or vehicle.source.kind != 'estimator'
            or context.input_kind != 'ESTIMATED'):
        raise Blocked('native PX4 source, sequence or epoch differs from receiver context')
    if (vehicle.validity is not Status.VALID or vehicle.reason is not None
            or vehicle.frame != 'local_ned' or vehicle.angular_velocity_frame != 'body_frd'
            or vehicle.angular_velocity_rad_s is None):
        raise Blocked('valid native PX4 NED/body-FRD kinematics required')
    if body_origin != 'COM' or frame.body_origin != body_origin:
        raise Blocked('explicit registered PX4/consumer COM origin required')
    if (context.clock_id != required_clock.source_id or clock.source_id != context.clock_id
            or clock.destination_id != required_clock.destination_id
            or clock.scale != required_clock.scale or clock.offset_s != required_clock.offset_s
            or _number(clock.uncertainty_s) < required_clock.uncertainty_s):
        raise Blocked('receiver clock does not enclose the original native proof')
    age, minimum, maximum, error = timestamp_age(vehicle.stamp, decision)
    if error or not 0 < _number(max_age_s) or maximum > max_age_s:
        raise Blocked(error or 'native PX4 state expired')
    native_s = vehicle.stamp.timestamp_ns / 1e9
    world, shift, body = frame.transforms(native_s, source_id=context.frame_id,
        clock_id=context.clock_id, epoch=context.epoch)
    try:
        q = _unit_quaternion(vehicle.orientation_wxyz)
    except ValueError as exc:
        raise Blocked('invalid native PX4 quaternion') from exc
    rotation = Rotation.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
    values = {
        'position_W_m': world.T @ (np.asarray(vehicle.position_m) - shift),
        'velocity_W_m_s': world.T @ np.asarray(vehicle.linear_velocity_m_s),
        'q_WB_wxyz': world.T @ rotation @ body,
        'body_rates_B_rad_s': body.T @ np.asarray(vehicle.angular_velocity_rad_s),
    }
    state = _state_record(context, source=expected_source_id, lineage_kind='ESTIMATED',
        stamp=native_s, values=values,
        measurements={name: (native_s, max_age_s) for name in values},
        frame=frame, clock=clock, now_s=decision.timestamp_ns / 1e9,
        max_age_s=max_age_s, identity=observed_identity)
    for validity in state['validity'].values():
        validity['initialized'] = True  # Explicit native valid state; no accuracy claim.
    state['uncertainty'] = None
    state['metadata']['availability']['uncertainty'] = {
        'status': 'UNKNOWN', 'reason': 'No qualified full-state covariance; original native fields retained'}
    state['metadata']['extensions'] = {EXTENSION: {'version': '1', 'data': {
        'scope': 'PASSIVE_NATIVE_KINEMATICS_ONLY',
        'original_vehicle': contract_to_dict(vehicle), 'decision': contract_to_dict(decision),
        'native_age_s': age, 'native_age_bounds_s': [minimum, maximum],
        'clock_registration': contract_to_dict(clock),
        'clock_interval_semantics': 'SINGLE_SAMPLE_WITH_FLOAT_ROUNDTRIP_COVERAGE_ONLY',
        'consumer_frame_registration': contract_to_dict(frame),
        'frame_semantics': 'PX4_LOCAL_NED_TO_REGISTERED_CONSUMER_WORLD_THEN_EXISTING_SHARED_NED_ADAPTER',
        'body_origin_assumption': body_origin,
        'source_acquisition_rewritten': False,
        'control_authority': 'NOT_ESTABLISHED', 'actuator_state': 'UNKNOWN',
    }}}
    validate_record('state.schema.json#/$defs/EstimatedState', state)
    return state


def decision_prediction_evidence(state, registry, decision):
    """Recheck native evidence for a passive view of an already admitted state.

    The original affine registration covers only the acquisition sample. A host
    decision is therefore retained in its own clock, not mapped by extending that
    registration. Nominal PX4 decision time below is a derived value with bounds,
    not another native timestamp or measurement. This matches the short prediction
    used by Onboard's SavedReferenceTracker without granting its control authority.
    """
    from runtime_contracts import contract_from_dict, contract_to_dict

    try:
        extension = state['metadata']['extensions'][EXTENSION]
        if extension['version'] != '1':
            raise ValueError('unsupported native evidence version')
        evidence = extension['data']
        vehicle = contract_from_dict(evidence['original_vehicle'])
    except (KeyError, TypeError, ValueError) as exc:
        raise Blocked('original typed PX4 evidence required for decision prediction') from exc
    # Check types and the immutable proof before dereferencing native fields.
    native_clock_registration(vehicle, decision, registry.clock.registration_id)
    if evidence.get('decision') != contract_to_dict(decision):
        raise Blocked('prediction requires the original recorded host decision')
    metadata = state['metadata']
    if metadata['input_kind'] != 'ESTIMATED':
        raise Blocked('decision prediction requires the original acquired estimate')
    context = NativeContext(metadata['run_id'], metadata['record_id'], metadata['sequence'],
        registry.frame.source_id, registry.clock.source_id, metadata['reset_epoch'],
        state['epoch_provenance'], 'ESTIMATED')
    # The current Onboard reference contract caps the original informative age
    # at 90 ms. A looser receiver registration cannot extend that prediction scope.
    max_age_s = min(_number(registry.max_age_s), .09)
    original = adapt_px4_state(vehicle, decision, context, frame=registry.frame,
        clock=registry.clock, expected_identity=registry.identity,
        observed_identity=registry.identity, current_epoch=registry.epoch,
        max_age_s=max_age_s, expected_source_id=vehicle.source.id, body_origin='COM')
    for key in ('frames', 'state_time_s', 'measurement_times_s', 'position_W_m',
                'velocity_W_m_s', 'q_WB_wxyz', 'body_rates_B_rad_s'):
        if state.get(key) != original[key]:
            raise Blocked('native PX4 evidence differs from the admitted state: ' + key)
    # Recorded ancestry may add evidence, but cannot replace the adapter's proof,
    # original source, acquisition, decision or registered frame/clock semantics.
    checked = original['metadata']['extensions'][EXTENSION]['data']
    if any(evidence.get(key) != value for key, value in checked.items()):
        raise Blocked('native PX4 evidence differs from the registered adapter')
    age = checked['native_age_s']
    minimum, maximum = checked['native_age_bounds_s']
    return dict(
        source=contract_to_dict(vehicle.source),
        acquisition_stamp=contract_to_dict(vehicle.stamp),
        prediction=dict(method='CONSTANT_VELOCITY_CONSTANT_BODY_RATE', horizon_s=age,
            age_bounds_s=[minimum, maximum], decision_stamp=contract_to_dict(decision),
            decision_in_px4_clock_nominal_ns=vehicle.stamp.timestamp_ns + round(age * 1e9),
            decision_in_px4_clock_bounds_ns=[vehicle.stamp.timestamp_ns + round(value * 1e9)
                                             for value in (minimum, maximum)],
            max_observation_age_s=max_age_s, source_acquisition_rewritten=False,
            clock_mapping_extended=False, physical_prediction_error_bound='NOT_IDENTIFIED'))
