"""Construct actual local consumer data types, without invoking policy or plant.

Admission stays in the Exchange interpreter. A constructor-only child uses each
consumer's existing environment, which need not contain the schema validator.
Its output alone is explicitly unadmitted and cannot establish conformance.
"""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import importlib.metadata
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
INTERPRETERS = {
    'rl': ROOT / 'components/rm27_RL/.venv/bin/python',
    'non_rl': Path('/home/shiuhou/venvs/mujoco/bin/python'),
}


def interpreter_for(consumer):
    """Return configured Python executable for `consumer`, allowing env override."""
    override = os.environ.get(f'RM27_{consumer.upper()}_PYTHON')
    if override:
        return Path(override)
    return INTERPRETERS[consumer]


def _type_identity(cls):
    path = Path(inspect.getfile(cls)).resolve()
    return {'type': f'{cls.__module__}.{cls.__qualname__}', 'path': str(path),
            'sha256': sha256(path.read_bytes()).hexdigest()}


def _json_values(value):
    import numpy as np
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, dict):
        return {key: _json_values(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_values(child) for child in value]
    return value


def _construct_native(payload, consumer):
    """Unadmitted constructor diagnostic; callable only after caller admission.

    This child intentionally has no dependency on schemas or Exchange admission.
    It neither claims PASS nor grants control authority for its untrusted input.
    """
    import numpy as np
    if consumer == 'rl':
        from rm27_contact_physics.model import VehicleEstimate
        native = VehicleEstimate(
            **{key: np.asarray(value, dtype=float) for key, value in payload['values'].items()},
            timestamp=payload['stamp'],
            source=payload.get('source_label', 'G0_OFFLINE_SYNTHETIC_RECONSTRUCTION'))
        native_type = _type_identity(VehicleEstimate)
        native_values = _json_values(asdict(native))
        native_status = {
            'policy_observation': {'status': 'BLOCKED', 'reason':
                'No target geometry, previous CTBR or episode horizon is fabricated'},
        }
    elif consumer == 'non_rl':
        from rm27_non_rl.asm2_estimation_integrity import Source, StateSample
        samples = []
        for row in payload['samples']:
            sample = StateSample(**{**row, 'value': np.asarray(row['value'], dtype=float),
                                    'source': Source.RECONSTRUCTED})
            samples.append(_json_values(asdict(sample)))
        native_type = _type_identity(StateSample)
        native_values = samples
        native_status = {
            'integrity_trust': {'status': 'BLOCKED', 'reason':
                'Reconstructed synthetic samples have no sensor or propagation approvals'},
            'original_sensor_fault_flags': {'status': 'UNKNOWN', 'reason':
                'Native clipped/gap defaults describe this diagnostic projection only'},
            'delivery_provenance': 'OFFLINE_CONSUMER_RECEIPT_NOT_ORIGINAL_SENSOR_DELIVERY',
        }
    else:
        raise ValueError('unknown native consumer')
    versions = {}
    for name in ('numpy', 'scipy', 'mujoco', 'rm27-contact-physics', 'rm27-contact-rl'):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            continue
    return {
        'scope': 'UNADMITTED_NATIVE_CONSTRUCTOR_ONLY', 'consumer': consumer,
        'python': sys.executable, 'versions': versions,
        'native_type': native_type, 'native_values': native_values,
        'native_capability': native_status,
    }


def project_estimated_values(snapshot, registry, *, now_s):
    """Invert the existing registered G0 adapter without granting sensor trust.

    LIVE_SIM_ESTIMATED is receiver-owned NONCONTACT_DEVELOPMENT_ONLY; the caller
    must retain the authoritative Snapshot and its untrusted provenance. This
    pure projection cannot reset an estimator, controller or plant.
    """
    import numpy as np
    from scipy.spatial.transform import Rotation
    from .handover import admit_snapshot, digest
    from .offline_contracts import Blocked
    state = admit_snapshot(snapshot, registry, now_s=now_s)
    if registry.mode not in {'SYNTHETIC_TEST', 'RECORDED_SIM_ESTIMATED', 'LIVE_SIM_ESTIMATED'} \
            or state['metadata']['input_kind'] != 'ESTIMATED':
        raise Blocked('registered simulated estimates required; runtime trust is not granted')
    clock, frame = registry.clock, registry.frame
    unmap = lambda value: (value - clock.offset_s) / clock.scale
    stamp = unmap(state['state_time_s'])
    world_rotation, shift, _ = frame.transforms(
        stamp, source_id=frame.source_id, clock_id=clock.source_id, epoch=registry.epoch)
    # FLU is the consumer convention even if the original producer used FRD.
    body_flu_frd = np.diag([1., -1., -1.])
    q = state['q_WB_wxyz']
    rotation_ned_frd = Rotation.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
    values = {
        'position': world_rotation.T @ (np.asarray(state['position_W_m']) - shift),
        'velocity': world_rotation.T @ np.asarray(state['velocity_W_m_s']),
        'rotation': world_rotation.T @ rotation_ned_frd @ body_flu_frd,
        'omega_body': body_flu_frd @ np.asarray(state['body_rates_B_rad_s']),
    }
    channels = (
        ('position', 'position', 'position_W_m', 'world'),
        ('velocity', 'velocity', 'velocity_W_m_s', 'world'),
        ('attitude', 'rotation', 'q_WB_wxyz', 'body_FLU_to_world'),
        ('body_rate', 'omega_body', 'body_rates_B_rad_s', 'body_FLU'),
    )
    samples = []
    for quantity, value_key, channel, native_frame in channels:
        acquisition = unmap(state['measurement_times_s'][channel]['time_s'])
        samples.append(dict(
            quantity=quantity, value=values[value_key], acquisition_s=acquisition,
            delivery_s=unmap(now_s), state_time_s=stamp, epoch_id=registry.epoch,
            frame=native_frame, max_age_s=registry.max_age_s / clock.scale,
            valid=True, propagated=acquisition != stamp,
        ))
    return _json_values({'values': values, 'stamp': stamp, 'samples': samples,
                         'snapshot_sha256': digest(snapshot),
                         'source_metadata': deepcopy(state['metadata'])})


def project_px4_decision_values(snapshot, registry, *, decision):
    """Return an untrusted PREDICTED view on the recorded host decision clock.

    The admitted Snapshot remains ESTIMATED at its original acquisition time.
    This separate passive view cannot be passed off as a newly admitted Snapshot
    or native sensor sample. Its consumer world/body stay registered, while all
    represented times explicitly use the host clock. Selection proves availability
    by the recorded decision; original onboard delivery remains unknown.
    """
    import numpy as np
    from scipy.spatial.transform import Rotation
    from runtime_contracts import Timestamp
    from .offline_contracts import Blocked
    from .px4_handover import decision_prediction_evidence

    if type(decision) is not Timestamp or decision.clock_domain != 'linux_monotonic':
        raise Blocked('typed original host decision required for passive PX4 prediction')
    if registry.mode not in {'SYNTHETIC_TEST', 'RECORDED_SIM_ESTIMATED'}:
        raise Blocked('passive PX4 prediction requires registered offline simulated estimates')
    now_s = decision.timestamp_ns / 1e9
    acquired = project_estimated_values(snapshot, registry, now_s=now_s)
    state = snapshot['state']['record']
    evidence = decision_prediction_evidence(state, registry, decision)
    values = {key: np.asarray(value) for key, value in acquired['values'].items()}
    age = evidence['prediction']['horizon_s']
    values['position'] = values['position'] + age * values['velocity']
    values['rotation'] = values['rotation'] @ Rotation.from_rotvec(age * values['omega_body']).as_matrix()
    channels = {}
    for quantity, field in (('position', 'position_W_m'), ('velocity', 'velocity_W_m_s'),
                            ('attitude', 'q_WB_wxyz'), ('body_rate', 'body_rates_B_rad_s')):
        channels[quantity] = dict(
            acquisition_s=state['measurement_times_s'][field]['time_s'],
            delivery_s=now_s, represented_s=now_s, epoch_id=registry.epoch,
            clock_id=registry.clock.destination_id, valid=True, propagated=True)
    return _json_values(dict(
        scope='PASSIVE_PX4_DECISION_PREDICTION_ONLY', input_kind='PREDICTED', trusted=False,
        source_admission='ESTIMATED_SNAPSHOT', values=values,
        original_estimated_values=acquired['values'], stamp=now_s,
        clock_domain='linux_monotonic', clock_id=registry.clock.destination_id,
        world_frame_id=registry.frame.source_id, body_frame='FLU', epoch_id=registry.epoch,
        source=evidence['source'], acquisition_stamp=evidence['acquisition_stamp'],
        prediction=evidence['prediction'], channels=channels,
        original_delivery_stamp=None,
        delivery_semantics='SELECTED_BY_RECORDED_DECISION_NOT_ORIGINAL_DELIVERY',
        source_metadata=acquired['source_metadata'], snapshot_sha256=acquired['snapshot_sha256'],
        covariance=None, uncertainty_status='UNKNOWN',
        control_authority='NOT_ESTABLISHED', actuator_state='UNKNOWN'))


def project_native(snapshot, registry, consumer, now_s):
    """Admit, invert reviewed registrations, then construct installed data types.

    The authoritative shared snapshot stays with the caller; its digest and
    original metadata bind this lossy native view to the unchanged evidence.
    Native worlds use the registered source world, native consumer bodies FLU.
    Runtime/predicted estimates remain blocked because these native projections
    cannot fully express their provenance. Registered recorded simulated
    estimates may construct an offline view; their immutable shared snapshot
    remains authoritative, and no native controller/policy execution is implied.
    """
    import numpy as np
    from scipy.spatial.transform import Rotation
    from .handover import admit_snapshot, digest, encode
    from .offline_contracts import Blocked
    from .validation import loads_json

    if consumer not in INTERPRETERS:
        raise Blocked('unknown native consumer')
    state = admit_snapshot(snapshot, registry, now_s=now_s)
    if registry.mode not in {'SYNTHETIC_TEST', 'RECORDED_SIM_ESTIMATED'} \
            or state['metadata']['input_kind'] != 'ESTIMATED':
        raise Blocked('native type conformance supports offline simulated estimates only; '
                      'runtime/predicted provenance is not representable by these native views')
    payload = project_estimated_values(snapshot, registry, now_s=now_s)
    payload['source_label'] = ('G0_OFFLINE_RECORDED_SIMULATION_ESTIMATE:' + state['metadata']['source']
                               if registry.mode == 'RECORDED_SIM_ESTIMATED'
                               else 'G0_OFFLINE_SYNTHETIC_RECONSTRUCTION')
    clock, frame = registry.clock, registry.frame
    python = interpreter_for(consumer)
    if not python.is_file():
        raise Blocked(f'{consumer} native interpreter unavailable: {python}')
    environment = {key: value for key, value in os.environ.items()
                   if key not in ('PYTHONPATH', 'PYTHONHOME')}
    environment.update(PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
    try:
        child = subprocess.run(
            [str(python), '-m', 'rm27_exchange.handover_consumers',
             '--construct-only', '--consumer', consumer], cwd=ROOT, env=environment,
            input=encode(payload) + '\n', text=True, capture_output=True, timeout=30, check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        reason = getattr(exc, 'stderr', None) or str(exc)
        raise Blocked(f'{consumer} native constructor unavailable: {reason}') from exc
    lines = child.stdout.splitlines()
    if len(lines) != 1:
        raise Blocked('native constructor returned invalid JSONL framing')
    result = loads_json(lines[0])
    if (result.get('scope') != 'UNADMITTED_NATIVE_CONSTRUCTOR_ONLY'
            or result.get('consumer') != consumer or 'native_type' not in result):
        raise Blocked(f'native constructor did not construct expected type: {result}')
    result.update(
        status='PASS', scope=('RECORDED_SIMULATION_OFFLINE_NATIVE_TYPE_CONSTRUCTION_ONLY'
                              if registry.mode == 'RECORDED_SIM_ESTIMATED'
                              else 'SYNTHETIC_OFFLINE_NATIVE_TYPE_CONSTRUCTION_ONLY'),
        native_frame={'world_id': frame.source_id, 'body': 'FLU', 'origin': 'COM',
                      'clock_id': clock.source_id},
        snapshot_sha256=digest(snapshot), source_metadata=deepcopy(state['metadata']),
        unrepresented_fields={key: 'PRESERVED_IN_SHARED_SNAPSHOT' for key in
                              ('actuator_state', 'control_history', 'uncertainty', 'target_geometry')},
    )
    result['native_capability']['runtime_control'] = {
        'status': 'BLOCKED', 'reason': 'Offline native data view only; no policy/controller was executed',
    }
    if registry.mode == 'RECORDED_SIM_ESTIMATED':
        result['provenance_registration'] = deepcopy(registry.recorded_simulation['registration'])
    return result


def main():
    """JSONL entry; unadmitted constructor mode never returns conformance PASS."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--consumer', choices=('rl', 'non_rl'), required=True)
    parser.add_argument('--construct-only', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    for line in sys.stdin:
        try:
            if args.construct_only:
                result = _construct_native(json.loads(line), args.consumer)
            else:
                from .handover import HandoverRegistry
                from .validation import loads_json
                message = loads_json(line)
                result = project_native(message['snapshot'], HandoverRegistry.from_dict(message['registry']),
                                        args.consumer, message['now_s'])
        except (ValueError, KeyError, TypeError, ImportError) as exc:
            result = {'status': 'BLOCKED', 'reason': str(exc), 'consumer': args.consumer}
        print(json.dumps(result, sort_keys=True, separators=(',', ':'), allow_nan=False), flush=True)


if __name__ == '__main__':
    main()
