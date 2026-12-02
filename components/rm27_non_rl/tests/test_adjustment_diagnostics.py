"""Explain the unchanged sampled checker while prohibiting physical integration."""
from copy import deepcopy
from types import SimpleNamespace

import mujoco
import numpy as np
import pytest

from rm27_non_rl import asm2_guidance as guidance
from rm27_non_rl import asm2_contact_control as control


@pytest.fixture(autouse=True)
def no_physical_integration(monkeypatch):
    attempts = []
    def deny(name):
        def call(*args, **kwargs):
            attempts.append(name)
            pytest.fail('CPU diagnostic attempted physical integration: '+name)
        return call
    for name in ('mj_step', 'mj_step1', 'mj_step2', 'mj_Euler',
                 'mj_RungeKutta', 'mj_implicit', 'mj_integratePos'):
        if hasattr(mujoco, name):
            monkeypatch.setattr(mujoco, name, deny(name))
    yield
    assert attempts == []


def tracker_and_state():
    metadata = dict(mass_kg=.142, max_rotor_thrust_N=1.103625,
        inertia_body_kg_m2=np.diag([.00011, .00010, .00018]).tolist(),
        mixer_collective_and_body_torque_per_rotor_N=[
            [1., 1., 1., 1.], [.04, -.04, -.04, .04],
            [-.03, -.03, .03, .03], [.018, -.018, .018, -.018]],
        rate_gain_per_s=17., motor_time_constant_s=.04,
        hover_motor_thrust_N=[.142*9.81/4.]*4)
    config = dict(control_dt_s=.005, maximum_rate_rad_s=6., controller_rate_limit_rad_s=3.2)
    tracker = control.ApproachTracker(metadata, config)
    state = SimpleNamespace(rotation=np.eye(3), omega_body=np.zeros(3))
    return tracker, state


def demand_fixture():
    tracker, state = tracker_and_state()
    times = np.arange(5)*.005
    force = np.tile(control.GRAVITY, (len(times), 1))
    rotation = np.tile(np.eye(3), (len(times), 1, 1))
    rate = np.zeros((len(times), 3))
    return tracker, times, force, rotation, rate, state, tracker.expected_activation.copy()


def call_demand(values, sink=None):
    tracker, *args = values
    return tracker.reference_demand(*args, **({} if sink is None else dict(diagnostic=sink)))


@pytest.mark.parametrize('failure', ['none', 'rate', 'alpha', 'motor_lower', 'motor_upper'])
def test_optional_demand_diagnostics_preserve_original_result_and_tracker(failure):
    values = demand_fixture()
    tracker, times, force, rotation, rate, state, activation = values
    if failure == 'rate': rate[:] = [5.8, 0., 0.]
    elif failure == 'alpha': rate[1:, 0] = .51
    elif failure == 'motor_lower': activation[:] = 1.
    elif failure == 'motor_upper': force[:] = [0., 0., 70.]
    before = deepcopy(tracker.__dict__)
    baseline = call_demand(values)
    sink = dict(stale='MUST_NOT_SURVIVE')
    explained = call_demand(values, sink)
    assert baseline == explained
    assert 'stale' not in sink
    assert sink['status'] == ('PASS' if failure == 'none' else 'FAIL')
    expected = dict(none=None, rate='REFERENCE_RATE', alpha='REFERENCE_ALPHA',
                    motor_lower='MOTOR_LOWER', motor_upper='MOTOR_UPPER')[failure]
    assert sink['first_failed_gate'] == expected
    order = ['REFERENCE_RATE', 'REFERENCE_ALPHA', 'MOTOR_LOWER', 'MOTOR_UPPER']
    if expected is not None:
        for later in order[order.index(expected)+1:]:
            assert sink['gates'][later]['status'] == 'NOT_RUN'
    for name, saved in before.items():
        np.testing.assert_array_equal(tracker.__dict__[name], saved)


@pytest.mark.parametrize('failure', ['rate', 'alpha'])
def test_angular_rejection_never_evaluates_motor_model(monkeypatch, failure):
    values = demand_fixture()
    if failure == 'rate': values[4][:] = [5.8, 0., 0.]
    else: values[4][1:, 0] = .51
    monkeypatch.setattr(control, 'lfilter', lambda *a, **k:pytest.fail('motor model after angular rejection'))
    sink = {}
    assert call_demand(values) is None
    assert call_demand(values, sink) is None
    assert sink['gates']['MOTOR_LOWER']['status'] == 'NOT_RUN'


def test_alpha_diagnostic_uses_original_world_difference_interval():
    values = demand_fixture()
    values[4][1:, 0] = .51
    sink = {}
    assert call_demand(values, sink) is None
    gate = sink['gates']['REFERENCE_ALPHA']
    assert gate['unit'] == 'rad/s^2' and gate['vector_frame'] == 'WORLD'
    assert gate['margin'] < 0.
    assert gate['first_violation']['time_s'] == 0.
    assert gate['first_violation']['interval_start_s'] == 0.
    assert gate['first_violation']['interval_end_s'] == .005
    assert gate['time_semantics'] == 'FINITE_DIFFERENCE_INTERVAL_START'


def test_motor_diagnostic_records_raw_model_first_violation_without_clipping():
    values = demand_fixture()
    values[-1][:] = 1.
    sink = {}
    assert call_demand(values, sink) is None
    gate = sink['gates']['MOTOR_LOWER']
    violation = gate['first_violation']
    assert gate['margin_N'] < 0. and violation['time_s'] == 0.
    assert 0 <= violation['rotor_index'] < 4
    assert violation['raw_command_N'] < 0.
    assert violation['prior_activation_N'] == 1.
    assert violation['desired_force_N'] > 0.
    assert sink['gates']['MOTOR_UPPER']['status'] == 'NOT_RUN'
    assert 'NOT_ISSUED_COMMAND' in gate['evidence']


def test_first_tick_correction_and_activation_source_remain_explicit():
    values = demand_fixture()
    values[-2].omega_body = np.array([.01, .02, .03])
    sink = {}
    assert call_demand(values, sink) is not None
    np.testing.assert_array_equal(sink['first_tick_correction']['actual_body_rate_rad_s'],
                                  values[-2].omega_body)
    assert sink['initial_activation_source'] == 'CALLER_COMMAND_HISTORY_FORECAST'
    without_forecast = (*values[:-1], None)
    assert call_demand(without_forecast, sink) is not None
    assert 'first_tick_correction' not in sink
    assert sink['initial_activation_source'] == 'TRACKER_COMMAND_HISTORY'


def adjustment_fixture():
    tracker, state = tracker_and_state()
    count = int(np.ceil((1.02-1.)/tracker.dt))+1
    arrays = [np.tile([0., 0., 1.], (count, 1)), np.zeros((count, 3)),
              np.zeros((count, 3)), np.zeros((count, 3))]
    ref = SimpleNamespace(start=1., end=1.02, previous=None, blend=0., blend_delay_s=0.,
        samples=lambda times:tuple(array.copy() for array in arrays))
    obs = SimpleNamespace(vehicle=state, target=SimpleNamespace(position=np.zeros(3)))
    config = dict(flight_box_relative_m=[[-1., -1., 0.], [1., 1., 2.]],
                  maximum_speed_m_s=.95, maximum_tilt_deg=46.)
    return obs, ref, tracker, config, tracker.expected_activation.copy(), arrays


@pytest.mark.parametrize('failure', ['none', 'lower', 'upper', 'speed', 'force', 'tilt'])
def test_optional_adjustment_diagnostics_keep_bool_and_short_circuit(monkeypatch, failure):
    obs, ref, tracker, config, activation, arrays = adjustment_fixture()
    if failure == 'lower': arrays[0][-1, 1] = -1.1
    elif failure == 'upper': arrays[0][-1, 0] = 1.1
    elif failure == 'speed': arrays[1][-1, 0] = .82
    elif failure == 'force': arrays[2][-1, 2] = -7.
    elif failure == 'tilt': arrays[2][-1, 0] = 10.
    if failure != 'none':
        monkeypatch.setattr(guidance, '_reference_attitude_and_rate',
            lambda *a, **k:pytest.fail('attitude/model evaluated after envelope rejection'))
    baseline = guidance.adjustment_feasible(obs, ref, tracker, config, activation)
    sink = {}
    explained = guidance.adjustment_feasible(obs, ref, tracker, config, activation, diagnostic=sink)
    assert baseline is explained
    assert explained is (failure == 'none')
    expected = dict(none=None, lower='POSITION_LOWER', upper='POSITION_UPPER',
                    speed='SPEED', force='VERTICAL_FORCE', tilt='TILT')[failure]
    assert sink['first_failed_gate'] == expected
    if expected is not None:
        assert sink['gates'][expected]['first_violation']['time_s'] == 1.02
        assert sink['gates'][expected]['margin'] < 0.
        assert sink['gates']['REFERENCE_DEMAND']['status'] == 'NOT_RUN'
        assert sink['reference_demand']['status'] == 'NOT_RUN'
    else:
        assert sink['status'] == 'PASS' and sink['reference_demand']['status'] == 'PASS'


def test_parent_support_rejection_precedes_sampling_and_other_gates():
    obs, ref, tracker, config, activation, _ = adjustment_fixture()
    ref.previous = SimpleNamespace(start=0., end=1.001, previous=None, blend=0., blend_delay_s=0.)
    ref.blend = .5
    ref.samples = lambda times:pytest.fail('sampling after unsupported parent')
    sink = {}
    assert guidance.adjustment_feasible(obs, ref, tracker, config, activation) is False
    assert guidance.adjustment_feasible(obs, ref, tracker, config, activation, diagnostic=sink) is False
    assert sink['first_failed_gate'] == 'PARENT_SUPPORT'
    assert all(sink['gates'][name]['status'] == 'NOT_RUN' for name in (
        'POSITION_LOWER', 'POSITION_UPPER', 'SPEED', 'VERTICAL_FORCE', 'TILT', 'REFERENCE_DEMAND'))


def test_adjustment_preserves_nested_angular_failure_instead_of_calling_it_motor_failure(monkeypatch):
    obs, ref, tracker, config, activation, _ = adjustment_fixture()
    monkeypatch.setattr(guidance, '_reference_attitude_and_rate', lambda a,j:(
        np.tile(np.eye(3), (len(a), 1, 1)), np.tile([5.8, 0., 0.], (len(a), 1))))
    sink = {}
    assert guidance.adjustment_feasible(obs, ref, tracker, config, activation, diagnostic=sink) is False
    assert sink['first_failed_gate'] == 'REFERENCE_DEMAND'
    assert sink['gates']['REFERENCE_DEMAND']['first_failed_subgate'] == 'REFERENCE_RATE'
    assert sink['reference_demand']['gates']['MOTOR_LOWER']['status'] == 'NOT_RUN'
