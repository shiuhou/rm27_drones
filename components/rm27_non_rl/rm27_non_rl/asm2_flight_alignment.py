"""Initial frame alignment from measurements, optionally aided by issued-command models."""
from dataclasses import dataclass
from collections.abc import Mapping

import numpy as np
from scipy.spatial.transform import Rotation

from .asm2_sensor_estimator import SensorPacket, time_ns


@dataclass(frozen=True)
class FlightAlignment:
    acquisition_s: float
    delivery_s: float
    rotation: np.ndarray
    external: SensorPacket
    residual_m_s: float
    excitation_ratio: float
    intervals: int
    force_reference: str = 'MEASURED_SYNTHETIC_IMU'
    measured_residual_m_s: float | None = None
    measured_excitation_ratio: float | None = None
    force_evidence: dict | None = None


STARTUP_GYRO_HOLD_S = .20


def startup_gyro_calibration(records, *, now_s, imu_gap_s):
    """Estimate a constant bias during the declared torque-free rest-start interval."""
    if now_s < STARTUP_GYRO_HOLD_S:
        raise ValueError('STARTUP_GYRO_HOLD_INCOMPLETE')
    samples = sorted((SensorPacket.from_mapping(r) for r in records
                      if r['kind'] == 'gyro' and 0. <= r['acquisition_s'] < STARTUP_GYRO_HOLD_S
                      and r['delivery_s'] <= now_s), key=lambda r: r.acquisition_s)
    times = np.array([0., *(r.acquisition_s for r in samples), STARTUP_GYRO_HOLD_S])
    if (not samples or np.any(np.diff(times) > imu_gap_s)
            or np.any(np.diff(times[1:-1]) <= 0.)
            or any(not r.valid or r.clipped for r in samples)):
        raise ValueError('STARTUP_GYRO_CALIBRATION_MISSING_OR_INVALID')
    weights = np.diff(times)[1:]
    bias = np.average(np.asarray([r.value for r in samples]), axis=0, weights=weights)
    result = dict(bias_rad_s=bias.tolist(), acquisition_window_s=[0., STARTUP_GYRO_HOLD_S],
                  effective_s=now_s, sample_count=len(samples),
                  assumption='DECLARED_REST_START_EQUAL_ROTOR_THRUST',
                  integrity='SYNTHETIC_UNCALIBRATED_CONFIDENCE')
    return result


def _command_model_force(history, model, now_s):
    """Reconstruct held-command motor force; never consume measured activation."""
    keys = {'mass_kg', 'motor_time_constant_s', 'hover_motor_thrust_N'}
    if not isinstance(model, Mapping) or set(model) != keys:
        raise ValueError('ALIGNMENT_ACTUATOR_MODEL_FIELDS')
    try:
        mass = float(model['mass_kg'])
        tau = np.broadcast_to(np.asarray(model['motor_time_constant_s'], dtype=float), (4,)).copy()
        activation = np.asarray(model['hover_motor_thrust_N'], dtype=float).copy()
    except (ValueError, TypeError) as exc:
        raise ValueError('ALIGNMENT_ACTUATOR_MODEL_VALUES') from exc
    if (not np.isfinite(mass) or mass <= 0. or not np.isfinite(tau).all()
            or np.any(tau <= 0.) or activation.shape != (4,)
            or not np.isfinite(activation).all() or np.any(activation < 0.)):
        raise ValueError('ALIGNMENT_ACTUATOR_MODEL_VALUES')
    now = time_ns(now_s)
    commands, previous = [], -1
    if not isinstance(history, (list, tuple)) or not history:
        raise ValueError('ALIGNMENT_COMMAND_HISTORY_EMPTY')
    for row in history:
        if not isinstance(row, Mapping) or set(row) != {'time_s', 'available_s', 'command_N'}:
            raise ValueError('ALIGNMENT_COMMAND_HISTORY_FIELDS')
        try:
            issued, available = time_ns(row['time_s']), time_ns(row['available_s'])
            command = np.asarray(row['command_N'], dtype=float)
        except (ValueError, TypeError) as exc:
            raise ValueError('ALIGNMENT_COMMAND_HISTORY_VALUES') from exc
        if (issued <= previous or issued > now or available < issued or available > now
                or command.shape != (4,) or not np.isfinite(command).all()
                or np.any(command < 0.)):
            raise ValueError('ALIGNMENT_COMMAND_HISTORY_VALUES')
        commands.append((issued/1e9, command.copy(), available/1e9))
        previous = issued
    if commands[0][0] != 0.:
        raise ValueError('ALIGNMENT_COMMAND_HISTORY_MISSING_START')
    evidence = dict(source='RECONSTRUCTED_COMMAND_MODEL_NOT_SENSOR_MEASUREMENT',
        acquisition_window_s=[commands[0][0], commands[-1][0]],
        available_by_s=max(c[2] for c in commands), evaluated_at_s=now_s,
        command_count=len(commands), mass_kg=mass, motor_time_constant_s=tau.tolist(),
        declared_initial_activation_N=activation.tolist(),
        assumptions=['COMPLETE_ISSUED_COMMAND_LOG_ZERO_ORDER_HOLD',
                     'DECLARED_INITIAL_ACTIVATION', 'FIRST_ORDER_MOTOR_MODEL',
                     'CONTACT_FREE_BODY_Z_THRUST_ONLY_NO_UNMODELED_FORCE'],
        missing_middle_history_detection='NOT_SUPPORTED_WITHOUT_SEQUENCE_LOG',
        uncertainty='MODEL_DEPENDENT_NOT_CALIBRATED_CONFIDENCE')
    index, last = 0, 0.
    def force_at(timestamp):
        nonlocal index, last, activation
        timestamp = time_ns(timestamp)/1e9
        while index+1 < len(commands) and commands[index+1][0] <= timestamp:
            next_time = commands[index+1][0]
            decay = np.exp(-(next_time-last)/tau)
            activation = decay*activation+(1.-decay)*commands[index][1]
            last, index = next_time, index+1
        decay = np.exp(-(timestamp-last)/tau)
        predicted = decay*activation+(1.-decay)*commands[index][1]
        return np.array([0., 0., float(predicted.sum()/mass)])
    return force_at, evidence


def solve_alignment(records, *, now_s, minimum_history_s=.65,
                    minimum_excitation_ratio=.001, maximum_residual_m_s=.06,
                    gyro_bias_rad_s=None, command_history=None, actuator_model=None):
    """Keep raw IMU checks when fitting reconstructed body-Z command-model force."""
    if (command_history is None) != (actuator_model is None):
        raise ValueError('ALIGNMENT_COMMAND_MODEL_REQUIRES_HISTORY_AND_MODEL')
    modeled_force, force_evidence = (None, None) if command_history is None else \
        _command_model_force(command_history, actuator_model, now_s)
    packets = [SensorPacket.from_mapping(record) for record in records
               if record['delivery_s'] <= now_s and record['kind'] != 'impact']
    if any(not packet.valid or packet.clipped for packet in packets):
        return None
    external = sorted([packet for packet in packets if packet.kind == 'external'],
                      key=lambda packet: packet.acquisition_s)
    if len(external) < 8 or external[-1].acquisition_s-external[0].acquisition_s < minimum_history_s:
        return None
    timeline = sorted(packets, key=lambda packet: (packet.acquisition_s, packet.kind))
    rotation, impulse = np.eye(3), np.zeros(3)
    model_impulse = np.zeros(3)
    model_force = None
    gyro, force = None, None
    gyro_time, force_time = None, None
    previous = timeline[0].acquisition_s
    observations = []
    model_observations = []
    for packet in timeline:
        duration = packet.acquisition_s-previous
        if duration > .01:
            return None
        if ((gyro_time is not None and packet.acquisition_s-gyro_time > .01)
                or (force_time is not None and packet.acquisition_s-force_time > .01)):
            return None
        if gyro is not None and force is not None:
            impulse += rotation @ force * duration
            if model_force is not None:
                model_impulse += rotation @ model_force * duration
            rotation = rotation @ Rotation.from_rotvec(gyro*duration).as_matrix()
        previous = packet.acquisition_s
        if packet.kind == 'gyro':
            gyro = np.asarray(packet.value)
            if gyro_bias_rad_s is not None:
                gyro = gyro - gyro_bias_rad_s
            gyro_time = packet.acquisition_s
        elif packet.kind == 'accel':
            force = np.asarray(packet.value)
            if modeled_force is not None:
                model_force = modeled_force(packet.acquisition_s)
            force_time = packet.acquisition_s
        elif packet.kind == 'external':
            observations.append((packet, impulse.copy(), rotation.copy()))
            if modeled_force is not None:
                model_observations.append(model_impulse.copy())
    local = np.asarray([observation[1] for observation in observations])
    world = np.asarray([np.asarray(observation[0].value[1])+[0., 0., 9.81*observation[0].acquisition_s]
                        for observation in observations])
    local -= local.mean(axis=0)
    world -= world.mean(axis=0)
    left, singular, right = np.linalg.svd(world.T @ local)
    excitation = singular[1]/singular[0]
    registration = left @ np.diag([1., 1., np.linalg.det(left @ right)]) @ right
    residual = float(np.sqrt(np.mean(np.sum((local @ registration.T-world)**2, axis=1))))
    if excitation < minimum_excitation_ratio or residual > maximum_residual_m_s:
        return None
    measured_excitation = float(excitation)
    measured_residual = residual
    force_reference = 'MEASURED_SYNTHETIC_IMU'
    if modeled_force is not None:
        model = np.asarray(model_observations)
        model -= model.mean(axis=0)
        left, singular, right = np.linalg.svd(world.T @ model)
        excitation = singular[1]/singular[0]
        registration = left @ np.diag([1., 1., np.linalg.det(left @ right)]) @ right
        residual = float(np.sqrt(np.mean(np.sum((model @ registration.T-world)**2, axis=1))))
        measured_residual = float(np.sqrt(np.mean(np.sum((local @ registration.T-world)**2, axis=1))))
        if (excitation < minimum_excitation_ratio or residual > maximum_residual_m_s
                or measured_residual > maximum_residual_m_s):
            return None
        force_reference = 'RECONSTRUCTED_COMMAND_MODEL_BODY_Z'
    latest, _, orientation = observations[-1]
    return FlightAlignment(latest.acquisition_s, now_s, registration @ orientation,
                           latest, residual, float(excitation), len(local),
                           force_reference, measured_residual, measured_excitation, force_evidence)
