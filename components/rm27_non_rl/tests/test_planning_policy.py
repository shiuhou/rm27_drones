"""Policy scope and both real checker call paths; no plant or integration."""
from dataclasses import dataclass, field
from types import SimpleNamespace

import numpy as np
import pytest

from rm27_non_rl import asm2_contact_control as control
from rm27_non_rl import terminal_selection
from rm27_non_rl.planning_policy import (
    CONTACT_FEEDBACK_FORWARD_POLICY, LEGACY_FORWARD_POLICY,
    MINCO_CONSTRUCTION, MINCO_GENERATOR, forward_policy,
)


def configuration(*, opted_in=False):
    config = dict(forward_braking_s=.3, contact_alignment_s=0.,
        plan_durations_s=[1.], plan_blend_s=[.1], guidance=True,
        maximum_speed_m_s=.95, maximum_tilt_deg=46.,
        flight_box_relative_m=[[-2., -2., -2.], [2., 2., 2.]],
        contact_planning=dict(contact_lead_clearance_m=.005),
        contact_max_normal_speed_m_s=.4, contact_max_tangent_speed_m_s=.25,
        contact_attitude_error_deg=18., contact_surface_normal_error_deg=20.,
        footprint_reserve=dict(horizon_s=.04))
    if opted_in:
        config['green_guidance'] = dict(contact_feedback=dict(
            enabled=True, forward_policy=CONTACT_FEEDBACK_FORWARD_POLICY))
    return config


@dataclass
class AnalyticReference:
    """Analytic accelerating reference used only as a checker input."""
    start: float = 0.
    end: float = 1.
    acceleration: float = .02
    initial_speed: float = .1
    forward_axis: np.ndarray = field(default_factory=lambda: np.array([1., 0., 0.]))
    construction_receipt: dict = field(default_factory=lambda: dict(
        generator=MINCO_GENERATOR, construction=MINCO_CONSTRUCTION))
    contact_preview: dict | None = None

    def samples(self, times):
        t = np.asarray(times)-self.start
        p = np.column_stack((self.initial_speed*t+.5*self.acceleration*t*t,
                             np.zeros_like(t), 1.1-.1*t))
        v = np.column_stack((self.initial_speed+self.acceleration*t,
                             np.zeros_like(t), np.full_like(t, -.1)))
        a = np.tile([self.acceleration, 0., 0.], (len(t), 1))
        return np.array([p, v, a, np.zeros_like(p)])

    def at(self, now):
        return self.samples(np.array([now]))[:, 0]


def test_default_legacy_rejection_and_opted_in_metrics_are_distinct():
    reference = AnalyticReference()
    _, velocity, acceleration, _ = reference.samples([0., .5, 1.])
    legacy = forward_policy(reference, velocity, acceleration, configuration())
    opted_in = forward_policy(reference, velocity, acceleration, configuration(opted_in=True))
    assert not legacy['passed'] and legacy['reason'] == 'FORWARD_REACCELERATION'
    assert legacy['applied_policy'] == LEGACY_FORWARD_POLICY
    assert opted_in['passed'] and opted_in['reason'] is None
    assert opted_in['applied_policy'] == CONTACT_FEEDBACK_FORWARD_POLICY
    for result in (legacy, opted_in):
        assert result['legacy_pass'] is False
        assert result['legacy_failure'] == 'FORWARD_REACCELERATION'
        assert result['maximum_forward_acceleration_m_s2'] == pytest.approx(.02)
        assert result['speed_regain_m_s'] == pytest.approx(.02)


def test_legacy_threshold_values_are_unchanged():
    reference = AnalyticReference()
    velocity = np.array([[.1, 0., 0.], [.101, 0., 0.]])
    acceleration = np.tile([.01, 0., 0.], (2, 1))
    # Use exactly the old arithmetic comparison, including floating-point
    # subtraction at the speed-regain boundary.
    expected = bool((acceleration@reference.forward_axis).max() <= .01 and
        (velocity@reference.forward_axis-np.minimum.accumulate(
            velocity@reference.forward_axis)).max() <= .001)
    result = forward_policy(reference, velocity, acceleration, configuration())
    assert result['passed'] is expected and result['legacy_pass'] is expected
    assert result['acceleration_limit_m_s2'] == .01
    assert result['speed_regain_limit_m_s'] == .001


@pytest.mark.parametrize('fault,reason', [
    ('unknown_policy', 'UNKNOWN_FORWARD_POLICY'),
    ('disabled', 'FORWARD_POLICY_CONTACT_FEEDBACK_DISABLED'),
    ('missing_receipt', 'FORWARD_POLICY_FAMILY_MISMATCH'),
    ('unknown_generator', 'FORWARD_POLICY_FAMILY_MISMATCH'),
    ('unknown_construction', 'FORWARD_POLICY_FAMILY_MISMATCH'),
    ('missing_axis', 'FORWARD_POLICY_AXIS_REQUIRED'),
])
def test_opt_in_fails_closed_for_unrecognized_scope(fault, reason):
    reference = AnalyticReference()
    cfg = configuration(opted_in=True)
    if fault == 'unknown_policy':
        cfg['green_guidance']['contact_feedback']['forward_policy'] = 'ALLOW_EVERYTHING'
    elif fault == 'disabled':
        cfg['green_guidance']['contact_feedback']['enabled'] = False
    elif fault == 'missing_receipt':
        reference.construction_receipt = None
    elif fault == 'unknown_generator':
        reference.construction_receipt['generator'] = 'SOME_OTHER_POLYNOMIAL'
    elif fault == 'unknown_construction':
        reference.construction_receipt['construction'] = 'SOME_OTHER_CONSTRUCTION'
    else:
        reference.forward_axis = None
    _, velocity, acceleration, _ = reference.samples([0., 1.])
    result = forward_policy(reference, velocity, acceleration, cfg)
    assert not result['passed'] and result['reason'] == reason


@pytest.mark.parametrize('fault', ['nonfinite', 'zero_axis', 'shape'])
def test_invalid_policy_samples_cannot_pass(fault):
    reference = AnalyticReference()
    _, velocity, acceleration, _ = reference.samples([0., 1.])
    if fault == 'nonfinite':
        acceleration[0, 0] = np.nan
    elif fault == 'zero_axis':
        reference.forward_axis = np.zeros(3)
    else:
        velocity = velocity[:, :2]
    result = forward_policy(reference, velocity, acceleration, configuration(opted_in=True))
    assert not result['passed'] and result['reason'] == 'FORWARD_POLICY_INVALID_SAMPLES'


def test_unidentified_wrapper_does_not_inherit_child_opt_in():
    reference = AnalyticReference()
    wrapper = SimpleNamespace(forward_axis=reference.forward_axis, terminal_reference=reference)
    _, velocity, acceleration, _ = reference.samples([0., 1.])
    result = forward_policy(wrapper, velocity, acceleration, configuration(opted_in=True))
    assert not result['passed'] and result['reason'] == 'FORWARD_POLICY_FAMILY_MISMATCH'


@pytest.mark.parametrize('opted_in,expected,calls', [
    (False, 'FORWARD_REACCELERATION', 0),
    (True, 'RATE_OR_MOTOR_AUTHORITY', 1),
])
def test_original_planner_preserves_motor_gate_after_policy(opted_in, expected, calls):
    reference = AnalyticReference()
    observation = SimpleNamespace(vehicle=SimpleNamespace(timestamp=0.),
        target=SimpleNamespace(position=np.array([.0864, 0., 1.]), normal=np.array([0., 0., 1.])))
    tracker = SimpleNamespace(dt=.005, calls=0)

    def motor(*args):
        tracker.calls += 1
        return None

    tracker.reference_demand = motor
    attempts = []
    boundary = (tuple(reference.at(0.)), tuple(reference.at(1.)), np.eye(3))
    result = control._plan_profile(observation, configuration(opted_in=opted_in), None,
        tracker, None, np.ones(4), diagnostics=attempts, prepared_boundary=boundary,
        candidate_factory=lambda *args: reference)
    assert result is None and attempts[-1]['rejection'] == expected
    assert tracker.calls == calls
    assert attempts[-1]['forward_policy']['legacy_pass'] is False


def test_original_planner_still_rejects_excess_speed_before_motor():
    reference = AnalyticReference(initial_speed=1.)
    observation = SimpleNamespace(vehicle=SimpleNamespace(timestamp=0.),
        target=SimpleNamespace(position=np.array([.0864, 0., 1.]), normal=np.array([0., 0., 1.])))
    attempts = []
    result = control._plan_profile(observation, configuration(opted_in=True), None,
        SimpleNamespace(dt=.005), None, np.ones(4), diagnostics=attempts,
        prepared_boundary=(tuple(reference.at(0.)), tuple(reference.at(1.)), np.eye(3)),
        candidate_factory=lambda *args: reference)
    assert result is None and attempts[-1]['rejection'] == 'SPEED_TILT_OR_VERTICAL_FORCE'
    assert attempts[-1]['forward_policy']['passed']


@pytest.mark.parametrize('fault,expected', [
    ('none', None),
    ('motor', 'RATE_OR_MOTOR_AUTHORITY'),
    ('speed', 'SPEED_TILT_VERTICAL_FORCE'),
    ('geometry', 'AIRFRAME_FIRST_OR_FORBIDDEN_PLANE'),
])
def test_independent_screen_changes_only_policy_failure(monkeypatch, fault, expected):
    reference = AnalyticReference(initial_speed=1. if fault == 'speed' else .1)
    observation = SimpleNamespace(vehicle=SimpleNamespace(source='SENSOR_ESTIMATE'),
        target=SimpleNamespace(position=np.array([.0864, 0., 1.]), normal=np.array([0., 0., 1.])))
    geometry = SimpleNamespace(pads=np.array([[0., 0., -.02]]),
        airframe=np.array([[0., 0., -.04 if fault == 'geometry' else 0.]]),
        halfwidth=np.array([.05, .05]))
    tracker = SimpleNamespace(dt=.005, reference_demand=lambda *args:
        None if fault == 'motor' else dict(nominal=True))
    monkeypatch.setattr(terminal_selection, 'footprint_reserve', lambda *args:
        dict(accepted=True, minimum_reserve_m=.004))
    legacy = terminal_selection.sampled_screen(reference, observation, geometry, tracker,
        configuration(), np.ones(4), dt=.005)
    opted_in = terminal_selection.sampled_screen(reference, observation, geometry, tracker,
        configuration(opted_in=True), np.ones(4), dt=.005)
    assert 'FORWARD_REACCELERATION' in legacy['failures']
    assert 'FORWARD_REACCELERATION' not in opted_in['failures']
    assert set(legacy['failures'])-{'FORWARD_REACCELERATION'} == set(opted_in['failures'])
    assert opted_in['forward_policy']['legacy_pass'] is False
    if expected is not None:
        assert expected in opted_in['failures'] and opted_in['status'] == 'FAIL'
    else:
        assert opted_in['status'] == 'SAMPLED_PASS'


@pytest.mark.parametrize('all_near',[False,True])
def test_independent_screen_empty_and_full_near_support_preserve_other_checks(monkeypatch,all_near):
    """Exercise both support-mask extremes without treating penetration as success."""
    reference=AnalyticReference()
    observation=SimpleNamespace(vehicle=SimpleNamespace(source='SENSOR_ESTIMATE'),
        target=SimpleNamespace(position=np.array([.0864,0.,1.2 if all_near else 0.]),
                               normal=np.array([0.,0.,1.])))
    geometry=SimpleNamespace(pads=np.array([[0.,-.01,-.02],[0.,.01,-.02]]),
        airframe=np.array([[0.,0.,0.]]),halfwidth=np.array([.5,.5]))
    motor_calls=[]
    tracker=SimpleNamespace(dt=.005,reference_demand=lambda *args:
        motor_calls.append(args[0]) or dict(nominal=True))
    monkeypatch.setattr(terminal_selection,'footprint_reserve',lambda *args:
        dict(accepted=True,minimum_reserve_m=.004))
    result=terminal_selection.sampled_screen(reference,observation,geometry,tracker,
        configuration(opted_in=True),np.ones(4),dt=.005)
    assert len(motor_calls)==1 and len(motor_calls[0])==result['sample_count']==201
    assert result['forward_policy']['legacy_pass'] is False
    assert result['status']=='FAIL'
    if all_near:
        assert 'INITIAL_INTERPENETRATION' in result['failures']
        assert result['contact_point_tangent_max_m_s']==pytest.approx(.12)
        np.testing.assert_allclose(result['contact_point_normal_range_m_s'],[.1,.1],atol=1e-12,rtol=0.)
        assert result['minimum_finite_edge_margin_m'] is not None
        assert result['maximum_contact_attitude_error_deg'] is not None
    else:
        assert 'NO_SAMPLED_PLANE_CROSSING' in result['failures']
        assert result['contact_point_tangent_max_m_s'] is None
        assert result['contact_point_normal_range_m_s']==[None,None]
        assert result['minimum_finite_edge_margin_m'] is None
        assert result['maximum_contact_attitude_error_deg'] is None


@pytest.mark.parametrize('ending', [1., .8])
def test_plane_crossing_rebrackets_scalar_roundoff_without_accepting_a_miss(monkeypatch, ending):
    class GridBoundary(AnalyticReference):
        def samples(self, times):
            values = super().samples(times)
            boundary = np.asarray(times) == .8
            values[0, boundary, 2] = np.nextafter(1.02, -np.inf)
            return values

        def at(self, now):
            values = AnalyticReference.samples(self, [now])[:, 0]
            values[0, 2] += 4*np.finfo(float).eps
            return values

    reference = GridBoundary(end=ending, acceleration=0.)
    observation = SimpleNamespace(vehicle=SimpleNamespace(source='SENSOR_ESTIMATE'),
        target=SimpleNamespace(position=np.array([.08, 0., 1.]), normal=np.array([0., 0., 1.])))
    geometry = SimpleNamespace(pads=np.array([[0., 0., -.02]]),
        airframe=np.array([[0., 0., 0.]]), halfwidth=np.array([.5, .5]))
    tracker = SimpleNamespace(dt=.005, reference_demand=lambda *args: dict(nominal=True))
    monkeypatch.setattr(terminal_selection, 'footprint_reserve', lambda *args: dict(accepted=True))
    assert reference.samples([.8])[0, 0, 2]-1.-.02 < 0.
    assert reference.at(.8)[0, 2]-1.-.02 > 0.
    result = terminal_selection.sampled_screen(reference, observation, geometry, tracker,
        configuration(opted_in=True), np.ones(4), dt=.005)
    if ending > .8:
        assert result['status'] == 'SAMPLED_PASS'
        assert result['plane_crossing_s'] == pytest.approx(.8, abs=1e-12)
    else:
        assert result['status'] == 'FAIL'
        assert result['failures'] == ['NO_SCALAR_PLANE_CROSSING']


def test_legacy_search_still_ranks_all_qualified_candidates(monkeypatch):
    """First-qualified stopping belongs only to the opted-in feedback family."""
    from dataclasses import replace
    from rm27_non_rl import state_conditioned as sc
    from test_state_conditioned import setup

    obs, estimate, parent, tracker, config, geometry = setup()
    config['green_guidance']['contact_feedback'] = dict(enabled=False)
    config['flight_box_relative_m'] = [[-2., -2., -2.], [2., 2., 2.]]
    tracker.dt = config['control_dt_s']
    future = replace(obs, vehicle=replace(obs.vehicle, timestamp=1.06))
    state = SimpleNamespace(observation=future, activation=np.ones(4), provenance={})
    choices = [dict(identity=f'legacy{index}', opportunity=0, lead_s=.06,
        duration_s=duration, profile='legacy', center_offset_m=-.008)
        for index, duration in enumerate((1.2, 1.6))]
    constructed = []
    monkeypatch.setattr(sc, 'descriptors', lambda *args, **kwargs: ([state], choices, []))
    monkeypatch.setattr(sc, 'tracking_margin', lambda *args, **kwargs: dict(passed=True))
    monkeypatch.setattr(sc, 'continuous', lambda *args: True)

    def plan(observation, cfg, *args, **kwargs):
        candidate = SimpleNamespace(start=1.06, duration=cfg['plan_durations_s'][0])
        constructed.append(candidate)
        kwargs['diagnostics'].append(dict(rejection=None))
        return candidate

    def screen(candidate, *args, **kwargs):
        # The later candidate has strictly better reserve. Legacy ranking
        # must inspect it even though the first candidate fully qualifies.
        reserve = .001 if candidate.duration == 1.2 else .002
        return dict(status='SAMPLED_PASS', footprint_reserve=dict(minimum_reserve_m=reserve),
                    coast_speed_squared_m2_s2=.01)

    monkeypatch.setattr(sc, '_plan_profile', plan)
    monkeypatch.setattr(sc, 'sampled_screen', screen)
    report, reference = sc.search(obs, estimate, parent, tracker, np.ones(4), geometry,
        SimpleNamespace(check=lambda *args, **kwargs: (True, None)), config,
        clock=lambda: 10., wall_deadline=10.03)
    assert len(constructed) == 2
    assert reference is constructed[1] and report['selected'] == 'legacy1'
    assert report['generated'] == 2
    assert all(row['status'] == 'OFFLINE_FEASIBLE' for row in report['candidates'])


def test_c5_terminal_family_is_explicitly_supported_with_axis_and_legacy_metrics():
    from rm27_non_rl.planning_policy import C5_GENERATOR
    reference = AnalyticReference(construction_receipt=dict(
        generator=C5_GENERATOR, construction='LOCAL_C5_COLLARS_OF_FRESH_QUERY_C4'))
    _, velocity, acceleration, _ = reference.samples([0., .5, 1.])
    opted_in = forward_policy(reference, velocity, acceleration, configuration(opted_in=True))
    assert opted_in['passed'] and opted_in['policy_reason'] == 'VERIFIED_C5_LEGACY_SHAPE_REPORTED_ONLY'
    assert opted_in['legacy_pass'] is False
    assert opted_in['legacy_failure'] == 'FORWARD_REACCELERATION'
    # Removing forward_axis or corrupting construction still fails closed.
    no_axis = AnalyticReference(
        forward_axis=None,
        construction_receipt=dict(generator=C5_GENERATOR, construction='LOCAL_C5_COLLARS_OF_FRESH_QUERY_C4'))
    rejected = forward_policy(no_axis, velocity, acceleration, configuration(opted_in=True))
    assert not rejected['passed'] and rejected['reason'] == 'FORWARD_POLICY_AXIS_REQUIRED'
    bad_c5 = AnalyticReference(construction_receipt=dict(generator=C5_GENERATOR, construction='UNKNOWN_C5'))
    rejected_c5 = forward_policy(bad_c5, velocity, acceleration, configuration(opted_in=True))
    assert not rejected_c5['passed'] and rejected_c5['reason'] == 'FORWARD_POLICY_FAMILY_MISMATCH'
