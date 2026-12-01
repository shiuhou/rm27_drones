"""N1-A: G0-gated continuous Non-RL navigation and non-contact braking.

The gate receives estimates, references and issued command history only. The
bounded runner below owns the plant, sensor generation and offline evaluation.
No new estimator, trajectory generator, tracker or shared contract is defined.
"""
from copy import deepcopy
from dataclasses import asdict
import gzip
import json
from pathlib import Path
import time

import numpy as np
from scipy.spatial.transform import Rotation

from .handover import (Blocked, FRAMES, HandoverProtocol, HandoverRegistry,
                       LIVE_SIM_EXTENSION, LIVE_SIM_SCOPE, admit_snapshot,
                       build_snapshot, digest, encode, validate_record)
from .offline_contracts import NativeContext, _state_record, verify_local_asm2

ROOT = Path(__file__).resolve().parents[1]
NONRL = ROOT / 'components/rm27_non_rl'
RUNS = NONRL / '.agents/runs/n1_a_continuous'
BASELINE = NONRL / 'artifacts/asm2_handover/dev04_enclosure'
CONFIG_SOURCE = NONRL / 'artifacts/asm2_handover/green_guidance_01/no_contact.json'
CHANNELS = {
    'position': ('position_W_m', 'position_m', 'local_navigation'),
    'velocity': ('velocity_W_m_s', 'velocity_m_s', 'local_navigation'),
    'attitude': ('q_WB_wxyz', 'rotation_body_to_local', 'body_FLU_to_local_navigation'),
    'body_rate': ('body_rates_B_rad_s', 'angular_velocity_body_rad_s', 'body_FLU'),
}


def file_hash(path):
    from hashlib import sha256
    return sha256(Path(path).read_bytes()).hexdigest()


def identity(path, name=None):
    return dict(id=name or str(Path(path).relative_to(ROOT)), version='n1-a-1', sha256=file_hash(path))


def seconds(value):
    if type(value) not in (int, float) or not np.isfinite(value):
        raise Blocked('missing/nonfinite acquisition or state time')
    return round(value * 1e9) / 1e9


def reference_content(ref):
    from rm27_non_rl.asm2_integrated import reference_record
    return reference_record(ref, include_history=True)


def make_registry(config, run_id, *, scene_sha256):
    """Receiver registers the same scene-local axes used by admitted G0 data.

    Local NED is a declared simulation frame, not geographical North. Clock
    registration uses this runner's native clock, not a guessed recording clock.
    """
    recorded = json.loads((ROOT / 'tests/contracts/fixtures/handover_navigation_estimated.json').read_text())
    registration = deepcopy(recorded['registration'])
    for kind in ('frame', 'clock'):
        registration[kind].update(registration_id=f'n1-a-{kind}-map', epoch=0,
                                  source_valid_s=[0., config['episode_limit_s'] + .005])
    registration.update(epoch=0, mode='LIVE_SIM_ESTIMATED', max_age_s=config['max_observation_age_s'],
                        identity=dict(verify_local_asm2(ROOT), config_hash=digest(config)))
    registration.pop('recorded_simulation', None)
    estimator = NONRL / 'rm27_non_rl/asm2_sensor_estimator.py'
    sensors = ROOT / 'components/rm27_sim/rm27_sim/experiments/asm2_sensor_recording.py'
    sensor_config = ROOT / 'components/rm27_sim/configs/asm2_recovery_validation.json'
    registration['live_simulation'] = dict(
        registration=dict(id='n1-a-noncontact-receiver', version='1', sha256=digest(config)),
        source_run_id=run_id, trajectory_family_id='n1-a-common-prefix-development',
        source_artifact=identity(__file__), roles=dict(
            estimator=dict(source='N1_M3_ESTIMATOR', identity=identity(estimator)),
            sensor_generation=dict(source='TRUTH_GENERATED_SYNTHETIC', identity=identity(sensors)),
            truth=dict(source='MUJOCO_ORACLE', identity=dict(id='n1-a-native-scene',
                                                            version='1', sha256=scene_sha256))),
        runtime_inputs=[dict(role='sensor_generation', artifact=identity(sensor_config))],
        scope=LIVE_SIM_SCOPE, trusted=False)
    return HandoverRegistry.from_dict(registration)


class NonRLHandoverGate:
    """Actual reference dispatcher; never receives a plant or simulator truth.

    G0 validates an immutable boundary once at dispatch. Execution afterwards
    checks current sensor validity, epoch, source, reference identity and lease
    each tick; it does not refresh the old boundary's measurement timestamps.
    """
    def __init__(self, registry, config, *, mode='accept'):
        if mode not in ('accept', 'abort') or registry.mode != 'LIVE_SIM_ESTIMATED':
            raise ValueError('N1-A requires an explicit non-contact simulation registration')
        self.registry, self.config, self.mode = registry, config, mode
        self.events, self.commands, self.envelopes = [], [], []
        self.command_prefix_sha256 = digest({'initial':'DECLARED_NATIVE_HOVER_ONCE_AT_T0'})
        self.protocol = None
        self.prepared = None
        self.active_reference = None
        self.current_native = None
        self.last_state_time = -1.
        self.epoch = registry.epoch
        self.initial = self.lease('n1-navigation', 'navigation', 0, 'REFERENCE_TRAJECTORY')
        self.allocator = self.lease('rm27_sim', 'allocator', 0, 'MOTOR_ALLOCATION')
        self.model_activation = None

    def lease(self, owner, name, generation, layer):
        return dict(vehicle_id='ASM2', owner_id=owner, lease_id=f'n1-a-{name}', generation=generation,
                    allowed_layer=layer, phase=LIVE_SIM_SCOPE,
                    lease_expires_at_s=self.config['episode_limit_s'] + .005, handoff_state='ACTIVE')

    def metadata(self, source, record_id, sequence, contract='rm27.control'):
        r, p = self.registry, self.registry.live_simulation
        return dict(contract_id=contract, contract_version='0.1.0-draft', run_id=p['source_run_id'],
                    record_id=record_id, source=source, sequence=sequence, input_kind='ESTIMATED',
                    lineage=self.lineage(), clock_id=r.clock.destination_id, frame_id=r.frame.destination_id,
                    reset_epoch=r.epoch, availability={}, model=r.identity['model'],
                    geometry=r.identity['geometry'], config_hash=r.identity['config_hash'])

    def lineage(self):
        r, roles = self.registry, self.registry.live_simulation['roles']
        return [dict(input_kind='ESTIMATED', source=roles['estimator']['source'], transform=t)
                for t in (r.frame.registration_id, r.clock.registration_id)] + [
                    dict(input_kind='SYNTHETIC', source=roles['sensor_generation']['source'])]

    def timing(self, now, apply, expires, source_time):
        return dict(generated_time_s=now, apply_time_s=apply, valid_from_s=now,
                    expires_at_s=expires, source_state_time_s=source_time, measurement_age_s=apply-source_time,
                    sample_period_s=self.config['control_dt_s'], hold_policy=dict(
                        method='ZERO_ORDER_HOLD', late_sample_behavior='REJECT_IF_EXPIRED',
                        missing_sample_behavior='REJECT_NO_UNDECLARED_FALLBACK'))

    def record_command(self, now, action, motors, tracker, *, limited=False):
        """Record commands actually issued, not hidden physical motor activation."""
        from rm27_contact_physics import teacher_interface
        now = seconds(now)
        dt = self.config['control_dt_s']
        motors = np.asarray(motors,dtype=float)
        if motors.shape != (4,) or not np.isfinite(motors).all() or np.any(motors<0.) or np.any(motors>tracker.maximum):
            raise Blocked('invalid issued motor command')
        if self.commands and now != seconds(self.commands[-1]['time_s'] + dt):
            raise Blocked('command-history gap')
        if self.model_activation is None:
            if now != 0.:
                raise Blocked('missing declared hover-initial command prefix')
            self.model_activation = np.full(4, tracker.mass * 9.81 / 4.)
        self.model_activation = (tracker.activation_decay * self.model_activation
                                 + (1. - tracker.activation_decay) * motors)
        if not np.allclose(self.model_activation, tracker.expected_activation, atol=1e-12, rtol=0):
            raise Blocked('command-derived motor history diverged or tracker reset')
        mapping = identity(teacher_interface.__file__, 'native-force-target-mapping')
        record = dict(record_type='AppliedActuatorCommand',
            metadata=self.metadata('rm27_sim', f'applied:{len(self.commands)}', len(self.commands)),
            frames=FRAMES, authority=self.allocator,
            timing=self.timing(now, now, seconds(now+dt), now), source_state_id=f'estimate:{now:.9f}',
            target_id=None, command_id=f'motor-command:{len(self.commands)}',
            allocation_profile=dict(path='SIMULATION', owner='rm27_sim', allocator=mapping,
                                    inner_loop=mapping, config_hash=self.registry.identity['config_hash']),
            rotor_ids=[f'motor_{i}' for i in range(4)],
            motor_command_applied=dict(kind='FORCE_TARGET_N', units='N', mapping=mapping,
                                       values=np.asarray(motors).tolist()),
            limits=dict(profile=identity(NONRL/'rm27_non_rl/asm2_contact_control.py'), unit='N',
                        lower=[0.]*4, upper=[float(tracker.maximum)]*4),
            saturation=dict(clipped_rotor_ids=[] if not limited else [f'motor_{i}' for i in range(4)],
                            rate_limited_rotor_ids=[], allocation_infeasible=False))
        self.commands.append(dict(time_s=now, ctbr=[*action.body_rates_flu_rad_s.tolist(),
                                                   float(action.collective_force_N)],
                                  record=record))
        self.command_prefix_sha256 = digest(dict(previous=self.command_prefix_sha256,
                                                  issued=self.commands[-1]))

    def check_estimate(self, estimate, now):
        now = seconds(now)
        r, p = self.registry, self.registry.live_simulation
        if (estimate.get('source') != p['roles']['sensor_generation']['source']
                or estimate.get('alignment') != 'IMU_EXTERNAL_VELOCITY_FLIGHT_ALIGNMENT'
                or estimate.get('world_alignment_observed') is not True or estimate.get('faults') not in ([], ())):
            raise Blocked('unregistered/unavailable sensor-only world estimate')
        if estimate.get('generation') != r.epoch or estimate.get('epoch_id') != r.epoch:
            raise Blocked('estimator epoch changed')
        if any(seconds(estimate.get(t)) != now for t in ('time_s', 'timestamp_s', 'state_time_s')):
            raise Blocked('estimate state clock mismatch')
        r.clock.map(now, source_id=r.clock.source_id, epoch=r.epoch)
        r.frame.transforms(now, source_id=r.frame.source_id, clock_id=r.clock.source_id, epoch=r.epoch)
        for name, (_, field, frame) in CHANNELS.items():
            c = estimate['channels'][name]
            acquired, delivered, represented = (seconds(c.get(t)) for t in
                                                 ('acquisition_s', 'delivery_s', 'represented_s'))
            if (c.get('valid') is not True or c.get('trusted') is not False or c.get('reasons') not in ([], ())
                    or c.get('epoch_id') != r.epoch or c.get('measurement_epoch_id') != r.epoch
                    or c.get('frame') != frame or c.get('source') != p['roles']['sensor_generation']['source']
                    or not 0 <= acquired <= delivered <= now or represented != now
                    or now-acquired > min(r.max_age_s, .05 if name in ('position', 'velocity') else .01)):
                raise Blocked(f'invalid/stale {name} source/frame/clock/epoch/validity')
            if not np.isfinite(np.asarray(estimate[field])).all():
                raise Blocked('nonfinite estimated state')

    def snapshot(self, estimate, tracker):
        now = seconds(estimate['time_s'])
        self.check_estimate(estimate, now)
        r, profile = self.registry, self.registry.live_simulation
        seq = len(self.commands)
        context = NativeContext(profile['source_run_id'], f'estimate:{now:.9f}', seq,
                                r.frame.source_id, r.clock.source_id, r.epoch,
                                'Continuous M3 sensor estimator generation', 'ESTIMATED')
        state = _state_record(context, source=profile['roles']['estimator']['source'], lineage_kind='ESTIMATED',
            stamp=now, values={field:estimate[native] for field, native, _ in CHANNELS.values()},
            measurements={field:(seconds(estimate['channels'][name]['acquisition_s']), r.max_age_s)
                          for name, (field, _, _) in CHANNELS.items()},
            frame=r.frame, clock=r.clock, now_s=now, max_age_s=r.max_age_s, identity=r.identity)
        for v in state['validity'].values():
            v['initialized'] = True
        state['metadata']['lineage'] = self.lineage()
        state['uncertainty'] = None
        state['metadata']['availability']['uncertainty'] = dict(status='UNKNOWN', reason='No calibrated covariance')
        last = self.commands[-1]['record'] if self.commands else None
        if last is None or not np.allclose(self.model_activation, tracker.expected_activation, atol=1e-12, rtol=0):
            raise Blocked('complete command-derived actuator prefix unavailable')
        state['actuator_state'] = dict(rotor_ids=last['rotor_ids'],
            rotor_thrust_N=tracker.expected_activation.tolist(), motor_command_applied=dict(
                command_id=last['command_id'], clock_id=r.clock.destination_id,
                apply_time_s=last['timing']['apply_time_s'], rotor_ids=last['rotor_ids'],
                input=deepcopy(last['motor_command_applied'])))
        state['metadata']['availability']['actuator_state'] = dict(
            status='AVAILABLE',reason='Command-prefix motor-lag model; unmeasured and uncalibrated')
        state['metadata']['extensions'] = {LIVE_SIM_EXTENSION: dict(version='1', data=dict(
            scope=LIVE_SIM_SCOPE, trusted=False, original_estimate=json.loads(json.dumps(estimate)),
            motor_source='COMMAND_HISTORY_ONE_POLE_MODEL_NOT_MEASURED',
            initial_condition='DECLARED_NATIVE_HOVER_ONCE_AT_T0',
            command_history=dict(count=len(self.commands), prefix_sha256=self.command_prefix_sha256,
                hash_method='SHA256_CANONICAL_PREVIOUS_DIGEST_AND_ISSUED_COMMAND',
                first_apply_s=self.commands[0]['time_s'], last_apply_s=self.commands[-1]['time_s'],
                complete=True, retention='SAME_CONTINUOUS_RUNTIME_AND_HANDOVER_EVIDENCE'),
            tracker_reference_rate=tracker.reference_rate.tolist()))}
        return build_snapshot(snapshot_id=f'n1-a:{now:.9f}', source=dict(
            run_id=profile['source_run_id'], trajectory_family_id=profile['trajectory_family_id'],
            input_kind='SYNTHETIC', artifact=profile['source_artifact'], record_locator=f'control:{seq}'),
            state=dict(schema='state.schema.json#/$defs/EstimatedState', record=state), identity=r.identity,
            registration=dict(frame=r.frame.registration_id, clock=r.clock.registration_id),
            control_history=dict(availability=dict(status='AVAILABLE', reason=None),
                                 records=[dict(schema='control.schema.json#/$defs/AppliedActuatorCommand', record=last)]))

    def reference_wrapper(self, pending, snapshot, authority):
        r = self.registry
        times = [pending.reference.start, pending.reference.end, self.config['episode_limit_s']]
        world, shift, body = r.frame.transforms(pending.reference.start, source_id=r.frame.source_id,
                                                clock_id=r.clock.source_id, epoch=r.epoch)
        from rm27_non_rl.asm2_contact_control import _reference_attitude_and_rate
        knots = []
        for t in sorted(set(times)):
            p,v,a,j = pending.reference.at(t)
            rot, rate = _reference_attitude_and_rate(np.array([a]), np.array([j]))
            quat = Rotation.from_matrix(world @ rot[0] @ body.T).as_quat(scalar_first=True)
            knots.append(dict(time_s=t, position_ref_W_m=(world@p+shift).tolist(),
                velocity_ref_W_m_s=(world@v).tolist(), acceleration_ref_W_m_s2=(world@a).tolist(),
                jerk_ref_W_m_s3=(world@j).tolist(), q_ref_WB_wxyz=quat.tolist(),
                body_rate_ref_B_rad_s=(body@rot[0].T@rate[0]).tolist()))
        record = dict(record_type='ReferenceTrajectory',
            metadata=self.metadata(authority['owner_id'], f'reference:{pending.identity}', pending.identity),
            frames=FRAMES, authority=authority,
            timing=self.timing(pending.requested, pending.reference.start,
                               self.config['episode_limit_s'] + .005, snapshot['state']['record']['state_time_s']),
            source_state_id=snapshot['state']['record']['metadata']['record_id'], target_id=None,
            reference_id=f'n1-reference:{pending.identity}', parent_id=f'n1-reference:{pending.parent}',
            tracker=identity(NONRL/'rm27_non_rl/asm2_contact_control.py'), knots=knots,
            interpolation=dict(method='RM27_SEPTIC_REFERENCE_WITH_SMOOTH_PREVIOUS_BLEND', polynomial_order=7,
                boundary_derivatives='P_V_A_J', body_basis='FRD',
                authoritative_fields=['position_ref_W_m','velocity_ref_W_m_s','acceleration_ref_W_m_s2',
                                      'jerk_ref_W_m_s3'], attitude_derivation='THRUST_ALIGNMENT_NATIVE_YAW_ZERO'))
        from rm27_non_rl.reference_codec import execution_projection
        content = reference_content(pending.reference)
        record['metadata']['extensions'] = {'rm27.n1.reference':dict(version='1',
            data=execution_projection(content, record['timing']['valid_from_s'],
                                      source_reference_sha256=digest(content)))}
        return dict(schema='control.schema.json#/$defs/ReferenceTrajectory', record=record)

    def prepare(self, pending, parent, estimate, tracker, held):
        now = seconds(estimate['time_s'])
        try:
            snapshot = self.snapshot(estimate, tracker)
            if not np.array_equal(held, self.commands[-1]['record']['motor_command_applied']['values']):
                raise Blocked('held command/history mismatch')
            if self.protocol is None:
                self.protocol = HandoverProtocol(self.registry, self.initial,
                                                parent_reference_id=f'n1-reference:{pending.parent}')
            successor = self.lease('n1-noncontact-exit', f'exit:{pending.identity}', pending.identity, 'REFERENCE_TRAJECTORY')
            successor['handoff_state'] = 'PENDING'
            reference = self.reference_wrapper(pending, snapshot, successor)
            authority = dict(record_type='ControlAuthority',
                metadata=self.metadata(self.protocol.active['owner_id'], f'authority:{pending.identity}',pending.identity),
                authority=deepcopy(self.protocol.active), handoff=dict(predecessor=deepcopy(self.protocol.active),
                    successor=successor, effective_apply_time_s=pending.reference.start, acknowledged_successor=False))
            request = dict(request_id=f'n1-request:{pending.identity}', snapshot=snapshot, reference=reference,
                authority=dict(schema='control.schema.json#/$defs/ControlAuthority',record=authority),
                ack_deadline_s=seconds(pending.reference.start-self.config['control_dt_s']))
            self.protocol.request(request, now_s=now)
            self.protocol.decide(request['request_id'], 'ABORT' if self.mode == 'abort' else 'ACCEPT', now_s=now)
            if self.mode == 'accept':
                self.protocol.acknowledge(request['request_id'], snapshot, reference['record']['reference_id'],
                                          successor, now_s=now)
            else:
                # The predecessor separately owns the checked brake. A rejected
                # transfer is never relabeled an accepted successor reference.
                reference = self.reference_wrapper(pending, snapshot, deepcopy(self.initial))
                validate_record(reference['schema'], reference['record'])
            self.prepared = dict(request=request, reference=reference, snapshot=snapshot,
                wrapper_sha256=digest(reference), fingerprint=
                    reference['record']['metadata']['extensions']['rm27.n1.reference']['data']['source_reference_sha256'],
                parent=digest(reference_content(parent)))
            self.envelopes.append(deepcopy(self.prepared))
            self.events.append(dict(time_s=now,status='ACK_RESERVED' if self.mode=='accept' else 'ABORT',
                kind=pending.kind,identity=pending.identity,effective_s=pending.reference.start,
                scope=LIVE_SIM_SCOPE,trusted=False))
            return None
        except (Blocked, ValueError) as exc:
            self.events.append(dict(time_s=now,status='REJECTED',reason=str(exc)))
            return str(exc)

    def cancel(self, reason, now):
        if self.protocol is not None and self.protocol.pending is not None:
            if now < self.protocol.pending['effective']:
                self.protocol.cancel_pending(self.protocol.pending['request']['request_id'], reason, now_s=now)
            else:
                # An ACK already became effective: do not invent ownership
                # rollback. guard() refuses a dispatch without valid authority.
                self.protocol.tick(now_s=now)
        self.prepared = None
        self.events.append(dict(time_s=now,status='CANCELLED',reason=reason))

    def authorize(self, pending, parent, estimate, tracker):
        from rm27_contact_physics.model import VehicleEstimate
        from rm27_non_rl.asm2_guidance import continuous
        now = seconds(estimate['time_s'])
        self.current_native = None
        try:
            self.check_estimate(estimate, now)
            p = self.prepared
            if p is None or digest(reference_content(pending.reference)) != p['fingerprint']:
                raise Blocked('unprepared or mutated reference')
            if digest(reference_content(parent)) != p['parent'] or now != seconds(pending.reference.start):
                raise Blocked('superseded parent or late application')
            if (self.protocol.active != self.initial or now >= self.initial['lease_expires_at_s']):
                raise Blocked('predecessor authority unavailable')
            if digest(p['reference']) != p['wrapper_sha256']:
                raise Blocked('mutated/expired prepared wrapper')
            state = VehicleEstimate(np.asarray(estimate['position_m']),np.asarray(estimate['velocity_m_s']),
                np.asarray(estimate['rotation_body_to_local']),np.asarray(estimate['angular_velocity_body_rad_s']),now,
                'SENSOR_ESTIMATED_SYNTHETIC')
            if not continuous(parent,pending.reference,now,tracker,state):
                raise Blocked('reference or command discontinuity')
            wrapper = deepcopy(p['reference'])
            if self.mode == 'accept':
                self.protocol.tick(now_s=now)
                wrapper['record']['authority'] = deepcopy(self.protocol.active)
                self.protocol.validate_command(wrapper,now_s=now)
            else:
                admit_snapshot(p['snapshot'],self.registry,now_s=now)
                if self.protocol.tick(now_s=now)['authority'] != self.initial:
                    raise Blocked('predecessor exit authority unavailable')
            # Reuse the other implementation's pure G0 projection. Consume the
            # CURRENT estimate, never the old request boundary as a later state.
            from .handover_consumers import project_estimated_values
            current = self.snapshot(estimate,tracker)
            projected = project_estimated_values(current,self.registry,now_s=now)
            self.current_native = VehicleEstimate(
                **{key:np.asarray(value) for key,value in projected['values'].items()},
                timestamp=projected['stamp'],source='G0_LIVE_SIM_UNTRUSTED_SENSOR_ESTIMATE')
            self.active_reference = dict(identity=pending.identity, fingerprint=p['fingerprint'],
                                         epoch=pending.epoch, wrapper=wrapper)
            self.events.append(dict(time_s=now,status='DISPATCHED' if self.mode=='accept' else 'PREDECESSOR_SAFE_EXIT',
                identity=pending.identity, estimated_velocity_m_s=estimate['velocity_m_s'],
                snapshot_sha256=digest(p['snapshot']), current_snapshot_sha256=digest(current),
                reference_sha256=digest(wrapper),
                derivative_max_difference=float(np.max(abs(np.asarray(parent.at(now))-pending.reference.at(now))))))
            return None
        except (Blocked, ValueError) as exc:
            return str(exc)

    def guard(self, current, identity_number, estimate, now):
        self.check_estimate(estimate,now)
        if self.current_native is not None and self.current_native.timestamp != now:
            # Projection is a same-tick dispatch view, not a delayed state that
            # replaces the continuously running estimator on subsequent ticks.
            self.current_native = None
        if now < self.last_state_time:
            raise RuntimeError('runtime clock reversed')
        self.last_state_time = now
        authority = self.initial if self.protocol is None else self.protocol.tick(now_s=now)['authority']
        if authority is None or now >= authority['lease_expires_at_s']:
            raise RuntimeError('no live reference authority')
        if identity_number == 0:
            if authority['owner_id'] != self.initial['owner_id'] or now > current.end:
                raise RuntimeError('navigation authority/reference expired')
            return
        a = self.active_reference
        if (a is None or a['identity'] != identity_number or a['epoch'] != estimate['epoch_id']
                or a['fingerprint'] != digest(reference_content(current))
                or a['wrapper']['record']['authority'] != authority
                or not a['wrapper']['record']['timing']['valid_from_s'] <= now
                       < a['wrapper']['record']['timing']['expires_at_s']):
            raise RuntimeError('stale/mutated/unauthorized reference dispatch')


def experiment_config():
    config = json.loads(CONFIG_SOURCE.read_text())
    reg = json.loads((RUNS/'registration.json').read_text())
    config.update(episode_limit_s=reg['maximum_sim_s'],episode_wall_limit_s=reg['maximum_wall_s'])
    if (config['green_guidance']['allow_terminal'] or config.get('calibrate_startup_gyro',False)
            or config['maximum_speed_m_s'] != .95 or config['control_dt_s'] != .005
            or config['plan_wall_deadline_s'] != .03 or config['plan_apply_lead_s'] != .06):
        raise ValueError('frozen non-contact scope/timing changed')
    return config


def preflight(output):
    """Read an existing continuous sensor prefix; prohibit native integration."""
    from unittest.mock import patch
    from rm27_contact_physics.teacher_interface import apply_proxy
    from rm27_non_rl.asm2_integrated import FlightRuntime
    from rm27_sim.simulation.clearance import SceneClearance
    config = experiment_config()
    metadata = json.loads((ROOT/'data/shared_aircraft/v1.0.0/models/plant.json').read_text())
    mapping = json.loads((ROOT/'components/rm27_sim'/config['target_mapping']).read_text())
    registry = make_registry(config,'recorded-prefix-preflight',scene_sha256=file_hash(BASELINE/'scene.mjb'))
    gate = NonRLHandoverGate(registry,config)
    runtime = FlightRuntime(metadata,mapping,config,method='fixed',handover_gate=gate,
                            clearance=SceneClearance(BASELINE/'scene.mjb',(),()))
    source = NONRL/'artifacts/asm2_handover/moving_handover_02/sensors.jsonl.gz'
    with gzip.open(source,'rt') as stream:
        packets = list(map(json.loads,stream))
    cursor = 0
    result = dict(scope='READ_ONLY_RECORDED_PREFIX_PREFLIGHT_NOT_PHYSICS',native_steps=0,passed=False)
    try:
        with patch('mujoco.mj_step',side_effect=AssertionError('No preflight physics')):
            for tick in range(207):
                now = seconds(tick*.005)
                incoming = []
                while cursor < len(packets) and seconds(packets[cursor]['acquisition_s']) <= now:
                    incoming.append(packets[cursor]); cursor += 1
                runtime.receive(incoming)
                action,motors,diagnostic = runtime.update(now,None)
                if motors is None:
                    motors = apply_proxy(action,diagnostic['estimate']['angular_velocity_body_rad_s'],
                        runtime.tracker.inertia,runtime.tracker.inverse_mixer,
                        runtime.tracker.rate_gain,runtime.tracker.maximum)
                    runtime.tracker.expected_activation += (1.-runtime.tracker.activation_decay)*(motors-runtime.tracker.expected_activation)
                gate.record_command(now,action,motors,runtime.tracker)
        result.update(passed=any(e['status']=='DISPATCHED' for e in gate.events),phase=runtime.phase)
    except (ValueError,RuntimeError,AssertionError) as exc:
        result.update(error_type=type(exc).__name__,error=str(exc),time_s=now)
    result.update(events=gate.events,guidance=runtime.guidance.events,
        source_sha256={str(p.relative_to(ROOT)):file_hash(p) for p in
                      [Path(__file__),ROOT/'rm27_exchange/handover.py',NONRL/'rm27_non_rl/green_guidance.py',
                       NONRL/'rm27_non_rl/asm2_integrated.py',source]})
    with Path(output).open('x') as stream:
        json.dump(result,stream,indent=2)
    print(encode(result))
    return result


def run(output, *, mode):
    """Bounded native non-contact trial; all truth remains runner/offline data."""
    import mujoco
    from rm27_contact_physics.teacher_interface import apply_proxy
    from rm27_non_rl.asm2_integrated import FlightRuntime
    from rm27_non_rl.asm2_sensor_estimator import time_ns
    from rm27_non_rl.geometry import _compiled_contact_geometry
    from rm27_sim.simulation import asm2 as native
    from rm27_sim.simulation.clearance import SceneClearance
    from rm27_sim.experiments.asm2_sensor_recording import SensorRecorder, _write_lines
    config = experiment_config()
    reg = json.loads((RUNS/'registration.json').read_text())
    prechecks = [json.loads(p.read_text()) for p in RUNS.glob('preflight*.json')]
    if not any(p.get('passed') and all(file_hash(ROOT/f)==sha for f,sha in p.get('source_sha256',{}).items())
               for p in prechecks):
        raise ValueError('matching passed read-only preflight required')
    for p,sha in reg['protected_sha256'].items():
        if file_hash(ROOT/p) != sha:
            raise ValueError(f'protected source/evidence changed: {p}')
    output = Path(output)
    if output.parent.resolve() != RUNS.resolve():
        raise ValueError('new evidence must stay inside the preregistered run directory')
    if len(list(RUNS.glob('*/trial.json'))) >= reg['maximum_native_trials']:
        raise ValueError('native trial budget exhausted')
    output.mkdir(exist_ok=False)
    (output/'trial.json').write_text(encode(dict(mode=mode,seed=reg['seed'])))
    (output/'config.json').write_text(encode(config))
    begun = time.perf_counter()
    model,metadata,mapping,scene = native.load_scene(config,output,BASELINE,False)
    (output/'model.mjb').symlink_to('scene.mjb')
    plant = native.Plant(model,metadata,{})
    # A declared airborne simulation start; never supplied to the estimator.
    marker = np.asarray(mapping['marker_center_m'])
    start = marker + [-.58,0.,-.0467452605723935]
    plant.reset(start,np.zeros(3))
    scorer = native.ContactScorer(plant,mapping,metadata,config)
    geometry = _compiled_contact_geometry(plant,scorer)
    clearance = SceneClearance(output/'scene.mjb',(),())  # no permitted aircraft contact
    registry = make_registry(config,output.name,scene_sha256=scene['compiled_sha256'])
    gate = NonRLHandoverGate(registry,config,mode=mode)
    runtime = FlightRuntime(metadata,mapping,config,method='fixed',clearance=clearance,handover_gate=gate)
    (output/'registry.json').write_text(encode(asdict(registry)))
    object_ids = [id(runtime.estimator),id(runtime.tracker),id(runtime.guidance)]
    sensor_path = ROOT/'components/rm27_sim/configs/asm2_recovery_validation.json'
    sensor_config = json.loads(sensor_path.read_text())
    sensors = dict(sensor_config['sensors'],imu=json.loads((native.ROOT/sensor_config['imu_config']).read_text()))
    recorder = SensorRecorder(sensors,reg['seed'],start_s=0.,native_dt_s=model.opt.timestep,
                              held_thrust_N=metadata['mass_kg']*9.81,mass_kg=metadata['mass_kg'])
    truth = plant.state()
    recorder.observe(0,truth.position,truth.velocity,truth.rotation,truth.omega_body)
    states,phases,trace,contacts = [plant.snapshot()],['ALIGNMENT_FLIGHT'],[],[]
    splices = []
    cursor = tick = 0
    dt = config['control_dt_s']
    stride = round(dt/model.opt.timestep)
    failure = None
    limits = np.asarray(config['flight_box_relative_m']) + scorer.center
    while seconds(plant.data.time) < config['episode_limit_s']:
        now = seconds(plant.data.time)
        if time.perf_counter()-begun > config['episode_wall_limit_s']:
            failure = 'WALL_LIMIT'
            break
        runtime.receive(recorder.packets[cursor:]); cursor = len(recorder.packets)
        before = plant.snapshot()
        previous_reference = runtime.guidance.current
        previous_tracker = deepcopy(runtime.tracker)
        try:
            action,motors,diagnostic = runtime.update(now,geometry)
            if motors is None:
                motors,limited = apply_proxy(action,diagnostic['estimate']['angular_velocity_body_rad_s'],
                    plant.inertia,plant.inverse_mixer,plant.rate_gain,plant.max_motor,return_saturation=True)
                runtime.tracker.expected_activation += (1.-runtime.tracker.activation_decay)*(motors-runtime.tracker.expected_activation)
            else:
                limited = bool(np.any((motors <= 0.) | (motors >= plant.max_motor)))
            gate.record_command(now,action,motors,runtime.tracker,limited=limited)
            if not np.array_equal(before,plant.snapshot()):
                raise RuntimeError('handover modified physical integration state')
            if object_ids != [id(runtime.estimator),id(runtime.tracker),id(runtime.guidance)]:
                raise RuntimeError('estimator/controller/motor-history reset')
            splice = None
            if previous_reference is not runtime.guidance.current:
                from rm27_contact_physics.model import VehicleEstimate
                from rm27_contact_physics.teacher_interface import RateThrust
                from rm27_non_rl.green_guidance import straight_rates
                e = diagnostic['estimate']
                measured = VehicleEstimate(np.asarray(e['position_m']),np.asarray(e['velocity_m_s']),
                    np.asarray(e['rotation_body_to_local']),np.asarray(e['angular_velocity_body_rad_s']),
                    now,'OFFLINE_CONTINUITY_EVALUATION_ONLY')
                if previous_reference is None:
                    old = RateThrust(straight_rates(now),metadata['mass_kg']*9.81)
                    old_motors = apply_proxy(old,measured.omega_body,plant.inertia,plant.inverse_mixer,
                                             plant.rate_gain,plant.max_motor)
                    derivative_delta = None
                else:
                    old,old_motors,_ = previous_tracker.command(measured,previous_reference,now)
                    derivative_delta = float(np.max(abs(np.asarray(previous_reference.at(now))
                                                          -runtime.guidance.current.at(now))))
                differences = dict(body_rate_rad_s=float(np.max(abs(old.body_rates_flu_rad_s-action.body_rates_flu_rad_s))),
                    collective_N=float(abs(old.collective_force_N-action.collective_force_N)),
                    motor_N=float(np.max(abs(old_motors-motors))))
                splice = dict(time_s=now,kind=runtime.guidance.kind,reference_derivative_max_delta=derivative_delta,
                    command_delta=differences,shared_state_consumed=diagnostic.get('n1_shared_state_consumed',False),
                    passed=max(differences.values())<=1e-5 and (derivative_delta is None or derivative_delta<=1e-8))
                splices.append(splice)
        except (ValueError,RuntimeError) as exc:
            failure = str(exc)
            break
        trace.append(dict(time_s=now,phase=runtime.phase,estimate=diagnostic['estimate'],
            adopted_reference=diagnostic.get('adopted_reference'),
            reference=None if runtime.guidance.current is None else [x.tolist() for x in runtime.guidance.current.at(now)],
            ctbr=gate.commands[-1]['ctbr'],applied_motor_command_N=motors.tolist(),limited=limited,
            activation_estimate_N=gate.model_activation.tolist(),control_did_not_reset_plant=True,
            splice_audit=splice,
            truth_offline=dict(position=truth.position.tolist(),velocity=truth.velocity.tolist(),
                rotation=truth.rotation.tolist(),omega_body=truth.omega_body.tolist(),
                motor_activation_N=plant.data.act[plant.activation].tolist())))
        plant.data.ctrl[plant.motors] = motors
        recorder.held = float(motors.sum())
        for _ in range(stride):
            prior = truth
            mujoco.mj_step(model,plant.data); tick += 1
            truth = plant.state()
            if plant.data.ncon and np.any(model.geom_bodyid[plant.data.contact.geom] == plant.body):
                contacts.append(dict(time_s=float(plant.data.time),pairs=[
                    [model.geom(int(g)).name for g in c.geom] for c in plant.data.contact
                    if plant.body in model.geom_bodyid[c.geom]]))
                failure = 'NATIVE_AIRCRAFT_CONTACT'
            elif marker[0]-truth.position[0] < .22:
                failure = 'N1_NONCONTACT_STANDOFF_GUARD'
            elif (not np.isfinite(plant.data.qpos).all() or not np.isfinite(plant.data.qvel).all()
                  or np.any(truth.position < limits[0]) or np.any(truth.position > limits[1])
                  or np.linalg.norm(truth.velocity) > config['maximum_speed_m_s']
                  or np.linalg.norm(truth.omega_body) > config['maximum_rate_rad_s']
                  or truth.rotation[2,2] < np.cos(np.deg2rad(config['maximum_tilt_deg']))):
                failure = 'FLIGHT_ENVELOPE'
            elif any(w.number for w in plant.data.warning):
                failure = 'NATIVE_PHYSICS_WARNING'
            recorder.observe(tick,truth.position,truth.velocity,truth.rotation,truth.omega_body,
                             before_velocity=prior.velocity,before_rotation=prior.rotation)
            if failure:
                break
        states.append(plant.snapshot()); phases.append(failure or runtime.phase)
        if failure:
            break
    np.savez_compressed(output/'trajectory.npz',integration=states,phases=phases)
    _write_lines(output/'trace.jsonl.gz',trace)
    _write_lines(output/'sensors.jsonl.gz',recorder.packets)
    _write_lines(output/'handover.jsonl.gz',gate.envelopes)
    _write_lines(output/'commands.jsonl.gz',gate.commands)
    native.write_json(output/'events.json',dict(exchange=gate.events,guidance=runtime.guidance.events,contacts=contacts))
    sources = [Path(__file__),NONRL/'rm27_non_rl/asm2_integrated.py',NONRL/'rm27_non_rl/green_guidance.py',
               ROOT/'rm27_exchange/handover.py',sensor_path,CONFIG_SOURCE]
    native.write_json(output/'summary.json',dict(scope=LIVE_SIM_SCOPE,mode=mode,failure=failure,
        seed=reg['seed'],source_family=registry.live_simulation['trajectory_family_id'],trusted=False,
        state_resets_after_start=0,native_steps=tick,sim_s=float(plant.data.time),wall_s=time.perf_counter()-begun,
        first_contact=None if not contacts else contacts[0],native_contact_intervals_checked=tick,
        estimator_controller_objects_preserved=True,truth_used_for_commands=False,
        contact_planner_executed=False,scene_sha256=scene['compiled_sha256'],start_world_m=start.tolist(),
        splice_audit=splices,
        config_sha256=digest(config),source_sha256={str(p.relative_to(ROOT)):file_hash(p) for p in sources},
        output_sha256={p:file_hash(output/p) for p in ['trajectory.npz','trace.jsonl.gz','sensors.jsonl.gz','events.json','handover.jsonl.gz','commands.jsonl.gz']}))
    print(encode(dict(output=str(output),failure=failure,sim_s=float(plant.data.time),
                      exchange=gate.events)),flush=True)


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--mode',choices=('accept','abort'))
    p.add_argument('--preflight',action='store_true')
    a = p.parse_args()
    if a.preflight:
        preflight(a.output)
    elif a.mode is None:
        p.error('--mode required for native execution')
    else:
        run(a.output,mode=a.mode)


if __name__ == '__main__':
    main()
