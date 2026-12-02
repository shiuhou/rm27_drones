"""N1-A execution-boundary regressions using recorded synthetic sensors.

These are recorded-input behavioral checks, never counterfactual flight or safe
exit evidence. Native integration is forbidden; native trials measure deadlines
and physical braking separately. Wall-clock scheduling is held fixed here so
schema-cache startup cost cannot disguise a contract failure as a timeout.
"""
from copy import deepcopy
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
import gzip
import json
import subprocess
import sys
from unittest.mock import patch

import mujoco
import numpy as np
import pytest

from rm27_exchange.handover import (Blocked, LIVE_SIM_EXTENSION, admit_snapshot,
                                    HandoverProtocol, HandoverRegistry, digest, encode)
from rm27_exchange.non_rl_navigation import (CHANNELS, CONFIG_SOURCE, NONRL, ROOT,
                                            NonRLHandoverGate, make_registry)


RECORDING = NONRL / 'artifacts/asm2_handover/moving_handover_02'


def _read(path):
    return json.loads(path.read_text())


@contextmanager
def _without_native_integration():
    """Allow static math/model inspection while prohibiting physical updates."""
    with ExitStack() as stack:
        for name in ('mj_step', 'mj_step1', 'mj_step2', 'mj_Euler', 'mj_RungeKutta',
                     'mj_implicit', 'mj_integratePos'):
            stack.enter_context(patch.object(mujoco, name,
                side_effect=AssertionError(f'{name}: native integration forbidden')))
        yield


@pytest.fixture(autouse=True)
def no_native_integration():
    with _without_native_integration():
        yield


def _sensor_replay(mode, *, deferred_ancestry=False):
    from types import SimpleNamespace
    from rm27_contact_physics.teacher_interface import apply_proxy
    from rm27_non_rl.asm2_integrated import FlightRuntime
    from rm27_non_rl.asm2_sensor_estimator import time_ns

    config = _read(CONFIG_SOURCE)
    config.update(episode_limit_s=4.5, episode_wall_limit_s=90.)
    aircraft = ROOT / 'data/shared_aircraft/aircraft.json'
    metadata = _read(aircraft.parent / _read(aircraft)['plant_metadata'])
    mapping = _read(ROOT / 'components/rm27_sim' / config['target_mapping'])
    registry = make_registry(config, 'n1-a-recorded-input-test',
                             scene_sha256=_read(RECORDING / 'summary.json')['scene_sha256'])
    gate = NonRLHandoverGate(registry, config, mode=mode)
    # Only scene queries are stubbed. Estimation, generation, tracking, motor
    # history, original continuity checks and G0 protocol are actual code paths.
    runtime = FlightRuntime(metadata, mapping, config, method='fixed', handover_gate=gate,
                            clearance=SimpleNamespace(check=lambda *a, **kw: (True, None)))
    with gzip.open(RECORDING / 'sensors.jsonl.gz', 'rt') as stream:
        packets = sorted(map(json.loads, stream), key=lambda p: p['acquisition_s'])
    cursor = 0
    before_application = None
    rows = []
    # This replay does not execute the altered commands in the old recording's
    # plant. It proves interface/control behavior only, not physical outcomes.
    with _without_native_integration(), \
            patch('rm27_non_rl.green_guidance.time.perf_counter', return_value=0.):
        for tick in range(205):
            now = tick * config['control_dt_s']
            delivered = []
            while cursor < len(packets) and time_ns(packets[cursor]['acquisition_s']) <= time_ns(now):
                delivered.append(packets[cursor])
                cursor += 1
            runtime.receive(delivered)
            if deferred_ancestry and tick == 192:
                from dataclasses import replace
                from rm27_non_rl.minco_terminal import DeferredReference
                original = runtime.guidance.current
                header = deepcopy(original.trajectory)
                header.duration += .005
                # Same current motion, with a genuinely unused retained ancestor.
                # This changes reference representation, never state or sensors.
                runtime.guidance.current = DeferredReference(header, original.start-.005,
                    previous=deepcopy(original), aligned=original.aligned,
                    motion=original, construction_receipt={'scope':'CODEC_REGRESSION_ONLY'})
            if runtime.guidance.pending is not None and time_ns(now) == time_ns(runtime.guidance.pending.reference.start):
                before_application = deepcopy((gate, runtime.guidance.pending,
                                                 runtime.guidance.current, runtime.tracker))
            action, motors, diagnostic = runtime.update(now, None)
            if motors is None:
                motors, limited = apply_proxy(action, diagnostic['estimate']['angular_velocity_body_rad_s'],
                    runtime.tracker.inertia, runtime.tracker.inverse_mixer, runtime.tracker.rate_gain,
                    runtime.tracker.maximum, return_saturation=True)
                runtime.tracker.expected_activation += (1. - runtime.tracker.activation_decay) * (
                    motors - runtime.tracker.expected_activation)
            else:
                limited = bool(np.any((motors <= 0.) | (motors >= runtime.tracker.maximum)))
            gate.record_command(now, action, motors, runtime.tracker, limited=limited)
            rows.append(diagnostic)
    assert before_application is not None, runtime.guidance.events
    return dict(runtime=runtime, gate=gate, before=before_application, rows=rows,
                application_estimate=rows[-1]['estimate'])


@pytest.fixture(scope='module')
def accepted():
    return _sensor_replay('accept')


def test_actual_sensor_estimator_reaches_acknowledged_reference_dispatch(accepted):
    runtime, gate = accepted['runtime'], accepted['gate']
    assert runtime.phase == 'GUIDANCE_BRAKE'
    assert [e['status'] for e in gate.events] == ['ACK_RESERVED', 'DISPATCHED']
    assert gate.events[0]['time_s'] == pytest.approx(.96)
    assert gate.events[1]['time_s'] == pytest.approx(1.02)
    assert gate.protocol.active['owner_id'] == 'n1-noncontact-exit'
    assert gate.protocol.boundary == gate.envelopes[0]['snapshot']
    assert runtime.guidance.identity == 1
    assert accepted['rows'][-1]['n1_shared_state_consumed'] is True
    assert gate.current_native.timestamp == 1.02
    assert gate.current_native.source != 'MUJOCO_ORACLE'
    for native, original in (('position', 'position_m'), ('velocity', 'velocity_m_s'),
                              ('rotation', 'rotation_body_to_local'),
                              ('omega_body', 'angular_velocity_body_rad_s')):
        np.testing.assert_allclose(getattr(gate.current_native, native),
                                   accepted['application_estimate'][original], atol=1e-12, rtol=0)
    assert accepted['application_estimate']['covariance'] is None
    assert accepted['application_estimate']['world_attitude_trusted'] is False
    # The real estimator's empty reason/fault values are tuples before JSON.
    assert accepted['application_estimate']['faults'] == ()
    assert all(c['trusted'] is False for c in accepted['application_estimate']['channels'].values())


def test_snapshot_preserves_original_estimate_and_command_derived_actuators(accepted):
    gate = accepted['gate']
    envelope = gate.envelopes[0]
    snapshot = envelope['snapshot']
    state = admit_snapshot(snapshot, gate.registry, now_s=.96)
    extension = state['metadata']['extensions'][LIVE_SIM_EXTENSION]['data']
    estimate = extension['original_estimate']
    assert extension['trusted'] is False and estimate['covariance'] is None
    assert extension['motor_source'] == 'COMMAND_HISTORY_ONE_POLE_MODEL_NOT_MEASURED'
    assert extension['command_history']['count'] == 192
    assert extension['command_history']['complete'] is True
    chain = digest({'initial': 'DECLARED_NATIVE_HOVER_ONCE_AT_T0'})
    for command in gate.commands[:192]:
        chain = digest(dict(previous=chain, issued=command))
    assert extension['command_history']['prefix_sha256'] == chain
    assert extension['initial_condition'] == 'DECLARED_NATIVE_HOVER_ONCE_AT_T0'
    assert extension['command_history']['first_apply_s'] == 0.
    assert extension['command_history']['last_apply_s'] == .955
    assert state['actuator_state']['motor_command_applied']['command_id'] == 'motor-command:191'
    for channel, (_, field, _) in CHANNELS.items():
        assert field in estimate
        assert estimate['channels'][channel]['trusted'] is False
    assert 'truth_offline' not in estimate and 'motor_activation_N' not in estimate
    assert state['uncertainty'] is None
    assert state['metadata']['availability']['uncertainty']['status'] == 'UNKNOWN'
    assert state['metadata']['availability']['actuator_state']['status'] == 'AVAILABLE'


def test_recorded_g0_profile_is_not_silently_promoted_to_runtime_authority(accepted):
    recorded = _read(ROOT / 'tests/contracts/fixtures/handover_navigation_estimated.json')
    registry = HandoverRegistry.from_dict(recorded['registration'])
    with pytest.raises(ValueError, match='explicit non-contact simulation registration'):
        NonRLHandoverGate(registry, accepted['gate'].config)
    historical = _read(RECORDING / 'summary.json')
    assert historical['checks']['heading_at_transfer'] == 'FAIL'
    assert historical['transfer']['yaw_error_offline']['yaw_deg'] == pytest.approx(3.4703386586216918)
    assert accepted['gate'].registry.live_simulation['trusted'] is False


@pytest.mark.parametrize('fault', ['family', 'frame', 'clock', 'epoch', 'truth', 'trust'])
def test_snapshot_boundary_rejects_unregistered_sources_and_registration_changes(accepted, fault):
    snapshot = deepcopy(accepted['gate'].envelopes[0]['snapshot'])
    if fault == 'family':
        snapshot['source']['trajectory_family_id'] = 'unregistered-independent-family'
    elif fault == 'frame':
        snapshot['registration']['frame'] = 'unregistered-frame'
    elif fault == 'clock':
        snapshot['state']['record']['metadata']['clock_id'] = 'unregistered-clock'
    elif fault == 'epoch':
        snapshot['state']['record']['metadata']['reset_epoch'] += 1
    elif fault == 'truth':
        snapshot['source']['input_kind'] = 'GROUND_TRUTH'
    else:
        snapshot['state']['record']['metadata']['extensions'][LIVE_SIM_EXTENSION]['data']['trusted'] = True
    with pytest.raises(ValueError):
        admit_snapshot(snapshot, accepted['gate'].registry, now_s=.96)


@pytest.mark.parametrize('fault', ['source', 'frame', 'clock', 'epoch', 'stale', 'validity', 'trust'])
def test_live_estimate_source_frame_clock_epoch_staleness_and_trust_reject(accepted, fault):
    gate = deepcopy(accepted['before'][0])
    estimate = deepcopy(accepted['application_estimate'])
    if fault == 'source':
        estimate['source'] = 'MUJOCO_ORACLE'
    elif fault == 'frame':
        estimate['channels']['velocity']['frame'] = 'body_FLU'
    elif fault == 'clock':
        estimate['channels']['velocity']['delivery_s'] = 1.025
    elif fault == 'epoch':
        estimate['generation'] += 1
    elif fault == 'stale':
        estimate['channels']['velocity']['acquisition_s'] = .96
    elif fault == 'validity':
        estimate['channels']['velocity']['valid'] = False
    else:
        estimate['channels']['attitude']['trusted'] = True
    with pytest.raises(Blocked):
        gate.check_estimate(estimate, 1.02)


def test_missing_motor_prefix_and_tracker_reset_cannot_become_a_snapshot(accepted):
    gate, _, _, tracker = deepcopy(accepted['before'])
    estimate = deepcopy(accepted['application_estimate'])
    tracker.expected_activation += .001
    with pytest.raises(Blocked, match='command-derived actuator prefix'):
        gate.snapshot(estimate, tracker)
    gate.commands.clear()
    with pytest.raises(Blocked, match='command-derived actuator prefix'):
        gate.snapshot(estimate, tracker)


@pytest.mark.parametrize('fault', ['motion', 'parent', 'late', 'authority', 'expired'])
def test_invalid_at_effective_reference_is_never_dispatched(accepted, fault):
    gate, pending, parent, tracker = deepcopy(accepted['before'])
    estimate = deepcopy(accepted['application_estimate'])
    if fault == 'motion':
        pending.reference.trajectory.c[0, 0] += .01
    elif fault == 'parent':
        parent.trajectory.c[0, 0] += .01
    elif fault == 'late':
        pending.reference = deepcopy(pending.reference)
        from dataclasses import replace
        pending.reference = replace(pending.reference, start=1.015)
    elif fault == 'authority':
        gate.protocol.active = None
    else:
        gate.prepared['reference']['record']['timing']['expires_at_s'] = 1.015
    reason = gate.authorize(pending, parent, estimate, tracker)
    assert reason is not None
    assert gate.active_reference is None
    assert not any(e['status'] == 'DISPATCHED' for e in gate.events)
    # A previously ACKed lease may already become effective at this time.
    # Rejected dispatch does not authorize rolling it back or flying with the
    # old owner's commands; physical tests classify such a stop as failure.


def test_pre_effective_cancellation_retains_predecessor_without_a_boundary(accepted):
    gate = deepcopy(accepted['before'][0])
    gate.cancel('planning deadline exceeded', 1.015)
    assert gate.prepared is None and gate.active_reference is None
    assert gate.protocol.tick(now_s=1.02)['authority'] == gate.initial
    assert gate.protocol.boundary is None


def _pending_application(accepted):
    from rm27_contact_physics.model import TargetState, VehicleEstimate
    from rm27_non_rl.asm2_contact_control import Observation
    gate, pending, parent, tracker = deepcopy(accepted['before'])
    guidance = deepcopy(accepted['runtime'].guidance)
    guidance.current, guidance.pending, guidance.handover_gate = parent, pending, gate
    guidance.identity, guidance.kind, guidance.terminal = pending.parent, 'MOVING', False
    guidance.events = guidance.events[:-1]
    estimate = deepcopy(accepted['application_estimate'])
    state = VehicleEstimate(np.asarray(estimate['position_m']), np.asarray(estimate['velocity_m_s']),
        np.asarray(estimate['rotation_body_to_local']), np.asarray(estimate['angular_velocity_body_rad_s']),
        estimate['time_s'], 'SENSOR_ESTIMATED_SYNTHETIC')
    runtime = accepted['runtime']
    target = TargetState(runtime.center, runtime.normal, np.zeros((3, 3)), estimate['time_s'],
                         source='REGISTERED_STATIC_MAP')
    return guidance, Observation(state, target), estimate, tracker


def test_missing_ack_actually_reaches_timeout_before_application(accepted):
    guidance, observation, estimate, tracker = _pending_application(accepted)
    gate, parent, candidate = guidance.handover_gate, guidance.current, guidance.pending
    request = deepcopy(gate.prepared['request'])
    # Replay the actual request and decision, but omit its ACK message. This is
    # transport loss injection, not altering the production authority protocol.
    protocol = HandoverProtocol(gate.registry, gate.initial,
                                parent_reference_id=request['reference']['record']['parent_id'])
    assert protocol.request(request, now_s=.96)['status'] == 'REQUEST'
    assert protocol.decide(request['request_id'], 'ACCEPT', now_s=.96)['status'] == 'ACCEPT'
    assert protocol.pending['acked'] is False
    gate.protocol = protocol
    at_deadline = protocol.tick(now_s=request['ack_deadline_s'])
    assert at_deadline == dict(status='TIMEOUT', authority=gate.initial)
    assert protocol.pending is None and protocol.boundary is None
    activation, rate = tracker.expected_activation.copy(), tracker.reference_rate.copy()
    with patch('rm27_non_rl.green_guidance.time.perf_counter', return_value=0.):
        returned, phase = guidance.update(observation, estimate, tracker, None)
    assert returned is parent and phase == 'GUIDANCE_MOVING'
    assert guidance.pending is None and guidance.identity == candidate.parent
    assert guidance.events[-1]['status'] == 'REJECTED'
    assert 'acknowledged' in guidance.events[-1]['reason']
    assert gate.active_reference is None and gate.current_native is None
    assert protocol.active == gate.initial and protocol.boundary is None
    assert gate.events[-1]['status'] == 'CANCELLED'
    np.testing.assert_array_equal(tracker.expected_activation, activation)
    np.testing.assert_array_equal(tracker.reference_rate, rate)
    # A checked hold/exit has not been executed: no Safe Exit claim is made.


def test_expired_pending_plan_reaches_runtime_expiry_gate_and_never_dispatches(accepted):
    guidance, observation, estimate, tracker = _pending_application(accepted)
    gate, pending, parent = guidance.handover_gate, guidance.pending, guidance.current
    pending.expires = observation.vehicle.timestamp - guidance.config['control_dt_s']
    before = tracker.expected_activation.copy()
    # At the registered effective time the earlier ACK still transfers its
    # lease. The expired dispatcher must stop; it cannot restore old ownership.
    with patch('rm27_non_rl.green_guidance.time.perf_counter', return_value=0.):
        with pytest.raises(RuntimeError, match='navigation authority/reference expired'):
            guidance.update(observation, estimate, tracker, None)
    assert guidance.events[-1]['reason'] == 'REFERENCE_EXPIRED'
    assert guidance.events[-1]['status'] == 'REJECTED'
    assert guidance.current is parent and guidance.identity == pending.parent
    assert guidance.pending is None and gate.active_reference is None
    assert gate.protocol.active['owner_id'] == 'n1-noncontact-exit'
    assert gate.protocol.boundary is not None
    assert gate.prepared is None
    np.testing.assert_array_equal(tracker.expected_activation, before)


def test_invalid_estimate_reaches_guidance_gate_before_any_application(accepted):
    guidance, observation, estimate, tracker = _pending_application(accepted)
    gate, pending, parent = guidance.handover_gate, guidance.pending, guidance.current
    estimate['channels']['velocity'].update(valid=False, reasons=('EXTERNAL_MEASUREMENT_STALE',))
    before = tracker.expected_activation.copy()
    with pytest.raises(RuntimeError, match='GUIDANCE_ESTIMATE_UNAVAILABLE'):
        guidance.update(observation, estimate, tracker, None)
    assert guidance.pending is pending and guidance.current is parent
    assert guidance.identity == pending.parent and gate.active_reference is None
    assert not any(event['status'] == 'DISPATCHED' for event in gate.events)
    assert gate.protocol.active == gate.initial
    np.testing.assert_array_equal(tracker.expected_activation, before)
    # The caller must stop on this exception. The test does not refresh missing
    # measurements, send a brake command, or interpret the stop as Safe Exit.


def test_reference_knots_express_angular_rate_in_registered_body_frame(accepted):
    from rm27_non_rl.asm2_contact_control import _reference_attitude_and_rate
    gate, pending, _, _ = accepted['before']
    wrapper = gate.prepared['reference']['record']
    _, _, body = gate.registry.frame.transforms(pending.reference.start,
        source_id=gate.registry.frame.source_id, clock_id=gate.registry.clock.source_id,
        epoch=gate.registry.epoch)
    for knot in wrapper['knots']:
        _, _, acceleration, jerk = pending.reference.at(knot['time_s'])
        rotation, omega_world = _reference_attitude_and_rate(np.array([acceleration]), np.array([jerk]))
        np.testing.assert_allclose(knot['body_rate_ref_B_rad_s'],
                                   body @ rotation[0].T @ omega_world[0], atol=1e-12, rtol=0)


@pytest.mark.parametrize('fault', ['mutation', 'lease', 'reference_expiry'])
def test_active_dispatch_rechecks_immutable_reference_authority_and_expiry(accepted, fault):
    gate = deepcopy(accepted['gate'])
    current = deepcopy(accepted['runtime'].guidance.current)
    estimate = deepcopy(accepted['application_estimate'])
    if fault == 'mutation':
        current.trajectory.c[0, 0] += .001
    elif fault == 'lease':
        gate.protocol.active['lease_expires_at_s'] = 1.015
    else:
        gate.active_reference['wrapper']['record']['timing']['expires_at_s'] = 1.02
    with pytest.raises(RuntimeError):
        gate.guard(current, accepted['runtime'].guidance.identity, estimate, 1.02)


@pytest.fixture(scope='module')
def projected_ancestry():
    return _sensor_replay('accept', deferred_ancestry=True)


def test_projection_binds_full_live_reference_and_preserves_execution(projected_ancestry):
    from rm27_exchange.non_rl_navigation import reference_content
    from rm27_non_rl.reference_codec import reference_from_record
    gate, pending, _, tracker = projected_ancestry['before']
    data = gate.prepared['reference']['record']['metadata']['extensions']['rm27.n1.reference']['data']
    assert data['valid_from_s'] == pending.requested == .96
    assert data['source_reference_sha256'] == gate.prepared['fingerprint']
    assert gate.prepared['fingerprint'] == digest(reference_content(pending.reference))
    restored = reference_from_record(data)
    assert pending.reference.previous.previous is not None
    assert restored.previous.previous is None
    times = np.array([.96, 1.02, 1.025, pending.reference.end, gate.config['episode_limit_s']])
    np.testing.assert_array_equal(pending.reference.samples(times), restored.samples(times))
    # Same state and history; command comparison is codec behavior, not flight.
    from rm27_contact_physics.model import VehicleEstimate
    estimate = projected_ancestry['application_estimate']
    state = VehicleEstimate(np.asarray(estimate['position_m']), np.asarray(estimate['velocity_m_s']),
        np.asarray(estimate['rotation_body_to_local']), np.asarray(estimate['angular_velocity_body_rad_s']),
        estimate['time_s'], 'SENSOR_ESTIMATED_SYNTHETIC')
    left, right = deepcopy(tracker), deepcopy(tracker)
    for now in (1.02, 1.025):
        a = left.command(state, pending.reference, now)
        b = right.command(state, restored, now)
        np.testing.assert_array_equal(a[1], b[1])
        np.testing.assert_array_equal(a[0].body_rates_flu_rad_s, b[0].body_rates_flu_rad_s)
        assert a[0].collective_force_N == b[0].collective_force_N and a[2] == b[2]


@pytest.mark.parametrize('stage', ['before_authorize', 'after_dispatch'])
def test_mutating_pruned_live_ancestor_still_refuses_dispatch(projected_ancestry, stage):
    estimate = deepcopy(projected_ancestry['application_estimate'])
    if stage == 'before_authorize':
        gate, pending, parent, tracker = deepcopy(projected_ancestry['before'])
        pending.reference.previous.previous.trajectory.c[0, 0] += .001
        assert 'mutated reference' in gate.authorize(pending, parent, estimate, tracker)
        assert gate.active_reference is None
    else:
        gate = deepcopy(projected_ancestry['gate'])
        current = deepcopy(projected_ancestry['runtime'].guidance.current)
        current.previous.previous.trajectory.c[0, 0] += .001
        with pytest.raises(RuntimeError, match='mutated'):
            gate.guard(current, projected_ancestry['runtime'].guidance.identity, estimate, 1.02)


@pytest.mark.parametrize('fault', ['domain', 'inner', 'source_hash'])
def test_prepared_projection_tampering_is_rejected(projected_ancestry, fault):
    gate, pending, parent, tracker = deepcopy(projected_ancestry['before'])
    data = gate.prepared['reference']['record']['metadata']['extensions']['rm27.n1.reference']['data']
    if fault == 'domain': data['valid_from_s'] += .001
    elif fault == 'inner': data['reference']['polynomial_coefficients'][0][0] += .001
    else: data['source_reference_sha256'] = '0'*64
    assert 'mutated/expired prepared wrapper' in gate.authorize(
        pending, parent, deepcopy(projected_ancestry['application_estimate']), tracker)
    assert gate.active_reference is None


def test_aborted_transfer_dispatches_checked_brake_under_predecessor_authority():
    replay = _sensor_replay('abort')
    gate, runtime = replay['gate'], replay['runtime']
    assert [e['status'] for e in gate.events] == ['ABORT', 'PREDECESSOR_SAFE_EXIT']
    assert gate.protocol.active == gate.initial and gate.protocol.boundary is None
    assert runtime.phase == 'GUIDANCE_BRAKE'
    assert gate.active_reference['wrapper']['record']['authority'] == gate.initial
    # This recorded-input test does not qualify physical Safe Exit PASS.


def test_live_snapshot_and_protocol_round_trip_through_existing_jsonl_worker(accepted, tmp_path):
    gate = accepted['gate']
    envelope = gate.envelopes[0]
    request = deepcopy(envelope['request'])
    snapshot = request['snapshot']
    successor = request['authority']['record']['handoff']['successor']
    command = deepcopy(request['reference'])
    command['record']['authority'] = dict(successor, handoff_state='ACTIVE')
    fixture = dict(registry=asdict(gate.registry), initial_authority=gate.initial,
                   parent_reference_id=request['reference']['record']['parent_id'])
    path = tmp_path / 'receiver.json'
    path.write_text(encode(fixture))
    messages = [
        dict(operation='read', snapshot=snapshot, now_s=.96),
        dict(operation='request', request=request, now_s=.96),
        dict(operation='decide', request_id=request['request_id'], decision='ACCEPT', now_s=.965),
        dict(operation='ack', request_id=request['request_id'], snapshot=snapshot,
             reference_id=command['record']['reference_id'], successor=successor, now_s=.97),
        dict(operation='tick', now_s=1.015), dict(operation='tick', now_s=1.02),
        dict(operation='command', command=command, now_s=1.02),
    ]
    result = subprocess.run([sys.executable, '-m', 'rm27_exchange.handover', '--fixture', str(path),
                             '--consumer', 'non_rl'], cwd=ROOT, input=''.join(encode(m) + '\n' for m in messages),
                            capture_output=True, text=True, timeout=20, check=True)
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    assert [row['status'] for row in rows] == ['PASS', 'REQUEST', 'ACCEPT', 'ACK', 'UNCHANGED', 'ACK', 'PASS']
    assert rows[0]['snapshot'] == snapshot
    assert rows[0]['state']['metadata']['extensions'][LIVE_SIM_EXTENSION]['data']['trusted'] is False
    assert rows[4]['authority'] == gate.initial
    assert rows[5]['authority'] == command['record']['authority']


def _terminal_context(accepted):
    guidance, observation, estimate, tracker = _pending_application(accepted)
    guidance.pending = None
    settings = deepcopy(guidance.config['green_guidance']['search'])
    settings['fixed_grid'] = True
    guidance.config['green_guidance']['search'] = settings
    return guidance, observation, estimate, tracker, tracker.expected_activation.copy()


@pytest.mark.parametrize('fixed_grid', [False, True])
def test_terminal_search_settings_preserves_fixed_grid_and_default_lead_selection(accepted, fixed_grid):
    from types import SimpleNamespace

    guidance, observation, _, _, _ = _terminal_context(accepted)
    settings = guidance.config['green_guidance']['search']
    settings['fixed_grid'] = fixed_grid
    original = deepcopy(settings)
    guidance.arrival_requirement = {'source': 'TEST_ORCHESTRATION_ONLY'}
    now = observation.vehicle.timestamp
    guidance.current = SimpleNamespace(end=now + .095)
    result = guidance.terminal_search_settings(now)
    if fixed_grid:
        assert result is settings
        assert result['handover_leads_s'] == original['handover_leads_s']
    else:
        assert result['handover_leads_s'] == pytest.approx([.095, .06, .11])
        assert result is not settings
    assert settings == original


def test_terminal_evaluation_forwards_actual_context_through_shared_search_entry(accepted, monkeypatch):
    from rm27_non_rl import state_handover

    guidance, observation, estimate, tracker, held = _terminal_context(accepted)
    geometry, result, reference = object(), {'decision': 'TEST_ONLY'}, object()
    calls = []

    def capture(*args, **kwargs):
        calls.append((args, kwargs))
        return result, reference

    monkeypatch.setattr(state_handover, 'search', capture)
    returned = guidance.evaluate_terminal(observation, estimate, tracker, geometry, held,
                                         diagnostic=True, wall_deadline=12.03)
    assert returned == (result, reference)
    args, kwargs = calls[0]
    assert args == (observation, estimate, guidance.current, tracker, held,
                    geometry, guidance.clearance, guidance.config,
                    guidance.config['green_guidance']['search'])
    assert kwargs == {'diagnostic': True, 'wall_deadline': 12.03}


@pytest.mark.parametrize('ranking,selected_index', [
    ('reserve', 8),
    ('coast_speed', 7),
    ('handover_time', 6),
    ('duration', 2),
    ('exact_tie', 0),
])
def test_fixed_grid_evaluates_all_nine_stub_candidates_without_adaptive_timing(
        accepted, monkeypatch, ranking, selected_index):
    """Exercise scheduling only; stub acceptances are not feasibility evidence."""
    from types import SimpleNamespace
    from rm27_non_rl import arrival_selection, state_handover

    guidance, observation, estimate, tracker, held = _terminal_context(accepted)
    config = guidance.config
    config['green_guidance']['inverse_arrival'] = {'not_used_by_fixed_grid': True}
    settings = config['green_guidance']['search']
    if ranking == 'handover_time':
        settings['handover_leads_s'] = sorted(settings['handover_leads_s'], reverse=True)
    if ranking == 'duration':
        settings['terminal_durations_s'] = sorted(settings['terminal_durations_s'], reverse=True)
    calls, boundaries, candidates = [], [], []
    geometry = object()

    def unexpected_adaptation(*args, **kwargs):
        raise AssertionError('fixed grid must use registered durations')

    def boundary(obs, parameters, actual_geometry, parent):
        assert actual_geometry is geometry and parent is guidance.current
        result = object()
        boundaries.append((obs.vehicle.timestamp, result))
        return result

    def planner(obs, parameters, actual_geometry, actual_tracker, parent, activation, *,
                diagnostics, prepared_boundary):
        duration = parameters['plan_durations_s'][0]
        calls.append((obs.vehicle.timestamp, duration, parent, activation.copy(), prepared_boundary))
        assert actual_geometry is geometry and actual_tracker is tracker and parent is guidance.current
        diagnostics.append(dict(feasible=True, rejection=None))
        # Identical mocked starts create an exact ranking tie across opportunity
        # groups. This is scheduling evidence, never a feasible physical splice.
        start = observation.vehicle.timestamp if ranking == 'exact_tie' else obs.vehicle.timestamp
        candidate = SimpleNamespace(start=start, scheduling_index=len(candidates))
        candidates.append(candidate)
        return candidate

    def screen(candidate, *args, **kwargs):
        index = candidate.scheduling_index
        reserve = .004 if ranking != 'reserve' or index == 8 else .003
        coast_speed = .05 if ranking == 'coast_speed' and index == 7 else .1
        if ranking == 'reserve' and index == 8:
            coast_speed = 1.  # Reserve wins despite worse downstream ranking.
        return dict(status='SAMPLED_PASS', failures=[],
                    footprint_reserve={'minimum_reserve_m': reserve},
                    coast_speed_squared_m2_s2=coast_speed)

    monkeypatch.setattr(arrival_selection, 'adaptive_duration', unexpected_adaptation)
    monkeypatch.setattr(state_handover, '_profile_boundary', boundary)
    monkeypatch.setattr(state_handover, '_plan_profile', planner)
    monkeypatch.setattr(state_handover, 'sampled_screen', screen)
    monkeypatch.setattr(state_handover, 'continuous', lambda *a, **kw: True)
    guidance.clearance = SimpleNamespace(check=lambda *a, **kw: (True, None))
    report, chosen = state_handover.search(observation, estimate, guidance.current, tracker, held,
        geometry, guidance.clearance, config, settings, clock=lambda: 0.)
    expected = [(observation.vehicle.timestamp + lead, duration)
                for lead in settings['handover_leads_s']
                for duration in settings['terminal_durations_s']]
    assert [(time, duration) for time, duration, _, _, _ in calls] == expected
    assert [time for time, _ in boundaries] == [
        observation.vehicle.timestamp + lead for lead in settings['handover_leads_s']]
    assert len({id(value) for _, value in boundaries}) == 3
    assert all(call[4] is boundaries[index // 3][1] for index, call in enumerate(calls))
    assert len(report['candidates']) == 9
    assert len({row['identity'] for row in report['candidates']}) == 9
    assert all(row['generated'] for row in report['candidates'])
    assert all(row['status'] == 'OFFLINE_FEASIBLE' for row in report['candidates'])
    assert all(row['runtime_adoption'] is False for row in report['candidates'])
    assert all('adaptive_timing' not in row for row in report['candidates'])
    assert report['decision'] == 'ADOPT' and chosen is candidates[selected_index]
    assert report['selected'] == report['candidates'][selected_index]['identity']
    assert report['runtime_adoption'] is False
    # The method returns an eligible stub; it never sends a G0 request or command.


def test_fixed_grid_tracking_rejection_retains_all_nine_uncreated_candidates(accepted, monkeypatch):
    from rm27_non_rl import arrival_selection, state_handover

    guidance, observation, estimate, tracker, held = _terminal_context(accepted)
    guidance.config['green_guidance']['tracking_feedback'] = True

    def unexpected_generation(*args, **kwargs):
        raise AssertionError('tracking rejection precedes polynomial generation')

    monkeypatch.setattr(arrival_selection, 'tracking_margin',
                        lambda *a, **kw: {'passed': False, 'meaning': 'TEST_ONLY'})
    monkeypatch.setattr(state_handover, '_profile_boundary', unexpected_generation)
    monkeypatch.setattr(state_handover, '_plan_profile', unexpected_generation)
    settings = guidance.config['green_guidance']['search']
    report, chosen = state_handover.search(observation, estimate, guidance.current, tracker, held,
        object(), guidance.clearance, guidance.config, settings, clock=lambda: 0.)
    assert chosen is None and report['selected'] is None
    assert report['decision'] == 'CONTINUE_GUIDANCE'
    assert len(report['candidates']) == 9
    assert [row['identity'] for row in report['candidates']] == [
        f'h{index}_T{duration:g}' for index in range(3) for duration in settings['terminal_durations_s']]
    assert all(row['reason'] == 'TRACKING_NOT_SETTLED' and row['generated'] is False
               and row['runtime_adoption'] is False for row in report['candidates'])


def test_expired_outer_deadline_does_not_restart_a_fresh_planning_budget(accepted, monkeypatch):
    from rm27_non_rl import state_handover

    guidance, observation, estimate, tracker, held = _terminal_context(accepted)

    def unexpected_generation(*args, **kwargs):
        raise AssertionError('outer query deadline has already elapsed')

    monkeypatch.setattr(state_handover, '_profile_boundary', unexpected_generation)
    monkeypatch.setattr(state_handover, '_plan_profile', unexpected_generation)
    settings = guidance.config['green_guidance']['search']
    report, chosen = state_handover.search(observation, estimate, guidance.current, tracker, held,
        object(), guidance.clearance, guidance.config, settings, clock=lambda: 10., wall_deadline=9.999)
    assert report['elapsed_s'] == 0.  # Internal 30 ms has not been consumed.
    assert chosen is None and report['selected'] is None
    assert report['decision'] == 'CONTINUE_GUIDANCE'
    assert report['within_online_deadline'] is False
    assert len(report['candidates']) == 9
    assert all(row['status'] == 'NOT_RUN' and row['reason'] == 'BUDGET'
               and row['generated'] is False and 'attempts' not in row
               for row in report['candidates'])


def test_candidate_screened_before_outer_deadline_cannot_be_returned_after_it(accepted, monkeypatch):
    from types import SimpleNamespace
    from rm27_non_rl import state_handover

    guidance, observation, estimate, tracker, held = _terminal_context(accepted)
    settings = guidance.config['green_guidance']['search']
    calls = 0

    def clock():
        nonlocal calls
        calls += 1
        return 0. if calls <= 8 else .02

    def planner(obs, config, *args, diagnostics, prepared_boundary, **kwargs):
        diagnostics.append(dict(rejection=None, feasible=True))
        return SimpleNamespace(start=obs.vehicle.timestamp)

    # Scheduling-only scene acceptance: no geometry or physical feasibility claim.
    monkeypatch.setattr(state_handover, '_profile_boundary', lambda *args: object())
    monkeypatch.setattr(state_handover, '_plan_profile', planner)
    monkeypatch.setattr(state_handover, 'sampled_screen', lambda *a, **kw: dict(
        status='SAMPLED_PASS', failures=[], footprint_reserve={'minimum_reserve_m': .004},
        coast_speed_squared_m2_s2=.1))
    monkeypatch.setattr(state_handover, 'continuous', lambda *a, **kw: True)
    clearance = SimpleNamespace(check=lambda *a, **kw: (True, None))
    report, chosen = state_handover.search(observation, estimate, guidance.current, tracker, held,
        object(), clearance, guidance.config, settings, clock=clock, wall_deadline=.01)
    assert report['elapsed_s'] == .02 < guidance.config['plan_wall_deadline_s']
    assert report['candidates'][0]['status'] == 'OFFLINE_FEASIBLE'
    assert all(row['reason'] == 'BUDGET' and row['generated'] is False
               for row in report['candidates'][1:])
    assert chosen is None and report['decision'] == 'CONTINUE_GUIDANCE'
    assert report['within_online_deadline'] is False


def test_cached_live_snapshot_structure_still_rechecks_measurement_freshness(accepted):
    from rm27_exchange import handover

    snapshot = deepcopy(accepted['gate'].envelopes[0]['snapshot'])
    registry = accepted['gate'].registry
    before = encode(snapshot)
    admit_snapshot(snapshot, registry, now_s=.96)
    warm = handover._validated_structure.cache_info()
    with pytest.raises(Blocked, match='stale'):
        admit_snapshot(snapshot, registry, now_s=.96 + registry.max_age_s + .1)
    assert handover._validated_structure.cache_info().hits > warm.hits
    assert encode(snapshot) == before


def test_handover_opportunities_depend_on_actual_state_parent_and_motor_history(accepted):
    from dataclasses import replace
    from scipy.spatial.transform import Rotation
    from rm27_non_rl import state_handover

    guidance, observation, estimate, tracker, held = _terminal_context(accepted)
    settings = guidance.config['green_guidance']['search']

    def predict(obs=observation, parent=guidance.current, actual_tracker=tracker, command=held):
        return state_handover.opportunities(obs, estimate, parent, actual_tracker,
                                            command, guidance.config, settings)

    original = predict()
    delta_p, delta_v = np.array([.003, -.002, .001]), np.array([.01, -.004, .002])
    changed_state = replace(observation.vehicle, position=observation.vehicle.position + delta_p,
        velocity=observation.vehicle.velocity + delta_v,
        rotation=Rotation.from_euler('z', .01).as_matrix() @ observation.vehicle.rotation,
        omega_body=observation.vehicle.omega_body + np.array([.001, .002, .003]))
    changed = predict(replace(observation, vehicle=changed_state))
    for lead, base, altered in zip(settings['handover_leads_s'], original, changed):
        np.testing.assert_allclose(altered.observation.vehicle.position - base.observation.vehicle.position,
                                   delta_p + lead * delta_v, atol=1e-12, rtol=0)
        np.testing.assert_allclose(altered.observation.vehicle.velocity - base.observation.vehicle.velocity,
                                   delta_v, atol=1e-12, rtol=0)
        assert not np.allclose(altered.observation.vehicle.rotation, base.observation.vehicle.rotation)
        assert not np.allclose(altered.observation.vehicle.omega_body, base.observation.vehicle.omega_body)
    parent = deepcopy(guidance.current)
    parent.trajectory.c[2, 1] += .01
    alternate_parent = predict(parent=parent)
    assert any(not np.allclose(a.observation.vehicle.position, b.observation.vehicle.position)
               for a, b in zip(original, alternate_parent))
    motor_tracker = deepcopy(tracker)
    motor_tracker.expected_activation += .01
    alternate_motor = predict(actual_tracker=motor_tracker)
    alternate_command = predict(command=held + .02)
    for lead, base, motor, command in zip(settings['handover_leads_s'], original,
                                         alternate_motor, alternate_command):
        decay = tracker.activation_decay ** (lead / tracker.dt)
        np.testing.assert_allclose(motor.activation - base.activation, .01 * decay, atol=1e-12, rtol=0)
        np.testing.assert_allclose(command.activation - base.activation, .02 * (1. - decay), atol=1e-12, rtol=0)
        assert base.provenance['uncertainty'] == 'UNCALIBRATED_PREDICTION'
