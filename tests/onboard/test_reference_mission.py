"""Saved-reference route behavior with synthetic telemetry, not flight evidence."""
from copy import deepcopy
from dataclasses import replace
import math
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'onboard/python'), str(ROOT / 'components/rm27_non_rl'),
               str(ROOT / 'components/rm27_sim/packages/physics/src')]
from first_flight import FlightState, RateHandover, Settings
from first_flight_identity import digest_json
import reference_mission
import reference_tracking
from reference_mission import ReferenceMission
from reference_tracking import (DEFAULT_CANDIDATE, RATE_ADAPTER_PROFILE, load_candidate,
                                rate_adapter_model_identity)
from runtime_adapters import vehicle_from_monitor
from runtime_contracts import SynchronizedTimestamp, Timestamp, contract_to_dict, timestamp_age


@pytest.fixture(scope='module')
def candidate():
    pytest.importorskip('rm27_px4_sitl.control', reason='Requires the packaged native PX4 rate adapter')
    if not (DEFAULT_CANDIDATE / 'trace.jsonl.gz').is_file():
        pytest.skip('The original local Non-RL candidate recording is unavailable')
    return load_candidate()


def adapter_config(candidate):
    identity = rate_adapter_model_identity(candidate)
    return dict(profile=RATE_ADAPTER_PROFILE, model_sha256=digest_json(identity), model_identity=identity)


def hovering(candidate):
    mission = ReferenceMission(Settings(initial_reference_height_m=.04, min_battery_voltage_v=7., rate_hz=50.),
                               candidate, system=1, rate_adapter_config=adapter_config(candidate),
                               host_epoch='fixture-host')
    mission.started, mission.entered, mission.last_tick = 90., 99., 99.98
    mission.phase = 'HOLD'
    mission.origin = (0., 0., -.04)
    mission.reference = mission.goal = (0., 0., -1.)
    mission.yaw, mission.epoch = 0., 0
    mission.control_requested = mission.arm_requested = True
    return mission


def state_at(now, position=(0., 0., -1.), velocity=(0., 0., 0.), *, stabilized=False):
    return FlightState(position=tuple(map(float, position)), velocity=tuple(map(float, velocity)), mode='OFFBOARD', armed=True,
        landed=False, navigation_valid=True, rc_ok=True, prearm_ok=True, system_ok=True, battery_v=8.,
        heartbeat_base_mode=129 | (16 if stabilized else 0),
        receipts={name: now for name in ('heartbeat', 'position', 'attitude', 'estimator', 'landed', 'battery', 'rc')})


def native_status(now, state):
    host_ns = round(now * 1e9)
    native_ns = host_ns - 98_000_000_000 - 30_000_000
    field = dict(valid=True, epoch=0, fc_boot_us=native_ns // 1000, epoch_start_us=1_000_000,
        received_monotonic_ns=host_ns, frame_id=1, child_frame_id=1, estimator_type=8, reset_counter=7, quality=0,
        values=dict(x=state.position[0], y=state.position[1], z=state.position[2], q=[1., 0., 0., 0.],
                    vx=state.velocity[0], vy=state.velocity[1], vz=state.velocity[2],
                    rollspeed=0., pitchspeed=0., yawspeed=0.))
    return dict(peer=['127.0.0.1', 14560], system=1, component=1, epoch=0, received=round(now * 50),
        link='LIVE', ttl_s=.5, heartbeat_received_monotonic_ns=host_ns,
        fields={'ODOMETRY': field, 'ESTIMATOR_STATUS': dict(valid=True, epoch=0,
            fc_boot_us=native_ns // 1000 + 1000, values=dict(flags=303))},
        clock_sync=dict(state='VALID', source_epoch=0, accepted_samples=3, revision=round(now * 50),
            h0_ns=host_ns - 40_000_000, h2_ns=host_ns - 38_000_000,
            fc_ns=host_ns - 98_000_000_000 - 39_000_000, source_quantum_ns=1000,
            max_rate_error_ppm=100., expires_host_ns=host_ns + 500_000_000))


def handover_ready(candidate, *, expires_host_ns=None):
    mission = hovering(candidate)
    mission.begin_route(state_at(99.96, stabilized=True), 99.96)
    state = state_at(99.98, stabilized=True)
    row = native_status(99.98, state)
    if expires_host_ns is not None:
        row['clock_sync']['expires_host_ns'] = expires_host_ns
    mission.observe(row, 99_980_000_000)
    assert mission.step(state, 99.98)[0]['kind'] == 'body_rates'
    assert mission.phase == 'RATE_HANDOVER' and mission.route_started_s is None
    return mission


def test_handover_status_requires_post_issue_heartbeat_and_bounds_wait():
    handover = RateHandover(Settings(), state_at(100., stabilized=True), 100.)
    assert handover.timeout_s == 1.
    assert not handover.check(state_at(100.01, stabilized=True), 100.01)
    handover.mark_issued(100.02)
    old = state_at(100.04)
    old.receipts['heartbeat'] = 100.01
    assert not handover.check(old, 100.04)
    assert not handover.check(state_at(100.06, stabilized=True), 100.06)
    assert handover.check(state_at(100.08), 100.08)
    receipt = handover.receipt()
    assert receipt['released']['received_monotonic_s'] == 100.08
    assert receipt['first_rate_issued_s'] == 100.02
    with pytest.raises(ValueError, match='reenabled'):
        handover.check(state_at(100.1, stabilized=True), 100.1)
    pending = RateHandover(Settings(), state_at(100., stabilized=True), 100.)
    pending.mark_issued(100.)
    with pytest.raises(ValueError, match='not_confirmed'):
        pending.check(state_at(101.001), 101.001)


@pytest.mark.parametrize('fault', ['missing', 'unstabilized', 'auto', 'manual', 'epoch'])
def test_handover_rejects_unknown_controller_status_or_epoch(fault):
    state = state_at(100., stabilized=True)
    if fault == 'epoch':
        handover = RateHandover(Settings(), state, 100.)
        handover.mark_issued(100.)
        state = state_at(100.02)
        state.epoch = 1
        with pytest.raises(ValueError, match='epoch_changed'):
            handover.check(state, 100.02)
        return
    state.heartbeat_base_mode = (None if fault == 'missing' else 129 if fault == 'unstabilized' else
                                 state.heartbeat_base_mode | (4 if fault == 'auto' else 64))
    with pytest.raises(ValueError, match='rate_handover_'):
        RateHandover(Settings(), state, 100.)


def test_handover_holds_neutral_rates_fixed_thrust_then_starts_reference_clock(candidate, monkeypatch):
    mission = hovering(candidate)
    prepared = mission.prepared_adapter
    def build_while_armed(*args, **kwargs):
        pytest.fail('Reference feedforward must be prepared before flight')
    monkeypatch.setattr(reference_mission, 'prepare_rate_adapter', build_while_armed)
    monkeypatch.setattr(reference_tracking, 'prepare_rate_adapter', build_while_armed)
    entry = state_at(99.96, stabilized=True)
    entry.tilt = .1
    mission.begin_route(entry, 99.96)
    force = .142 * 9.81 / math.cos(.1)
    hover_goal = mission.goal
    for now in (99.98, 100., 100.2):
        state = state_at(now, stabilized=True)
        state.tilt = .05
        mission.observe(native_status(now, state), round(now * 1e9))
        selected = contract_to_dict(mission.native)
        actions = mission.step(state, now)
        packet = actions[0]['packet']
        assert [packet[name] for name in ('body_roll_rate', 'body_pitch_rate', 'body_yaw_rate')] == [0., 0., 0.]
        assert packet['thrust'] == pytest.approx(force / candidate.maximum_collective_N)
        assert mission.route_started_s is None and mission.tracker is None and mission.goal == hover_goal
        diagnostic = mission.diagnostic()
        assert diagnostic['native_selected_state'] == selected
        assert diagnostic['tracking'] is None
        assert diagnostic['decision_stamp'] == contract_to_dict(Timestamp(
            round(now * 1e9), 'linux_monotonic', 'fixture-host', 'reference_control_decision'))
        assert diagnostic['native_selected_state']['stamp']['timestamp_ns'] // 1_000_000 == packet['time_boot_ms']
    state = state_at(100.22)
    mission.observe(native_status(100.22, state), 100_220_000_000)
    assert mission.step(state, 100.22)[0]['kind'] == 'body_rates'
    assert mission.phase == 'REFERENCE' and mission.route_started_s == 100.22
    assert mission.tracker.receipt['hover_goal_ned_m'] == list(hover_goal)
    assert mission.tracker.last_diagnostic['reference_time_s'] == 8.89
    diagnostic = mission.diagnostic()
    assert diagnostic['native_selected_state'] == contract_to_dict(mission.native)
    assert diagnostic['decision_stamp'] == diagnostic['tracking']['prediction']['decision_stamp']
    assert mission.prepared_adapter is prepared
    assert mission.handover_command_count == 3 and mission.command_count == 1


def test_self_consistent_but_different_rate_model_is_rejected_before_preparation(candidate, monkeypatch):
    selected = adapter_config(candidate)
    selected['model_identity']['unreviewed_model_change'] = True
    selected['model_sha256'] = digest_json(selected['model_identity'])
    def prepare_changed_model(*args, **kwargs):
        pytest.fail('A different model must fail before preparing its commands')
    monkeypatch.setattr(reference_mission, 'prepare_rate_adapter', prepare_changed_model)
    with pytest.raises(ValueError, match='pinned roll model'):
        ReferenceMission(Settings(), candidate, system=1, rate_adapter_config=selected,
                         host_epoch='fixture-host')


@pytest.mark.parametrize('fault', ['baseline', 'timeout'])
def test_failed_handover_stays_in_normal_abort_land_confirmation(candidate, fault):
    mission = hovering(candidate)
    mission.config = replace(mission.config, command_timeout_s=.04)
    mission.stable_since = 97.
    state = state_at(100., stabilized=True)
    if fault == 'baseline':
        state.heartbeat_base_mode = None
    mission.observe(native_status(100., state), 100_000_000_000)
    actions = mission.step(state, 100.)
    if fault == 'timeout':
        assert mission.phase == 'RATE_HANDOVER' and actions[0]['kind'] == 'position'
        for now in (100.02, 100.04, 100.06, 100.08):
            state = state_at(now, stabilized=True)
            mission.observe(native_status(now, state), round(now * 1e9))
            actions = mission.step(state, now)
            if mission.phase == 'ABORT_LAND':
                break
    assert mission.phase == 'ABORT_LAND' and [item['kind'] for item in actions] == ['land']
    assert mission.route_started_s is None and mission.command_count == 0
    finish = state_at(mission.last_tick + .02)
    finish.mode, finish.armed, finish.landed = 'LAND', False, True
    assert mission.step(finish, mission.last_tick + .02) == []
    assert mission.phase == 'FAILED' and mission.landing_mode_seen


def test_takeoff_and_confirmed_hold_keep_position_output_until_reference(candidate):
    mission = hovering(candidate)
    mission.phase = 'TAKEOFF'
    state = state_at(100., stabilized=True)
    mission.observe(native_status(100., state), 100_000_000_000)
    actions = mission.step(state, 100.)
    assert mission.phase == 'HOLD' and [item['kind'] for item in actions] == ['position']
    mission.stable_since = 97.
    state = state_at(100.02, stabilized=True)
    mission.observe(native_status(100.02, state), 100_020_000_000)
    actions = mission.step(state, 100.02)
    assert mission.phase == 'RATE_HANDOVER' and [item['kind'] for item in actions] == ['position']
    assert mission.command_count == 0 and mission.tracker is None and mission.route_started_s is None


def test_reference_uses_actual_px4_rate_packet_without_rewriting_native_time(candidate):
    mission = handover_ready(candidate)
    state = state_at(100.)
    row = native_status(100., state)
    mission.observe(row, 100_000_000_000)
    original = contract_to_dict(mission.native.stamp)
    original_state = contract_to_dict(mission.native)
    actions = mission.step(state, 100.)
    assert len(actions) == 1 and actions[0]['kind'] == 'body_rates'
    packet = actions[0]['packet']
    assert (packet['target_system'], packet['target_component'], packet['type_mask']) == (1, 1, 128)
    assert packet['q'] == [1., 0., 0., 0.]
    assert [packet[name] for name in ('body_roll_rate', 'body_pitch_rate', 'body_yaw_rate')] == pytest.approx([0., 0., 0.], abs=1e-10)
    assert packet['thrust'] == pytest.approx(.142 * 9.81 / candidate.maximum_collective_N)
    assert packet['time_boot_ms'] == 1970
    assert actions[0]['issued_s'] == 100. and actions[0]['expires_s'] == 100.04
    assert isinstance(mission.native.stamp, SynchronizedTimestamp)
    assert mission.native.stamp.timestamp_ns == row['fields']['ODOMETRY']['fc_boot_us'] * 1000
    assert mission.native.stamp.clock_domain == 'px4_boot'
    assert contract_to_dict(mission.native.stamp) == original
    assert mission.tracker.last_diagnostic['acquisition_stamp'] == original
    assert mission.route_started_s == 100. and mission.tracker.last_diagnostic['elapsed_s'] == 0.
    assert mission.handover_command_count == 1 and mission.command_count == 1
    diagnostic = mission.diagnostic()
    assert diagnostic['native_selected_state'] == original_state
    assert diagnostic['decision_stamp']['timestamp_ns'] == 100_000_000_000
    assert diagnostic['native_selected_state']['stamp'] == original
    # Serialized evidence cannot modify the input held by the controller.
    diagnostic['native_selected_state']['stamp']['mapping']['revision'] += 1
    assert mission.diagnostic()['native_selected_state'] == original_state


def test_50hz_stream_uses_previous_original_sample_when_latest_interval_reaches_future(candidate):
    mission = hovering(candidate)
    mission.begin_route(state_at(99.94, stabilized=True), 99.94)
    originals = {}
    original_states = {}
    for tick in range(12):
        now = round(99.96 + tick * .02, 9)
        now_ns = round(now * 1e9)
        state = state_at(now, stabilized=tick <= 1)
        row = native_status(now, state)
        row['fields']['ODOMETRY']['fc_boot_us'] += 15_000
        row['fields']['ESTIMATOR_STATUS']['fc_boot_us'] += 15_000
        row['clock_sync'].update(h2_ns=now_ns - 20_000_000, fc_ns=now_ns - 98_000_000_000 - 40_000_000,
                                 source_quantum_ns=4_000_000, max_rate_error_ppm=10_000.)
        latest = vehicle_from_monitor(row, host_clock_epoch='fixture-host')
        original = contract_to_dict(latest.stamp)
        originals[latest.stamp.timestamp_ns] = original
        original_states[latest.stamp.timestamp_ns] = contract_to_dict(latest)
        evaluation = Timestamp(now_ns, 'linux_monotonic', 'fixture-host', 'test_evaluation')
        assert timestamp_age(latest.stamp, evaluation)[3] == 'clock_uncertainty_reaches_future'
        mission.observe(row, now_ns)
        if tick == 0:
            assert mission.native_reason == 'clock_uncertainty_reaches_future'
            continue
        assert mission.native_reason is None
        assert mission.native.stamp.timestamp_ns == latest.stamp.timestamp_ns - 20_000_000
        assert contract_to_dict(mission.native.stamp) == originals[mission.native.stamp.timestamp_ns]
        assert 0 <= mission.native_age_bounds[0] <= mission.native_age_bounds[1] <= .09
        diagnostic = mission.diagnostic()
        assert diagnostic['native_input_timestamp_ns'] == latest.stamp.timestamp_ns
        assert diagnostic['native_selected_timestamp_ns'] == mission.native.stamp.timestamp_ns
        assert diagnostic['native_buffer_count'] <= 7
        actions = mission.step(state, now)
        assert [item['kind'] for item in actions] == ['body_rates'], mission.reason
        diagnostic = mission.diagnostic()
        assert diagnostic['native_selected_state'] == original_states[mission.native.stamp.timestamp_ns]
        assert diagnostic['native_selected_state'] != contract_to_dict(latest)
        assert diagnostic['decision_stamp']['timestamp_ns'] == now_ns
        if tick == 1:
            assert mission.tracker is None and mission.route_started_s is None
        else:
            assert mission.tracker.last_diagnostic['acquisition_stamp'] == originals[mission.native.stamp.timestamp_ns]
    assert mission.command_count == 10


@pytest.mark.parametrize('fault', ['health', 'rates', 'frame', 'missing_proof', 'expired_proof',
                                 'epoch', 'reset_counter', 'reversed', 'unavailable'])
def test_latest_invalid_input_clears_buffer_before_reference_control(candidate, fault):
    mission = handover_ready(candidate)
    old = native_status(99.98, state_at(99.98))
    assert mission.native_reason is None
    row = native_status(100., state_at(100.))
    if fault == 'health':
        row['fields']['ESTIMATOR_STATUS']['values']['flags'] = 0
    elif fault == 'rates':
        row['fields']['ODOMETRY']['values']['rollspeed'] = None
    elif fault == 'frame':
        row['fields']['ODOMETRY'].update(frame_id=20, child_frame_id=20)
    elif fault == 'missing_proof':
        row['clock_sync'] = None
    elif fault == 'expired_proof':
        row['clock_sync']['expires_host_ns'] = 99_999_999_999
    elif fault == 'epoch':
        row['epoch'] = row['clock_sync']['source_epoch'] = 1
        for field in row['fields'].values():
            field['epoch'] = 1
    elif fault == 'reset_counter':
        row['fields']['ODOMETRY']['reset_counter'] += 1
    elif fault == 'reversed':
        row['fields']['ODOMETRY']['fc_boot_us'] = old['fields']['ODOMETRY']['fc_boot_us'] - 1
    else:
        row = None
    mission.observe(row, 100_000_000_000)
    assert mission.native_reason is not None and mission.native is None
    assert mission.diagnostic()['native_buffer_count'] == 0
    if fault == 'reversed':
        mission.observe(row, 100_000_000_000)
        assert mission.native_reason == 'native_time_reversed'
    assert [item['kind'] for item in mission.step(state_at(100.), 100.)] == ['land']
    assert mission.phase == 'ABORT_LAND' and mission.command_count == 0
    failure = mission.summary()['native_state_failure']
    assert failure['reason'] == mission.native_reason
    assert failure['input_stamp'] == failure['evaluated_stamp']


@pytest.mark.parametrize('fault', ['proof_expiry', 'mapping_loss', 'health_loss'])
def test_repeated_acquisition_cannot_renew_proof_or_repopulate_cleared_buffer(candidate, fault):
    mission = handover_ready(candidate, expires_host_ns=100_010_000_000 if fault == 'proof_expiry' else None)
    row = native_status(100., state_at(100.))
    if fault == 'proof_expiry':
        row['clock_sync']['expires_host_ns'] = 100_010_000_000
    mission.observe(row, 100_000_000_000)
    original = contract_to_dict(mission.native.stamp)
    assert mission.step(state_at(100.), 100.)[0]['kind'] == 'body_rates'
    original_state = mission.diagnostic()['native_selected_state']
    # A renewed mapping for the same acquisition remains the same selected input.
    repeated = deepcopy(row)
    repeated['received'] += 1
    repeated['clock_sync'] = native_status(100.005, state_at(100.005))['clock_sync']
    mission.observe(repeated, 100_005_000_000)
    assert mission.diagnostic()['native_selected_state'] is None
    assert mission.diagnostic()['decision_stamp'] is None
    assert mission.step(state_at(100.005), 100.005)[0]['kind'] == 'body_rates'
    assert mission.diagnostic()['native_selected_state'] == original_state
    assert mission.diagnostic()['decision_stamp']['timestamp_ns'] == 100_005_000_000
    if fault != 'proof_expiry':
        invalid = deepcopy(row)
        if fault == 'mapping_loss':
            invalid['clock_sync'] = None
        else:
            invalid['fields']['ESTIMATOR_STATUS']['values']['flags'] = 0
        mission.observe(invalid, 100_005_000_000)
        assert mission.diagnostic()['native_buffer_count'] == 0
    # Other received messages and a new mapping do not create a new acquisition.
    row['received'] += 1
    row['clock_sync'] = native_status(100.02, state_at(100.02))['clock_sync']
    mission.observe(row, 100_020_000_000)
    assert mission.native is None
    assert mission.native_reason == ('clock_mapping_expired_or_future' if fault == 'proof_expiry' else 'native_state_not_new')
    assert [item['kind'] for item in mission.step(state_at(100.02), 100.02)] == ['land']
    assert mission.phase == 'ABORT_LAND' and mission.command_count == 2
    if fault == 'proof_expiry':
        failure = mission.summary()['native_state_failure']
        assert failure['evaluated_stamp'] == original
        assert failure['input_stamp']['mapping']['expires_host_ns'] > original['mapping']['expires_host_ns']


def test_missing_or_expired_clock_proof_requests_normal_abort_land_once(candidate):
    for fault in ('missing', 'expired', 'expires_before_decision'):
        mission = handover_ready(candidate)
        state = state_at(100.)
        row = native_status(100., state)
        decision = 100.
        if fault == 'missing':
            row['clock_sync'] = None
        elif fault == 'expired':
            row['clock_sync']['expires_host_ns'] = 99_999_999_999
        else:
            row['clock_sync']['expires_host_ns'] = 100_010_000_000
            decision = 100.02
        mission.observe(row, 100_000_000_000)
        if fault == 'expires_before_decision':
            assert mission.native_reason is None
        actions = mission.step(state_at(decision), decision)
        assert mission.phase == 'ABORT_LAND'
        assert mission.reason.startswith('reference_state:')
        assert [item['kind'] for item in actions] == ['land']
        assert mission.command_count == 0
        assert mission.step(state_at(decision + .02), decision + .02) == []
        assert mission.phase == 'ABORT_LAND'


def test_saved_three_second_route_returns_to_settle_before_landing(candidate):
    mission = handover_ready(candidate)
    assert candidate.duration_s == 3.
    for tick in range(151):
        now = 100. + tick * .02
        state = state_at(now) if tick == 0 else state_at(now, *mission.tracker.reference_ned(now)[:2])
        mission.observe(native_status(now, state), round(now * 1e9))
        actions = mission.step(state, now)
        assert [item['kind'] for item in actions] == (['body_rates'] if tick < 150 else ['position'])
    assert mission.phase == 'SETTLE' and mission.phase not in mission.terminal
    assert mission.command_count == 150 and mission.route_finished_s == 103.
    assert mission.reference == mission.goal
    assert mission.goal == pytest.approx([0., .04, -1.])
    assert mission.step(state_at(103.02, mission.goal), 103.02)[0]['kind'] == 'position'
    assert mission.phase == 'SETTLE'
