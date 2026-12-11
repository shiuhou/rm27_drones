"""End-to-end sensor-only replay tests; handmade packets, not flight evidence."""
import gzip
import json
from pathlib import Path
import numpy as np
import pytest
from rm27_non_rl.asm2_estimation_replay import run, runtime_packet, read_lines


def test_stable_window_raw_extrema_preserve_interior_peak_and_partial_coverage():
    from copy import deepcopy
    from rm27_non_rl.asm2_integrated import _stable_window_evidence
    def interval(start, end, count, speed):
        return dict(native_interval=dict(start_s=start, end_s=end, completed_steps=count,
            speed_max_m_s=speed, rate_max_rad_s=.2, tilt_max_deg=2., height_min_m=1.,
            finite=True, held_estimate_valid_through_end=dict.fromkeys(
                ('attitude', 'body_rate', 'position', 'velocity'), True)))
    rows = [interval(0., .005, 50, .9), interval(.005, .010, 50, .4),
            interval(.010, .015, 50, .2)]
    evidence = _stable_window_evidence(rows, .005, .015, .0001)
    assert evidence['complete'] and evidence['completed_steps'] == 100
    assert evidence['speed_max_m_s'] == .4  # Native interior peak, not control endpoint.
    assert evidence['held_estimate_valid_through_end']['position']
    partial = deepcopy(rows)
    partial[-1]['native_interval'].update(end_s=.012, completed_steps=20, finite=False)
    partial[-1]['native_interval']['held_estimate_valid_through_end']['position'] = False
    evidence = _stable_window_evidence(partial, .005, .012, .0001)
    assert evidence['complete'] and evidence['completed_steps'] == 70
    assert not evidence['finite'] and not evidence['held_estimate_valid_through_end']['position']
    assert not _stable_window_evidence(partial, .005, .015, .0001)['complete']
    assert not _stable_window_evidence(rows[2:], .005, .015, .0001)['complete']
    assert _stable_window_evidence(rows, None, .015, .0001) is None


def test_speed_diagnostic_preserves_fail_after_stabilization():
    from rm27_non_rl.asm2_integrated import SpeedEnvelopeObservation
    original = SpeedEnvelopeObservation({'maximum_speed_m_s': .95})
    diagnostic = SpeedEnvelopeObservation({'maximum_speed_m_s': .95,
                                          'speed_diagnostic': {'hard_stop_m_s': 2.}})
    assert not original.observe(1., [.8, 0., 0.])
    assert original.observe(2., [-.951, 0., 0.])
    assert not diagnostic.observe(2., [-.951, 0., 0.])
    assert not diagnostic.observe(3., [.2, 0., 0.])
    assert diagnostic.first_violation == original.first_violation
    assert not diagnostic.qualify_recovery(True)
    assert diagnostic.observe(4., [2.01, 0., 0.])
    assert diagnostic.first_violation['time_s'] == 2.
    with pytest.raises(ValueError):
        SpeedEnvelopeObservation({'maximum_speed_m_s': .95,
                                  'speed_diagnostic': {'hard_stop_m_s': .9}})


def test_integrated_scheduled_release_is_not_a_contact_detection(monkeypatch):
    from types import SimpleNamespace
    from rm27_contact_physics.control import motor_mixer
    from rm27_sim.experiments.asm2_contact import DEFAULT_CONFIG
    from rm27_non_rl.asm2_integrated import FlightRuntime

    config = json.loads(DEFAULT_CONFIG.read_text())
    config['scheduled_separation'] = True
    metadata = dict(mass_kg=.142, max_rotor_thrust_N=1.104,
                    inertia_body_kg_m2=np.eye(3)*.0001,
                    mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013),
                    rate_gain_per_s=17., motor_time_constant_s=.04, hover_motor_thrust_N=[.348255]*4)
    runtime = FlightRuntime(metadata, {'armor_normal':[-.6, 0., .8],
                                      'armor_surface_center_m':[0., 0., 0.]}, config)
    runtime.alignment = {'evidence':'fabricated software fixture'}
    runtime.reference = SimpleNamespace(contact_preview={'time_s':.2})
    estimate = dict(time_s=.2, epoch_id=0, world_alignment_observed=True,
                    position_m=[.1, 0., .3], velocity_m_s=[.1, 0., -.03],
                    rotation_body_to_local=np.eye(3).tolist(), angular_velocity_body_rad_s=[0., 0., 0.],
                    channels={name:dict(acquisition_s=.2, delivery_s=.2, valid=True)
                              for name in ('position','velocity','attitude','body_rate')})
    monkeypatch.setattr(runtime.estimator, 'estimate', lambda now:estimate)
    action, _, diagnostic = runtime.update(.2, None)
    assert runtime.event is None
    assert runtime.trigger_kind == 'REFERENCE_SCHEDULE_NOT_CONTACT_DETECTION'
    assert runtime.first_recovery_command == .2
    logged = diagnostic['recovery_reference']
    np.testing.assert_array_equal(logged['position_m'], estimate['position_m'])
    np.testing.assert_array_equal(logged['velocity_m_s'], estimate['velocity_m_s'])
    np.testing.assert_allclose(logged['acceleration_m_s2'],
                              np.array([-.6, 0., .8])*(9.81*.8+1.2)-[0., 0., 9.81])
    assert np.isfinite(action.body_rates_flu_rad_s).all()
    assert diagnostic['supervisor']['capabilities']
    assert all(not value['trusted'] for value in diagnostic['supervisor']['capabilities'].values())
    from rm27_non_rl.asm2_contact_control import ContactGeometry
    config['leveling_clearance_m'] = .005
    geometry = ContactGeometry(np.array([[0., 0., -.02]]),
        np.array([[-.08, 0., -.02], [.08, 0., -.02]]), np.array([.045, .05]))
    estimate['position_m'] = [0., 0., 0.]
    _, _, diagnostic = runtime.update(.4, geometry)
    assert runtime.leveling_since is None
    assert diagnostic['leveling_gate']['recovery_reference_elapsed_s'] == .025
    estimate['position_m'] = [-.12, 0., .16]
    estimate['velocity_m_s'] = [-.1, 0., .1]
    _, _, diagnostic = runtime.update(.405, geometry)
    assert runtime.leveling_since == .405
    assert diagnostic['leveling_gate']['recovery_reference_elapsed_s'] == pytest.approx(.025)
    config.update(incremental_clearance_recovery=True, recovery_motor_lead=True,
                  recovery_reference_feedforward=True)
    _, motors, diagnostic = runtime.update(.410, geometry)
    assert np.isfinite(motors).all() and (motors >= 0).all() and (motors <= metadata['max_rotor_thrust_N']).all()
    np.testing.assert_array_equal(diagnostic['recovery_reference_derivative']['jerk_m_s3'], np.zeros(3))
    _, _, diagnostic = runtime.update(.415, geometry)
    assert np.linalg.norm(diagnostic['recovery_reference_derivative']['jerk_m_s3']) > 0.
    assert diagnostic['incremental_leveling']['admissible_rotation']
    estimate['channels']['attitude']['valid'] = False
    estimate['ground_truth'] = {'rotation':np.eye(3).tolist()}
    with pytest.raises(RuntimeError, match='ATTITUDE_ESTIMATE_UNAVAILABLE'):
        runtime.update(.420, None)


def scheduled_event_fixture(monkeypatch, *, incremental=True, clear=False,
                            controller='feedback', gains=(6., 4.), retreat_speed=.30,
                            continuation_observer=False, event_recovery=False):
    """Handmade control seam, not flight/estimation-accuracy evidence."""
    from rm27_contact_physics.control import motor_mixer
    from rm27_sim.experiments.asm2_contact import DEFAULT_CONFIG
    from rm27_non_rl.asm2_contact_control import ContactGeometry
    from rm27_non_rl.asm2_integrated import FlightRuntime
    from types import SimpleNamespace
    config = json.loads(DEFAULT_CONFIG.read_text())
    config.update(scheduled_separation=True, separation_normal_accel_m_s2=6.,
                  incremental_clearance_recovery=incremental, leveling_clearance_m=.005,
                  recovery_motor_lead=True, recovery_reference_feedforward=True,
                  recovery_controller=controller, direct_event_recovery=event_recovery,
                  approach_position_gain_per_s2=gains[0],
                  approach_velocity_gain_per_s=gains[1],
                  scheduled_recovery_retreat_speed_m_s=retreat_speed)
    if continuation_observer:
        config['post_recovery_continuation'] = dict(displacement_m=.04, duration_s=1.,
            hold_s=1., settling_s=1., target_tolerance_m=.01, translation_observer={})
    metadata = dict(mass_kg=.142, max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.eye(3)*.0001,
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013),
        rate_gain_per_s=17., motor_time_constant_s=.04, hover_motor_thrust_N=[.348255]*4)
    runtime = FlightRuntime(metadata, dict(armor_normal=[-.6, 0., .8],
                                          armor_surface_center_m=[0., 0., 0.]), config)
    runtime.alignment = {'evidence': 'SOFTWARE_FIXTURE_NOT_FLIGHT'}
    runtime.reference = SimpleNamespace(contact_preview=dict(time_s=.2))
    view = dict(translation_valid=True, epoch=0,
                position=[-.2, 0., .3] if clear else [0., 0., 0.], velocity=[-.1, .01, .03])
    def estimate(now):
        channels = {name: dict(acquisition_s=now, delivery_s=now, valid=True)
                    for name in ('attitude', 'body_rate', 'position', 'velocity')}
        for name in ('position', 'velocity'):
            channels[name]['valid'] = view['translation_valid']
        return dict(time_s=now, epoch_id=view['epoch'], world_alignment_observed=True,
            position_m=view['position'], velocity_m_s=view['velocity'],
            rotation_body_to_local=np.eye(3).tolist(), angular_velocity_body_rad_s=[0., 0., 0.],
            channels=channels)
    monkeypatch.setattr(runtime.estimator, 'estimate', estimate)
    geometry = ContactGeometry(np.array([[0., 0., -.02]]),
        np.array([[-.08, 0., -.02], [.08, 0., -.02]]), np.array([.045, .05]))
    runtime.update(.2, geometry)
    return runtime, view, geometry


@pytest.mark.parametrize('terminal_normal_feedback', [False, True])
def test_direct_recovery_uses_same_tracker_once_with_recovery_gains(monkeypatch, terminal_normal_feedback):
    from copy import deepcopy
    from rm27_contact_physics.model import VehicleEstimate
    from rm27_non_rl.asm2_contact_control import LocalRecoveryReference
    runtime, view, geometry = scheduled_event_fixture(
        monkeypatch, clear=True, controller='approach_tracker', gains=(18., 8.))
    runtime.tracker.reference_rate[:] = [.02, -.03, .01]
    if terminal_normal_feedback:
        runtime.tracker.normal_feedback_gains = np.array([36., 12.])
        runtime.tracker.normal_feedback_active = True
    prior = deepcopy(runtime.tracker)
    prior.normal_feedback_active = False
    state = VehicleEstimate(np.asarray(view['position']), np.asarray(view['velocity']),
        np.eye(3), np.zeros(3), .3, 'SOFTWARE_FIXTURE')
    def unexpected(*args, **kwargs):
        raise AssertionError('DIRECT_RECOVERY_MUST_NOT_REAPPLY_FEEDBACK_OR_MOTOR_LEAD')
    monkeypatch.setattr('rm27_non_rl.asm2_integrated.feedback', unexpected)
    monkeypatch.setattr(runtime.tracker, 'recovery_motor_command', unexpected)
    action, motors, diagnostic = runtime.update(.3, geometry)
    assert runtime.tracker.normal_feedback_active is False
    desired = diagnostic['recovery_reference']
    reference = LocalRecoveryReference(.3, (
        desired['position_m'], desired['velocity_m_s'], desired['acceleration_m_s2'],
        diagnostic['recovery_reference_derivative']['jerk_m_s3']))
    expected_action, expected_motors, _ = prior.command(
        state, reference, .3, translation_gains=(6., 4.))
    np.testing.assert_allclose(motors, expected_motors, atol=1e-12)
    np.testing.assert_allclose(runtime.tracker.expected_activation, prior.expected_activation, atol=1e-12)
    np.testing.assert_allclose(runtime.tracker.reference_rate, prior.reference_rate, atol=1e-12)
    np.testing.assert_allclose(action.body_rates_flu_rad_s, expected_action.body_rates_flu_rad_s)
    assert action.collective_force_N == pytest.approx(expected_action.collective_force_N)
    assert diagnostic['direct_recovery_tracker']['reference_kind'].startswith('CURRENT_CLEARANCE_SELECTED')


def test_scheduled_retreat_target_changes_braking_after_clearance_not_normal_release(monkeypatch):
    original, _, geometry = scheduled_event_fixture(
        monkeypatch, clear=True, controller='approach_tracker')
    braking, _, _ = scheduled_event_fixture(
        monkeypatch, clear=True, controller='approach_tracker', retreat_speed=.15)
    for name in ('position_m', 'velocity_m_s', 'acceleration_m_s2'):
        np.testing.assert_array_equal(original.last_diagnostic['recovery_reference'][name],
                                      braking.last_diagnostic['recovery_reference'][name])
    # An already admitted full blend, with positive separation velocity and
    # current geometry, isolates the target from initial normal release.
    original.recovery_blend_weight = braking.recovery_blend_weight = 1.
    _, _, first = original.update(.65, geometry)
    _, _, second = braking.update(.65, geometry)
    assert first['incremental_leveling']['admissible_rotation']
    assert second['incremental_leveling']['estimated_rotation_gap_m'] >= .005
    assert np.linalg.norm(first['recovery_reference']['velocity_m_s'][:2]) == pytest.approx(.30)
    assert np.linalg.norm(second['recovery_reference']['velocity_m_s'][:2]) == pytest.approx(.15)
    assert second['recovery_reference']['velocity_m_s'][2] == pytest.approx(
        first['recovery_reference']['velocity_m_s'][2])


@pytest.mark.parametrize('fault', ['translation', 'impact'])
def test_direct_recovery_refuses_unqualified_inputs_without_advancing_actuators(monkeypatch, fault):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch, controller='approach_tracker')
    activation = runtime.tracker.expected_activation.copy()
    if fault == 'translation':
        view['translation_valid'] = False
        reason = 'DIRECT_TRACKER_VALID_ESTIMATE_REQUIRED'
    else:
        deliver_scheduled_impact(runtime, view)
        reason = 'DIRECT_TRACKER_EVENT_BRANCH_NOT_QUALIFIED'
    with pytest.raises(RuntimeError, match=reason):
        runtime.update(.22, geometry)
    np.testing.assert_array_equal(runtime.tracker.expected_activation, activation)


def deliver_scheduled_impact(runtime, view):
    runtime.receive([dict(kind='impact', acquisition_s=.21, delivery_s=.22,
        value=dict(lower_s=.205, upper_s=.21), source='TRUTH_GENERATED_SYNTHETIC',
        valid=True, clipped=False)])
    view.update(translation_valid=False, epoch=1)


def test_direct_event_before_scheduled_release_cancels_translation_and_preserves_history(monkeypatch):
    from copy import deepcopy
    runtime, view, geometry = scheduled_event_fixture(
        monkeypatch, controller='approach_tracker', event_recovery=True)
    # Isolate the previously unsupported entry with a retained nonzero tracker
    # history. This fixture is not evidence of a physical approach seam.
    runtime.scheduled_release_since = runtime.release_effective_s = None
    runtime.last_scheduled_reference_offsets = None
    runtime.previous_recovery_acceleration = None
    runtime.reference.contact_preview['time_s'] = .5
    runtime.tracker.reference_rate[:] = [.7, -.3, .1]
    deliver_scheduled_impact(runtime, view)
    first = deepcopy(runtime)
    second = deepcopy(runtime)
    view.update(position=[100., -50., 20.], velocity=[9., 8., 7.])
    action_a, motors_a, diag_a = first.update(.22, geometry)
    view.update(position=[-30., 40., 10.], velocity=[-4., 3., -2.])
    action_b, motors_b, diag_b = second.update(.22, geometry)
    np.testing.assert_array_equal(motors_a, motors_b)
    np.testing.assert_array_equal(action_a.body_rates_flu_rad_s, action_b.body_rates_flu_rad_s)
    assert action_a.collective_force_N == action_b.collective_force_N
    assert np.linalg.norm(first.tracker.reference_rate) > 0.
    assert first.release_initial_velocity is None
    assert first.release_effective_s == .21
    assert first.trigger_kind == 'SYNTHETIC_IMU_EVENT_CONFIGURED_DIRECT_RECOVERY'
    assert not first.scheduled_event_splice_checked
    assert diag_a['scheduled_event_initialization']['same_state_reference_splice_passed'] is None
    assert diag_a['scheduled_event_initialization']['provisional_deadline_s'] == pytest.approx(.26)
    assert diag_a['direct_recovery_tracker']['translation_feedback'] == 'DISABLED_PENDING_POST_EVENT_CAPTURE'
    assert not diag_b['incremental_leveling']['admissible_rotation']
    expected = runtime.tracker.expected_activation + (1.-runtime.tracker.activation_decay)*(
        motors_a-runtime.tracker.expected_activation)
    np.testing.assert_allclose(first.tracker.expected_activation, expected, atol=1e-15, rtol=0.)


def deliver_raw_translation(runtime, view, *, acquired, delivered, velocity):
    runtime.receive([dict(kind='external', acquisition_s=acquired, delivery_s=delivered,
        value=dict(position_m=view['position'], velocity_m_s=velocity),
        source='TRUTH_GENERATED_SYNTHETIC', valid=True, clipped=False)])
    view['translation_valid'] = True


def assert_configured_release_and_motor_seam(runtime, view, now, geometry):
    """Compare both paths at identical state and reconstructed motor history."""
    from copy import deepcopy
    from rm27_contact_physics.model import VehicleEstimate
    from rm27_non_rl.asm2_contact_control import scheduled_recovery_reference, feedback
    state = VehicleEstimate(np.asarray(view['position']), np.asarray(view['velocity']),
        np.eye(3), np.zeros(3), now, 'SOFTWARE_FIXTURE')
    expected = scheduled_recovery_reference(state, runtime.normal, .025, state.velocity, 6.)
    same_history = deepcopy(runtime.tracker)
    if runtime.recovery_controller == 'approach_tracker':
        from rm27_non_rl.asm2_contact_control import LocalRecoveryReference
        same_history.normal_feedback_active = False
        expected_action, expected_motors, _ = same_history.command(
            state, LocalRecoveryReference(now, expected), now, translation_gains=(0., 0.))
    else:
        expected_action, _ = feedback(state, expected, runtime.metadata['mass_kg'],
                                      4*runtime.metadata['max_rotor_thrust_N'], runtime.config)
        expected_motors, _ = same_history.recovery_motor_command(state, expected_action)
    action, motors, diagnostic = runtime.update(now, geometry)
    actual = diagnostic['recovery_reference']
    for name, value in zip(('position_m', 'velocity_m_s', 'acceleration_m_s2'), expected):
        np.testing.assert_allclose(actual[name], value, atol=1e-8, rtol=0.)
    np.testing.assert_allclose(diagnostic['recovery_reference_derivative']['jerk_m_s3'],
                               expected[3], atol=1e-8, rtol=0.)
    np.testing.assert_allclose(action.body_rates_flu_rad_s,
                               expected_action.body_rates_flu_rad_s, atol=1e-5, rtol=0.)
    assert action.collective_force_N == pytest.approx(expected_action.collective_force_N, abs=1e-5)
    np.testing.assert_allclose(motors, expected_motors, atol=1e-5, rtol=0.)
    np.testing.assert_allclose(runtime.tracker.expected_activation, same_history.expected_activation,
                               atol=1e-12, rtol=0.)
    return diagnostic


def test_scheduled_late_impact_revokes_anchor_without_changing_release_or_motor_history(monkeypatch):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch)
    assert runtime.release_initial_velocity is not None
    original_clock, first_command = runtime.release_effective_s, runtime.first_recovery_command
    deliver_scheduled_impact(runtime, view)
    diagnostic = assert_configured_release_and_motor_seam(runtime, view, .22, geometry)
    assert runtime.release_initial_velocity is None
    assert runtime.trigger_kind == 'REFERENCE_SCHEDULE_THEN_SYNTHETIC_IMU_EVENT'
    assert runtime.phase == 'MODEL_NORMAL_RELEASE_WAIT_TRANSLATION'
    assert runtime.scheduled_event_splice_checked
    assert runtime.release_effective_s == original_clock and runtime.first_recovery_command == first_command
    assert diagnostic['scheduled_event_initialization']['anchor_velocity_m_s'] is None
    assert diagnostic['scheduled_event_initialization']['provisional_deadline_s'] == pytest.approx(.26)
    assert not diagnostic['incremental_leveling']['admissible_rotation']


@pytest.mark.parametrize('acquired, classification', [
    (.200, 'PRE_EVENT'), (.205, 'AMBIGUOUS_EVENT_INTERVAL'),
    (.207, 'AMBIGUOUS_EVENT_INTERVAL'), (.210, 'AMBIGUOUS_EVENT_INTERVAL'),
])
@pytest.mark.parametrize('already_available', [False, True])
@pytest.mark.parametrize('controller', ['feedback', 'approach_tracker'])
def test_scheduled_event_does_not_promote_pre_or_ambiguous_raw_capture(monkeypatch, acquired,
                                                                    classification, already_available, controller):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch, controller=controller,
        event_recovery=controller=='approach_tracker')
    if already_available:
        deliver_raw_translation(runtime, view, acquired=acquired, delivered=.215, velocity=[9., 8., 7.])
        runtime.update(.215, geometry)
    deliver_scheduled_impact(runtime, view)
    runtime.update(.22, geometry)
    # Deliberately optimistic channel validity cannot override raw acquisition.
    if not already_available:
        deliver_raw_translation(runtime, view, acquired=acquired, delivered=.235, velocity=[9., 8., 7.])
    view['translation_valid'] = True
    diagnostic = assert_configured_release_and_motor_seam(runtime, view, .235, geometry)
    status = diagnostic['scheduled_event_initialization']
    if already_available:
        assert status['latest_translation']['event_applicability'] == classification
    else:
        # Real SensorEstimator ingestion already rejects arrivals behind its
        # event barrier. Do not pretend this path reached the second guard.
        assert status['latest_translation'] is None
        assert runtime.estimator.rejections[-1]['reason'] == 'PRE_IMPACT_OR_REINITIALIZATION_EXTERNAL'
    assert status['anchor_velocity_m_s'] is None and runtime.release_initial_velocity is None


@pytest.mark.parametrize('controller', ['feedback', 'approach_tracker'])
def test_scheduled_event_raw_adoption_is_continuous_once_and_uses_separate_initialization_clock(monkeypatch, controller):
    from rm27_contact_physics.model import VehicleEstimate
    from rm27_non_rl.asm2_contact_control import clearance_limited_recovery
    runtime, view, geometry = scheduled_event_fixture(monkeypatch, controller=controller,
        event_recovery=controller=='approach_tracker')
    deliver_scheduled_impact(runtime, view)
    runtime.update(.22, geometry)
    view.update(position=[-.2, 0., .3], velocity=[-.15, .01, .06])
    raw = [-.21, .032, .054]
    deliver_raw_translation(runtime, view, acquired=.225, delivered=.24, velocity=raw)
    diagnostic = assert_configured_release_and_motor_seam(runtime, view, .24, geometry)
    status = diagnostic['scheduled_event_initialization']
    assert status['anchor_acquisition_s'] == .225 and status['anchor_adoption_s'] == .24
    assert status['velocity_initialization_elapsed_s'] == 0.
    assert status['target_schedule_reference_s'] == .2
    assert runtime.recovery_blend_weight == 0.
    np.testing.assert_array_equal(runtime.release_initial_velocity, raw)
    # A later sample updates normal feedback but never restarts the anchor.
    deliver_raw_translation(runtime, view, acquired=.23, delivered=.245, velocity=[-.5, 0., .1])
    _, _, diagnostic = runtime.update(.245, geometry)
    assert len(diagnostic['scheduled_event_initialization']['transitions']) == 1
    np.testing.assert_array_equal(runtime.release_initial_velocity, raw)
    state = VehicleEstimate(np.asarray(view['position']), np.asarray(view['velocity']),
        np.eye(3), np.zeros(3), .245, 'SOFTWARE_FIXTURE')
    expected, weight, _ = clearance_limited_recovery(state, runtime.center, runtime.normal, geometry,
        .045, np.asarray(raw), 0., .005, .005, 6., initialization_elapsed=.005)
    assert weight > 0. and runtime.recovery_blend_weight == weight
    np.testing.assert_allclose(diagnostic['recovery_reference']['velocity_m_s'], expected[1], atol=1e-12)


@pytest.mark.parametrize('controller', ['feedback', 'approach_tracker'])
def test_scheduled_event_timeout_stays_at_event_upper_not_delivery(monkeypatch, controller):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch, controller=controller,
        event_recovery=controller=='approach_tracker')
    deliver_scheduled_impact(runtime, view)
    runtime.update(.22, geometry)
    runtime.update(.255, geometry)
    with pytest.raises(RuntimeError, match='POST_IMPACT_TRANSLATION_UNAVAILABLE'):
        runtime.update(.26, geometry)
    assert runtime.release_initial_velocity is None


@pytest.mark.parametrize('controller', ['feedback', 'approach_tracker'])
def test_scheduled_event_fresh_anchor_at_original_deadline_is_accepted(monkeypatch, controller):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch, controller=controller,
        event_recovery=controller=='approach_tracker')
    deliver_scheduled_impact(runtime, view)
    runtime.update(.22, geometry)
    deliver_raw_translation(runtime, view, acquired=.245, delivered=.26, velocity=[-.12, 0., .03])
    diagnostic = assert_configured_release_and_motor_seam(runtime, view, .26, geometry)
    assert diagnostic['scheduled_event_initialization']['anchor_adoption_s'] == .26


@pytest.mark.parametrize('incremental, clear', [(False, False), (True, True)])
def test_scheduled_event_unsupported_executor_or_already_leveling_rejects_without_old_anchor(monkeypatch,
                                                                                         incremental, clear):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch, incremental=incremental, clear=clear)
    if clear:
        assert runtime.recovery_blend_weight > 0.
    deliver_scheduled_impact(runtime, view)
    with pytest.raises(RuntimeError, match='POST_IMPACT_SCHEDULED_SPLICE_UNSUPPORTED'):
        runtime.update(.22, geometry)
    assert runtime.event is not None and runtime.release_initial_velocity is None
    assert not runtime.scheduled_event_splice_checked


def test_scheduled_event_post_anchor_gap_does_not_reuse_untrusted_translation(monkeypatch):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch)
    deliver_scheduled_impact(runtime, view)
    runtime.update(.22, geometry)
    deliver_raw_translation(runtime, view, acquired=.225, delivered=.24, velocity=[-.12, 0., .03])
    runtime.update(.24, geometry)
    view['translation_valid'] = False
    with pytest.raises(RuntimeError, match='POST_IMPACT_TRANSLATION_UNAVAILABLE'):
        runtime.update(.245, geometry)


def test_scheduled_event_return_to_zero_weight_does_not_erase_prior_leveling(monkeypatch):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch, clear=True)
    assert runtime.recovery_blend_weight > 0. and runtime.scheduled_leveling_started
    view['position'] = [0., 0., 0.]
    runtime.update(.215, geometry)
    runtime.update(.22, geometry)
    assert runtime.recovery_blend_weight == 0. and runtime.scheduled_leveling_started
    runtime.receive([dict(kind='impact', acquisition_s=.225, delivery_s=.235,
        value=dict(lower_s=.220, upper_s=.225), source='TRUTH_GENERATED_SYNTHETIC',
        valid=True, clipped=False)])
    view.update(translation_valid=False, epoch=1)
    with pytest.raises(RuntimeError, match='POST_IMPACT_SCHEDULED_SPLICE_UNSUPPORTED'):
        runtime.update(.235, geometry)
    assert runtime.release_initial_velocity is None


def test_scheduled_event_reference_mismatch_reaches_original_continuity_refusal(monkeypatch):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch)
    runtime.last_scheduled_reference_offsets[2][0] += .01
    deliver_scheduled_impact(runtime, view)
    with pytest.raises(RuntimeError, match='POST_IMPACT_SCHEDULED_REFERENCE_DISCONTINUITY'):
        runtime.update(.22, geometry)
    assert runtime.release_initial_velocity is None
    assert not runtime.scheduled_event_splice_checked


def test_scheduled_event_geometry_still_blocks_leveling_after_valid_anchor(monkeypatch):
    runtime, view, geometry = scheduled_event_fixture(monkeypatch)
    deliver_scheduled_impact(runtime, view)
    runtime.update(.22, geometry)
    deliver_raw_translation(runtime, view, acquired=.225, delivered=.24, velocity=[-.12, 0., .03])
    runtime.update(.24, geometry)
    _, _, diagnostic = runtime.update(.245, geometry)
    assert runtime.recovery_blend_weight == 0.
    assert not diagnostic['incremental_leveling']['admissible_rotation']
    assert diagnostic['incremental_leveling']['normal_release_fallback']


def test_recovery_initialization_clock_does_not_shift_original_retreat_target():
    from rm27_contact_physics.model import VehicleEstimate
    from rm27_non_rl.asm2_contact_control import recovery_reference
    state = VehicleEstimate(np.zeros(3), np.zeros(3), np.eye(3), np.zeros(3), 1., 'SOFTWARE_FIXTURE')
    normal, anchor = np.array([-.6, 0., .8]), np.array([-.12, .01, .03])
    # Default is exactly the historical formula; optional clock changes only
    # velocity initialization, while the .30/.08 target schedule still expires.
    default = recovery_reference(state, normal, .05, anchor)
    explicit = recovery_reference(state, normal, .05, anchor, initialization_elapsed=.05)
    for a, b in zip(default, explicit):
        np.testing.assert_array_equal(a, b)
    initial = recovery_reference(state, normal, 1.3, anchor, initialization_elapsed=0.)
    np.testing.assert_array_equal(initial[1], anchor)
    complete = recovery_reference(state, normal, 1.3, anchor, initialization_elapsed=.3)
    np.testing.assert_array_equal(complete[1], np.zeros(3))


def test_autonomous_replanning_waits_for_parent_blend_and_respects_commit(monkeypatch):
    from types import SimpleNamespace
    from rm27_contact_physics.control import motor_mixer, Septic
    from rm27_non_rl import asm2_integrated
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_sim.experiments.asm2_contact import DEFAULT_CONFIG
    config = json.loads(DEFAULT_CONFIG.read_text())
    config['guidance'] = {'enabled_fixture': True}
    metadata = dict(mass_kg=.142, max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.eye(3)*.0001, mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013),
        rate_gain_per_s=17., motor_time_constant_s=.04, hover_motor_thrust_N=[.348255]*4)
    runtime = asm2_integrated.FlightRuntime(metadata,
        {'armor_normal': [0., 0., 1.], 'armor_surface_center_m': [0., 0., 0.]}, config,
        clearance=SimpleNamespace(check=lambda *args: (True, None)))
    runtime.alignment = {'evidence': 'fabricated software fixture'}
    zeros = np.zeros(3)
    boundary = (np.array([.1, 0., .3]), zeros, zeros, zeros)
    hold = Reference(Septic(boundary, boundary, 2.), -.1)
    runtime.reference = Reference(Septic(boundary, boundary, 1.1), 0., previous=hold,
        blend=.5, blend_delay_s=.005, contact_preview={'time_s': 1.1})
    runtime.guidance.last_command = np.array(metadata['hover_motor_thrust_N'])
    def estimate(now):
        return dict(time_s=now, epoch_id=0, world_alignment_observed=True,
            position_m=boundary[0].tolist(), velocity_m_s=zeros.tolist(),
            rotation_body_to_local=np.eye(3).tolist(), angular_velocity_body_rad_s=zeros.tolist(),
            channels={name: dict(acquisition_s=now, delivery_s=now, valid=True)
                      for name in ('position', 'velocity', 'attitude', 'body_rate')})
    monkeypatch.setattr(runtime.estimator, 'estimate', estimate)
    queries = []
    def candidate(observation, config, geometry, tracker, previous, **kwargs):
        queries.append(observation.vehicle.timestamp)
        return Reference(Septic(boundary, boundary, 1.1), observation.vehicle.timestamp,
            previous=previous, blend=.5, blend_delay_s=.005, contact_preview={'time_s': 1.36})
    monkeypatch.setattr(asm2_integrated, 'plan_reference', candidate)
    runtime.update(.2, None)
    assert queries == []
    assert runtime.pending_reference is None
    runtime.update(.5, None)
    assert queries == [.56]
    assert runtime.pending_reference is not None
    runtime.update(.56, None)
    assert runtime.reference.start == .56
    assert runtime.replans[-1]['status'] == 'APPLIED'
    runtime.next_plan = 0.
    runtime.update(runtime.reference.end-.2, None)
    assert queries == [.56]


def packet(kind, t, value, delay=0.):
    return dict(kind=kind, acquisition_s=t, delivery_s=t+delay, value=value,
                source='TRUTH_GENERATED_SYNTHETIC', valid=True, clipped=False)


def test_offline_namespaces_cannot_enter_runtime_projection():
    item = packet('gyro', 0., [0., 0., 0.])
    poisoned = dict(item, ground_truth={'rotation': np.eye(3).tolist()}, phase='POST_CONTACT')
    assert runtime_packet(item) == runtime_packet(poisoned)


def test_sensor_only_replay_outputs_full_state_with_explicit_unobserved_alignment(tmp_path):
    packets = []
    for k in range(21):
        t = k*.001
        packets.extend([packet('gyro', t, [0., 0., 0.]), packet('accel', t, [0., 0., 9.81])])
    packets.append(packet('external', 0., {'position_m': [1., 0., 1.], 'velocity_m_s': [0., 0., 0.]}, .015))
    sensor_file = tmp_path/'sensors.jsonl.gz'
    with gzip.open(sensor_file, 'wt') as stream:
        for item in reversed(packets):
            stream.write(json.dumps(item)+'\n')
    output = tmp_path/'replay'
    result = run(sensor_file, output)
    rows = read_lines(output/'estimates.jsonl.gz')
    assert result['emits_commands'] is False
    assert result['recovery_modes_eligible'] == 0
    assert result['covariance'] is None
    assert rows[-1]['estimate']['position_m'][0] > 0.1  # Real measurement correction.
    assert rows[0]['estimate']['position_m'][0] == 0.  # No future measurement use.
    assert np.asarray(rows[-1]['estimate']['rotation_body_to_local']).shape == (3, 3)
    assert not rows[-1]['estimate']['channels']['attitude']['valid']
    assert 'INITIAL_ALIGNMENT_NOT_OBSERVED' in rows[-1]['estimate']['channels']['attitude']['reasons']
    provenance = json.loads((output/'provenance.json').read_text())
    assert provenance['truth_input'] is False
    assert provenance['runtime_input_only'] == str(sensor_file)


def test_imu_only_cannot_copy_external_measurements(tmp_path):
    packets = []
    for t in (0., .005, .010, .015, .020):
        packets.extend([packet('gyro', t, [0., 0., 0.]),packet('accel', t, [0., 0., 9.81])])
    packets.append(packet('external', 0., {'position_m': [10., 10., 10.], 'velocity_m_s': [5., 5., 5.]}))
    path = tmp_path/'sensors.jsonl.gz'
    with gzip.open(path, 'wt') as stream:
        for item in packets:
            stream.write(json.dumps(item)+'\n')
    out = tmp_path/'imu_only'
    run(path, out, mode='imu_only')
    estimate = read_lines(out/'estimates.jsonl.gz')[-1]['estimate']
    assert np.allclose(estimate['position_m'], 0.)
    assert not estimate['channels']['velocity']['valid']


def test_invalid_impact_cannot_open_supervisor_epoch(tmp_path):
    packets=[]
    for t in (0.,.005,.010):
        packets.extend([packet('gyro',t,[0.,0.,0.]),packet('accel',t,[0.,0.,9.81])])
    invalid=packet('impact',.005,{'lower_s':0.,'upper_s':.005})
    invalid['valid']=False
    packets.append(invalid)
    sensor=tmp_path/'sensors.jsonl.gz'
    with gzip.open(sensor,'wt') as stream:
        for p in packets:stream.write(json.dumps(p)+'\n')
    out=tmp_path/'replay'
    run(sensor,out)
    for row in read_lines(out/'estimates.jsonl.gz'):
        assert row['estimate']['epoch_id']==0
        assert row['passive_supervisor']['epoch_id']==0


def test_passive_adapter_uses_declared_integer_clock_without_mutating_raw_times():
    from rm27_non_rl.asm2_estimation_replay import supervisor_samples
    from rm27_non_rl.asm2_estimation_integrity import CapabilitySupervisor
    raw=.30000000000000004
    missing={'acquisition_s':None,'delivery_s':None}
    estimate={'epoch_id':0,'channels':{n:dict(missing) for n in ('attitude','position','velocity')},
              'angular_velocity_body_rad_s':[0.,0.,0.]}
    estimate['channels']['body_rate']={'acquisition_s':raw,'delivery_s':raw,'represented_s':raw,
                                     'valid':True,'frame':'body_FLU'}
    samples=supervisor_samples(estimate,{'imu_max_age_s':.01,'external_max_age_s':.05})
    result=CapabilitySupervisor().evaluate(now=.3,samples=samples)
    assert result.capabilities['body_rate'].usable
    assert not result.capabilities['body_rate'].trusted
    assert estimate['channels']['body_rate']['acquisition_s']==raw


def continuation_fixture(monkeypatch, *, observer=False):
    from rm27_non_rl.continuation import PostRecoveryContinuation
    runtime, view, geometry = scheduled_event_fixture(
        monkeypatch, controller='approach_tracker', clear=True, continuation_observer=observer)
    view['velocity'] = [0., 0., 0.]
    runtime.config['post_recovery_continuation'] = dict(
        displacement_m=.04, duration_s=1., hold_s=1., settling_s=1., target_tolerance_m=.01)
    runtime.continuation = PostRecoveryContinuation(runtime.config)
    original = runtime.estimator.estimate
    def estimate(now):
        # This fixture supplies handmade estimates instead of invoking the real
        # estimator; retain its runtime clock for the real activation guard.
        if observer:
            runtime.estimator._now = round(now*1e9)
        result = original(now)
        for name, channel in result['channels'].items():
            channel.update(epoch_id=result['epoch_id'], represented_s=now,
                           held_context_valid_through_ns=round((now+.005)*1e9))
        # A delivered raw gyro sample retains its real sample clock.
        result['channels']['body_rate'].update(acquisition_s=now-.001,
                                              represented_s=now-.001)
        return result
    monkeypatch.setattr(runtime.estimator, 'estimate', estimate)
    runtime.continuation_clearance = object()
    runtime.record_issued_motors(.2, runtime.tracker.expected_activation)
    return runtime, view, geometry


@pytest.mark.parametrize('accepted', [False, True])
def test_paired_translation_activates_after_successful_dispatch_without_changing_first_command(
        monkeypatch, accepted):
    ordinary, _, geometry = continuation_fixture(monkeypatch)
    candidate, _, _ = continuation_fixture(monkeypatch, observer=True)
    identities = id(candidate.estimator), id(candidate.tracker)
    for runtime in (ordinary, candidate):
        monkeypatch.setattr(runtime.continuation, 'qualify', lambda *a: (
            accepted, dict(reason=None if accepted else 'DECLARED_REJECTION')))
        runtime.update(1.5, geometry)
        if accepted:
            runtime.update(2.5, geometry)
        else:
            with pytest.raises(RuntimeError, match='CONTINUATION_PROPOSAL_DECLARED_REJECTION'):
                runtime.update(2.5, geometry)
    assert candidate.estimator.paired_translation_activation_ns is None
    if not accepted:
        assert candidate.continuation.reference is None
        assert candidate.continuation.events[-1]['status'] == 'REJECTED'
        return
    start = candidate.continuation.pending.start
    assert start == ordinary.continuation.pending.start
    old_action, old_motors, _ = ordinary.update(start, geometry)
    new_action, new_motors, diagnostic = candidate.update(start, geometry)
    assert candidate.estimator.paired_translation_activation_ns == round(start*1e9)
    assert candidate.continuation.adopted_at == start
    np.testing.assert_array_equal(old_motors, new_motors)
    np.testing.assert_array_equal(old_action.body_rates_flu_rad_s, new_action.body_rates_flu_rad_s)
    assert old_action.collective_force_N == new_action.collective_force_N
    assert identities == (id(candidate.estimator), id(candidate.tracker))
    assert diagnostic['continuation_translation_observer']['uncertainty'] == 'UNKNOWN_NOT_CALIBRATED'
    # A subsequent successful update keeps the original boundary, not rearming.
    candidate.update(start+.005, geometry)
    assert candidate.estimator.paired_translation_activation_ns == round(start*1e9)


@pytest.mark.parametrize('failure', ['application', 'dispatch_deadline'])
def test_paired_translation_does_not_arm_on_failed_application_or_late_dispatch(monkeypatch, failure):
    import rm27_non_rl.asm2_integrated as module
    runtime, _, geometry = continuation_fixture(monkeypatch, observer=True)
    monkeypatch.setattr(runtime.continuation, 'qualify', lambda *a: (True, dict(reason=None)))
    runtime.update(1.5, geometry)
    runtime.update(2.5, geometry)
    start = runtime.continuation.pending.start
    if failure == 'application':
        monkeypatch.setattr(runtime.continuation, 'qualify', lambda *a: (
            False, dict(reason='DECLARED_APPLICATION_REJECTION')))
        reason = 'CONTINUATION_APPLICATION_DECLARED_APPLICATION_REJECTION'
    else:
        real_clock, command = module.time.perf_counter, runtime.tracker.command
        extra_cost = [0.]
        monkeypatch.setattr(module.time, 'perf_counter', lambda: real_clock()+extra_cost[0])
        def delayed_command(*args, **kwargs):
            result = command(*args, **kwargs)
            extra_cost[0] += .04  # Deterministic compute-cost seam; no sleep.
            return result
        monkeypatch.setattr(runtime.tracker, 'command', delayed_command)
        reason = 'CONTINUATION_DISPATCH_SOLVER_DEADLINE'
    with pytest.raises(RuntimeError, match=reason):
        runtime.update(start, geometry)
    assert runtime.estimator.paired_translation_activation_ns is None
    if failure == 'dispatch_deadline':
        assert runtime.continuation.adopted_at == start


def test_continuation_readiness_requires_channel_clocks_validity_and_epoch(monkeypatch):
    from rm27_contact_physics.model import TargetState, VehicleEstimate
    from rm27_non_rl.asm2_contact_control import Observation
    runtime, _, geometry = continuation_fixture(monkeypatch)
    extension = runtime.continuation
    def sample(now):
        estimate = runtime.estimator.estimate(now)
        state = VehicleEstimate(np.array(estimate['position_m']), np.zeros(3), np.eye(3),
            np.zeros(3), now)
        target = TargetState(runtime.center, runtime.normal, np.zeros((3, 3)), now)
        return Observation(state, target), estimate
    observation, estimate = sample(2.)
    assert extension.eligible(observation, estimate, geometry, position_hold=True)[0]
    estimate['channels']['position']['represented_s'] -= .001
    assert not extension.eligible(observation, estimate, geometry, position_hold=True)[0]
    observation, estimate = sample(2.)
    estimate['channels']['body_rate']['represented_s'] = 2.001
    assert not extension.eligible(observation, estimate, geometry, position_hold=True)[0]
    observation, estimate = sample(2.)
    extension.update(observation, estimate, 'POSITION_HOLD', observation.vehicle.position,
                     runtime.tracker, runtime.last_issued_motors, geometry, object())
    observation, estimate = sample(2.5)
    estimate['channels']['velocity']['valid'] = False
    extension.update(observation, estimate, 'POSITION_HOLD', observation.vehicle.position,
                     runtime.tracker, runtime.last_issued_motors, geometry, object())
    assert extension.ready_since is None
    observation, estimate = sample(2.6)
    estimate['epoch_id'] = 1
    for channel in estimate['channels'].values():
        channel['epoch_id'] = 1
    extension.update(observation, estimate, 'POSITION_HOLD', observation.vehicle.position,
                     runtime.tracker, runtime.last_issued_motors, geometry, object())
    assert extension.ready_since == 2.6


@pytest.mark.parametrize('stronger_feedback', [False, True, 'integral'])
def test_continuation_executes_exact_analytic_reference_without_reset(monkeypatch, stronger_feedback):
    from rm27_non_rl.asm2_contact_control import ApproachTracker
    from rm27_non_rl.asm2_guidance import continuous
    runtime, _, geometry = continuation_fixture(monkeypatch)
    if stronger_feedback:
        from rm27_non_rl.continuation import PostRecoveryContinuation
        runtime.config['post_recovery_continuation']['tracking_gains'] = dict(kp=18., kv=8., ramp_s=.5)
        if stronger_feedback == 'integral':
            runtime.config['post_recovery_continuation']['integral_feedback'] = dict(
                gain_per_s3=12., maximum_accel_m_s2=.15)
        runtime.continuation = PostRecoveryContinuation(runtime.config)
    extension = runtime.continuation
    # Qualifier contract is tested separately; isolate live adoption and commands.
    monkeypatch.setattr(extension, 'qualify', lambda *a: (True, dict(reason=None)))
    seen = []
    original = ApproachTracker.command
    def command(tracker, state, reference, now, **kw):
        seen.append((tracker, reference, now, kw))
        return original(tracker, state, reference, now, **kw)
    monkeypatch.setattr(ApproachTracker, 'command', command)
    tracker_id, estimator_id = id(runtime.tracker), id(runtime.estimator)
    runtime.update(1.5, geometry)
    assert extension.ready_since == 1.5
    runtime.update(2.5, geometry)
    assert extension.pending is not None
    start = extension.pending.start
    # Same state/history must give the same first command on the real tracker.
    from rm27_contact_physics.model import VehicleEstimate
    state = VehicleEstimate(runtime.hold_position+np.array([.004, -.009, .001]),
                            np.array([.01, -.01, .005]), np.eye(3), np.zeros(3), start)
    from copy import deepcopy
    parent_tracker = deepcopy(runtime.tracker)
    parent_tracker.translation_gains = np.array([6., 4.])
    assert continuous(extension.parent, extension.pending, start, parent_tracker, state)
    # Compare the actual inherited gain policy with the successor, including
    # nonzero tracking error: identical references alone cannot catch a gain jump.
    old_action, old_motors, _ = deepcopy(runtime.tracker).command(
        state, extension.parent, start, translation_gains=(6., 4.))
    new_action, new_motors, _ = deepcopy(runtime.tracker).command(
        state, extension.pending, start, translation_gains=extension.tracking_gains(start),
        **(dict(force_bias_m_s2=np.zeros(3)) if stronger_feedback == 'integral' else {}))
    np.testing.assert_array_equal(old_motors, new_motors)
    np.testing.assert_array_equal(old_action.body_rates_flu_rad_s, new_action.body_rates_flu_rad_s)
    runtime.update(start, geometry)
    assert extension.reference is seen[-1][1]
    assert seen[-1][3]['translation_gains'] == (6., 4.)
    if stronger_feedback == 'integral':
        np.testing.assert_array_equal(seen[-1][3]['force_bias_m_s2'], np.zeros(3))
    assert runtime.phase == 'POST_RECOVERY_CONTINUATION'
    now = start+.5
    if stronger_feedback == 'integral':
        for tick in range(1, 100):
            runtime.update(start+tick*runtime.config['control_dt_s'], geometry)
    _, _, diagnostic = runtime.update(now, geometry)
    assert seen[-1][3]['translation_gains'] == ((18., 8.) if stronger_feedback else (6., 4.))
    np.testing.assert_array_equal(diagnostic['recovery_reference_derivative']['jerk_m_s3'],
                                  extension.reference.at(now)[3])
    assert diagnostic['recovery_reference_derivative']['method'] == 'ANALYTIC_BOUNDED_CONTINUATION'
    assert id(runtime.tracker) == tracker_id and id(runtime.estimator) == estimator_id
    assert not extension.completed
    with pytest.raises(RuntimeError, match='DOMAIN_EXPIRED'):
        runtime.update(extension.reference.end, geometry)


@pytest.mark.parametrize('gains', [dict(kp=0., kv=8., ramp_s=.5),
    dict(kp=18., kv=float('nan'), ramp_s=.5), dict(kp=18., kv=8., ramp_s=0.)])
def test_continuation_rejects_invalid_tracking_gain_schedule(monkeypatch, gains):
    from rm27_non_rl.continuation import PostRecoveryContinuation
    runtime, _, _ = continuation_fixture(monkeypatch)
    runtime.config['post_recovery_continuation']['tracking_gains'] = gains
    with pytest.raises(ValueError, match='INVALID_CONTINUATION_TRACKING_GAINS'):
        PostRecoveryContinuation(runtime.config)


def test_continuation_integral_is_bounded_causal_and_uses_issued_clipping(monkeypatch):
    from rm27_non_rl.continuation import PostRecoveryContinuation
    from rm27_non_rl.asm2_integrated import LocalRecoveryReference
    from rm27_contact_physics.model import VehicleEstimate
    from dataclasses import replace
    runtime, _, _ = continuation_fixture(monkeypatch)
    runtime.config['post_recovery_continuation']['integral_feedback'] = dict(
        gain_per_s3=12., maximum_accel_m_s2=.15)
    extension = PostRecoveryContinuation(runtime.config)
    zeros = np.zeros(3)
    extension.reference = LocalRecoveryReference(2., (zeros, zeros, zeros, zeros))
    state = VehicleEstimate(np.array([0., -.01, 0.]), zeros, np.eye(3), zeros, 2.)
    np.testing.assert_array_equal(extension.feedback_bias(state), zeros)
    state = replace(state, timestamp=2.005)
    bias = extension.feedback_bias(state)
    assert 0. < bias[1] < .15
    extension.last_command_clipped = True
    state = replace(state, timestamp=2.010)
    np.testing.assert_array_equal(extension.feedback_bias(state), bias)
    assert extension.diagnostic['integral_feedback']['frozen_after_issued_clipping']
    # A saturated command may still unwind the stored bias.
    state = replace(state, position=np.array([0., .04, 0.]), timestamp=2.015)
    assert np.linalg.norm(extension.feedback_bias(state)) < np.linalg.norm(bias)
    extension.last_command_clipped = False
    for tick in range(4, 200):
        state = replace(state, timestamp=2.+tick*.005)
        assert np.linalg.norm(extension.feedback_bias(state)) <= .15+1e-15
    assert extension.diagnostic['integral_feedback']['norm_limited']
    with pytest.raises(RuntimeError, match='INTEGRAL_CLOCK_GAP'):
        extension.feedback_bias(state)  # duplicate dispatch must not integrate twice


@pytest.mark.parametrize('integral', [dict(gain_per_s3=-1., maximum_accel_m_s2=.15),
    dict(gain_per_s3=12., maximum_accel_m_s2=float('inf'))])
def test_continuation_rejects_invalid_integral(monkeypatch, integral):
    from rm27_non_rl.continuation import PostRecoveryContinuation
    runtime, _, _ = continuation_fixture(monkeypatch)
    runtime.config['post_recovery_continuation']['integral_feedback'] = integral
    with pytest.raises(ValueError, match='INVALID_CONTINUATION_INTEGRAL'):
        PostRecoveryContinuation(runtime.config)


def test_continuation_rejects_late_application_and_epoch_change(monkeypatch):
    for fault in ('late', 'epoch'):
        runtime, view, geometry = continuation_fixture(monkeypatch)
        monkeypatch.setattr(runtime.continuation, 'qualify', lambda *a: (True, {}))
        runtime.update(1.5, geometry)
        runtime.update(2.5, geometry)
        when = runtime.continuation.pending.start
        if fault == 'epoch':
            view['epoch'] += 1
        else:
            when += runtime.config['control_dt_s']
        with pytest.raises(RuntimeError, match='EPOCH_CHANGED|APPLICATION_STATE_OR_EXPIRY'):
            runtime.update(when, geometry)


def test_continuation_qualifier_keeps_model_scene_and_continuity_gates(monkeypatch):
    import rm27_non_rl.continuation as module
    runtime, _, geometry = continuation_fixture(monkeypatch)
    extension = runtime.continuation
    calls = []
    real = extension.qualify
    def qualify(*args):
        calls.append(args)
        return True, {}
    monkeypatch.setattr(extension, 'qualify', qualify)
    runtime.update(1.5, geometry)
    runtime.update(2.5, geometry)
    observation, tracker, activation, _, _ = calls[0]
    runtime.config['green_guidance'] = dict(search=dict(scene_sample_s=.005))
    def feasible(obs, reference, probe, config, supplied, **kw):
        np.testing.assert_array_equal(probe.expected_activation, activation)
        np.testing.assert_array_equal(probe.translation_gains, [6., 4.])
        assert not probe.normal_feedback_active
        return True
    monkeypatch.setattr(module, 'adjustment_feasible', feasible)
    monkeypatch.setattr(module, 'continuous', lambda *a: False)
    class Clear:
        def check(self, *a, **kw):
            assert kw['dt'] == .005
            return True, None
    import time
    passed, checks = real(observation, tracker, activation, Clear(), time.perf_counter()+1.)
    assert not passed and checks['reason'] == 'COMMAND_DISCONTINUITY'
    monkeypatch.setattr(module, 'continuous', lambda *a: True)
    passed, checks = real(observation, tracker, activation, Clear(), time.perf_counter()-1.)
    assert not passed and checks['reason'] == 'SOLVER_DEADLINE'


def test_legacy_completion_frozen_and_post_hold_failures_veto_extension():
    from rm27_non_rl.asm2_integrated import _RecoveryCompletion, _extended_joint_success
    legacy = _RecoveryCompletion()
    legacy.latch(7.4, 8.405, True)
    legacy.latch(10., 11.005, False)
    assert (legacy.since, legacy.end, legacy.recovered) == (7.4, 8.405, True)
    assert _extended_joint_success(True, legacy.recovered, True, None, None, False)
    for failure, forbidden, secondary, complete in (
            ('FLIGHT_ENVELOPE', None, False, True), ('EPISODE_TIMEOUT', None, False, False),
            ('ESTIMATE_UNAVAILABLE', None, False, True), (None, {'time_s': 9.}, False, True),
            (None, None, True, True), (None, None, False, False)):
        assert not _extended_joint_success(True, legacy.recovered, complete,
                                            failure, forbidden, secondary)


@pytest.mark.parametrize('future_ns, expected', [(0, True), (100, False)])
def test_continuation_uses_registered_integer_clocks_for_equal_imu_times(monkeypatch, future_ns, expected):
    from rm27_contact_physics.model import TargetState, VehicleEstimate
    from rm27_non_rl.asm2_contact_control import Observation
    runtime, _, geometry = continuation_fixture(monkeypatch)
    now = 7.84
    estimate = runtime.estimator.estimate(now)
    # Actual native source:7.840000000000001 and rounded control7.84 share a tick.
    for name in ('attitude', 'body_rate'):
        estimate['channels'][name]['acquisition_s'] = np.nextafter(now, np.inf)+future_ns/1e9
    state = VehicleEstimate(np.array(estimate['position_m']), np.zeros(3), np.eye(3),
                            np.zeros(3), now)
    target = TargetState(runtime.center, runtime.normal, np.zeros((3, 3)), now)
    assert runtime.continuation.eligible(Observation(state, target), estimate,
                                         geometry, position_hold=True)[0] == expected


def test_completed_continuation_support_cap_is_opt_in_and_fail_closed(monkeypatch):
    from types import SimpleNamespace
    from rm27_non_rl.continuation import continuation_support_lead, PostRecoveryContinuation

    end = 10.0
    now = 9.996
    assert continuation_support_lead(now, end, .020, completed=False) == .020
    assert continuation_support_lead(now, end, .020, completed=True) == pytest.approx(.004)
    assert continuation_support_lead(end+2.e-9, end, .020, completed=True) == .020
    with pytest.raises(ValueError, match='INVALID_CONTINUATION_SUPPORT_BOUNDARY'):
        continuation_support_lead(now, end, -.001, completed=True)

    runtime, _, _ = continuation_fixture(monkeypatch)
    extension = runtime.continuation
    extension.reference = SimpleNamespace(end=end)
    extension.completed = True
    assert extension.support_lead(now) == .005  # default policy is unchanged
    runtime.config['post_recovery_continuation']['completed_endpoint_hold'] = True
    extension = PostRecoveryContinuation(runtime.config)
    extension.reference = SimpleNamespace(end=end)
    extension.completed = True
    assert extension.support_lead(now) == pytest.approx(.004)
    extension.completed = False
    assert extension.support_lead(now) == .005


def test_snapshot_runtime_sources_skips_file_copies_by_default(tmp_path):
    from rm27_non_rl.asm2_integrated import snapshot_runtime_sources

    hashes = snapshot_runtime_sources(tmp_path)
    assert len(hashes) >= 20
    assert not (tmp_path / 'runtime_sources').exists()

    copied = snapshot_runtime_sources(tmp_path, copy_sources=True)
    assert copied == hashes
    assert (tmp_path / 'runtime_sources' / 'asm2_integrated.py').is_file()

