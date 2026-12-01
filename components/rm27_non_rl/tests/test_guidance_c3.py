"""CPU contracts for the opt-in guidance splice; no flight qualification.

These checks compare executable references, preserving the pre-existing
transverse-settling rules rather than assuming the header is flown.
"""
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest

from rm27_non_rl import arrival_selection
from rm27_non_rl.asm2_guidance import parent_support
from rm27_non_rl.asm2_integrated import reference_record
from rm27_non_rl.minco_terminal import DeferredReference
from rm27_non_rl.reference_codec import reference_from_record
from test_asm2_contact import _long_arrival_fixture


def direct_fixture(*, single_piece=False, residual=False):
    observation, tracker, config, parent = _long_arrival_fixture()
    config['green_guidance'].update(state_conditioned=True,
        contact_feedback=dict(enabled=True, moving_splice='DIRECT_PARENT_C3'))
    if single_piece:
        config['green_guidance']['guidance_duration_s'] = 8.
    if residual:
        observation = replace(observation, vehicle=replace(observation.vehicle,
            position=observation.vehicle.position+np.array([.007, -.003, .002]),
            velocity=observation.vehicle.velocity+np.array([.01, .004, -.001])))
    return observation, tracker, config, parent


def choices(observation, tracker, config, parent, *, limit=1):
    return arrival_selection.guided_arrival(observation, tracker, config, parent,
                                           limit=limit)


@pytest.mark.parametrize('single_piece', [False, True])
def test_exact_parent_prefix_and_full_c3_departure_boundary(single_piece):
    observation, tracker, config, parent = direct_fixture(single_piece=single_piece,
                                                         residual=True)
    _, reference, _ = choices(observation, tracker, config, parent)[0]
    assert isinstance(reference, DeferredReference)
    assert reference.previous is parent
    assert reference.start == observation.vehicle.timestamp
    assert reference.departure == reference.start+tracker.dt
    assert reference.blend == 0.
    assert reference.motion.previous is None
    times = np.linspace(reference.start, reference.departure, 7)
    np.testing.assert_array_equal(reference.samples(times), parent.samples(times))
    for when in times:
        np.testing.assert_array_equal(reference.at(when), parent.at(when))
    np.testing.assert_allclose(reference.motion.at(reference.departure),
                               parent.at(reference.departure), atol=1e-10, rtol=0.)


@pytest.mark.parametrize('mixed', [False, True])
def test_deferred_prefix_does_not_evaluate_unused_child(mixed):
    from types import SimpleNamespace
    observation, tracker, config, parent = direct_fixture()
    _, reference, _ = choices(observation, tracker, config, parent)[0]
    times = np.array([reference.departure, reference.start, reference.departure])
    if mixed:
        times = np.r_[reference.end+.004, times, reference.departure+.001]
    expected = np.array([reference.at(t) for t in times]).transpose(1, 0, 2)
    child = reference.motion
    def owned_child(selected):
        assert np.all(selected > reference.departure), 'Child received parent timestamps'
        return child.samples(selected)
    reference = replace(reference, motion=SimpleNamespace(
        start=reference.departure, samples=owned_child))
    np.testing.assert_allclose(reference.samples(times), expected, atol=1e-12, rtol=0.)
    if not mixed:
        np.testing.assert_array_equal(reference.samples(times), parent.samples(times))


@pytest.mark.parametrize('single_piece', [False, True])
def test_absolute_end_and_executable_endpoint_preserve_existing_guidance(single_piece):
    observation, tracker, config, parent = direct_fixture(single_piece=single_piece)
    legacy_config = deepcopy(config)
    legacy_config['green_guidance']['contact_feedback'].pop('moving_splice')
    old_cost, legacy, old_requirement = choices(observation, tracker, legacy_config, parent)[0]
    new_cost, reference, requirement = choices(observation, tracker, config, parent)[0]
    assert new_cost == old_cost
    assert reference.end == pytest.approx(legacy.end, abs=1e-12)
    assert requirement['guidance_duration_s'] == old_requirement['guidance_duration_s']
    assert requirement['transverse_settling_s'] == old_requirement['transverse_settling_s']
    assert requirement['position_m'] == old_requirement['position_m']
    assert requirement['velocity_m_s'] == old_requirement['velocity_m_s']
    np.testing.assert_allclose(reference.at(reference.end), legacy.at(legacy.end),
                               atol=1e-8, rtol=0.)
    assert reference.motion.end == pytest.approx(reference.end, abs=1e-12)
    assert reference.construction_receipt['requested_end_s'] == pytest.approx(legacy.end)
    if single_piece:
        assert reference.motion.forward_segments is None
        assert reference.motion.vertical_segments is None
        assert reference.motion.trajectory.duration == pytest.approx(
            requirement['guidance_duration_s']-tracker.dt)
    else:
        settling = requirement['transverse_settling_s']
        assert reference.motion.trajectory.duration == pytest.approx(settling-tracker.dt)
        assert reference.departure+reference.motion.trajectory.duration == pytest.approx(
            observation.vehicle.timestamp+settling)
        for first, second in (reference.motion.forward_segments,
                              reference.motion.vertical_segments):
            assert first.duration == pytest.approx(settling-tracker.dt)
            assert second.duration == pytest.approx(requirement['guidance_duration_s']-settling)
            np.testing.assert_allclose(first.sample(first.duration), second.sample(0.),
                                       atol=1e-8, rtol=0.)


def test_existing_lateral_settling_semantics_are_preserved_not_repaired():
    observation, tracker, config, parent = direct_fixture()
    row = config['green_guidance']['inverse_arrival']['contracts'][0]
    row.update(source='CONTACT_CONSTRAINT_FEEDBACK', position_m=[.62, .01, 1.11],
               velocity_m_s=[.48, .013, -.04])
    config['green_guidance']['inverse_arrival']['contracts'] = [row]
    legacy_config = deepcopy(config)
    legacy_config['green_guidance']['contact_feedback'].pop('moving_splice')
    _, legacy, old_requirement = choices(observation, tracker, legacy_config, parent)[0]
    _, reference, requirement = choices(observation, tracker, config, parent)[0]
    assert requirement['velocity_m_s'][1] == old_requirement['velocity_m_s'][1] == .013
    assert reference.construction_receipt['requested_endpoint_velocity_m_s'][1] == .013
    assert abs(legacy.at(legacy.end)[1][1]) < 1e-8
    np.testing.assert_allclose(reference.at(reference.end), legacy.at(legacy.end),
                               atol=1e-8, rtol=0.)


@pytest.mark.parametrize('missing_opt_in', [
    'moving_splice', 'wrong_splice', 'feedback_disabled',
    'state_conditioned_missing', 'state_conditioned_disabled', 'parent'])
def test_all_explicit_opt_ins_are_required_and_default_motion_is_unchanged(missing_opt_in):
    observation, tracker, config, parent = direct_fixture()
    baseline_config = deepcopy(config)
    baseline_config['green_guidance']['contact_feedback'].pop('moving_splice')
    if missing_opt_in == 'moving_splice':
        config['green_guidance']['contact_feedback'].pop('moving_splice')
    elif missing_opt_in == 'wrong_splice':
        config['green_guidance']['contact_feedback']['moving_splice'] = 'UNKNOWN'
    elif missing_opt_in == 'feedback_disabled':
        config['green_guidance']['contact_feedback']['enabled'] = False
    elif missing_opt_in == 'state_conditioned_missing':
        config['green_guidance'].pop('state_conditioned')
    elif missing_opt_in == 'state_conditioned_disabled':
        config['green_guidance']['state_conditioned'] = False
    elif missing_opt_in == 'parent':
        parent = None
    _, expected, _ = choices(observation, tracker, baseline_config, parent)[0]
    _, actual, _ = choices(observation, tracker, config, parent)[0]
    assert not isinstance(actual, DeferredReference)
    assert reference_record(actual, include_history=True) == reference_record(
        expected, include_history=True)
    times = np.linspace(actual.start, actual.end, 31)
    np.testing.assert_array_equal(actual.samples(times), expected.samples(times))


def test_splice_preserves_observation_and_command_derived_motor_history():
    observation, tracker, config, parent = direct_fixture(residual=True)
    before_observation = deepcopy(observation)
    before_activation = tracker.expected_activation.copy()
    before_parent = reference_record(parent, include_history=True)
    _, reference, _ = choices(observation, tracker, config, parent)[0]
    receipt = reference.construction_receipt
    assert receipt['generator'] == 'DIRECT_PARENT_C3_GUIDANCE'
    assert receipt['qualification'] == 'NOT_CHECKED'
    np.testing.assert_allclose(receipt['adoption_estimate_reference_position_residual_m'],
        observation.vehicle.position-parent.at(observation.vehicle.timestamp)[0],
        atol=0., rtol=0.)
    np.testing.assert_allclose(receipt['adoption_estimate_reference_velocity_residual_m_s'],
        observation.vehicle.velocity-parent.at(observation.vehicle.timestamp)[1],
        atol=0., rtol=0.)
    assert np.linalg.norm(receipt['adoption_estimate_reference_position_residual_m']) > 0.
    for field in ('position', 'velocity', 'rotation', 'omega_body'):
        np.testing.assert_array_equal(getattr(observation.vehicle, field),
                                      getattr(before_observation.vehicle, field))
    assert observation.vehicle.timestamp == before_observation.vehicle.timestamp
    np.testing.assert_array_equal(tracker.expected_activation, before_activation)
    assert reference_record(parent, include_history=True) == before_parent


def test_original_parent_support_horizon_is_not_reduced_to_one_control_tick(monkeypatch):
    observation, tracker, config, parent = direct_fixture()
    parent = replace(parent, start=observation.vehicle.timestamp-.6)
    assert parent_support(parent, observation.vehicle.timestamp, 0., tracker.dt)['passed']
    assert not parent_support(parent, observation.vehicle.timestamp,
                              config['plan_blend_s'][0], tracker.dt)['passed']
    def unexpected_construction(*args, **kwargs):
        raise AssertionError('Expired original parent-support gate was bypassed')
    monkeypatch.setattr(arrival_selection, '_direct_parent_guidance', unexpected_construction)
    assert choices(observation, tracker, config, parent) == []


@pytest.mark.parametrize('limit', [0, 1, 2])
def test_existing_candidate_limit_applies_before_direct_construction(monkeypatch, limit):
    observation, tracker, config, parent = direct_fixture()
    original = arrival_selection._direct_parent_guidance
    constructed = []
    def capture(*args, **kwargs):
        result = original(*args, **kwargs)
        constructed.append(result)
        return result
    monkeypatch.setattr(arrival_selection, '_direct_parent_guidance', capture)
    result = choices(observation, tracker, config, parent, limit=limit)
    assert len(result) == len(constructed) == limit
    assert len({item[2]['distance_m'] for item in result}) == limit


def test_original_guidance_duration_bounds_still_reject_before_construction(monkeypatch):
    observation, tracker, config, parent = direct_fixture()
    config['green_guidance']['inverse_arrival']['guidance_duration_bounds_s'] = [.5, .6]
    def unexpected_construction(*args, **kwargs):
        raise AssertionError('Original duration bounds were bypassed')
    monkeypatch.setattr(arrival_selection, '_direct_parent_guidance', unexpected_construction)
    assert choices(observation, tracker, config, parent) == []


@pytest.mark.parametrize('single_piece', [False, True])
def test_saved_reference_roundtrip_preserves_parent_and_actual_motion(single_piece):
    observation, tracker, config, parent = direct_fixture(single_piece=single_piece)
    _, reference, _ = choices(observation, tracker, config, parent)[0]
    record = reference_record(reference, include_history=True)
    restored = reference_from_record(record)
    assert record['polynomial_role'] == 'HEADER_INTERPOLANT_NOT_EXECUTED'
    assert record['reference_type'] == 'DEFERRED_REFERENCE'
    assert isinstance(restored, DeferredReference)
    assert restored.departure == reference.departure
    assert restored.start == reference.start and restored.end == reference.end
    assert restored.construction_receipt == reference.construction_receipt
    times = np.unique(np.r_[np.linspace(reference.start, reference.end, 53),
                            reference.departure, reference.departure+1e-8])
    np.testing.assert_array_equal(restored.samples(times), reference.samples(times))
    for when in times:
        np.testing.assert_array_equal(restored.at(when), reference.at(when))


def support_fixture():
    from types import SimpleNamespace
    from rm27_non_rl.green_guidance import GreenGuidance

    observation, _, config, _ = direct_fixture()
    config['green_guidance']['search'] = dict(handover_leads_s=[.06, .11, .16])
    reference = SimpleNamespace(start=1., end=1.9, previous=None,
                                blend=0., blend_delay_s=.005)
    guide = GreenGuidance(config, None, observation.target.position)
    guide.current, guide.next_query = reference, 1.2
    return guide, reference, config


@pytest.mark.parametrize('next_query,expected', [
    (None, .865), (1.2, .805), (1.201, .810), (1., .670)])
def test_direct_duration_floor_uses_absolute_query_ticks_and_complete_brake(next_query, expected):
    from rm27_non_rl.green_guidance import moving_duration_floor, moving_successor_span

    _, _, config = support_fixture()
    assert moving_successor_span(config) == pytest.approx(.665)
    assert moving_duration_floor(config, 1.06, next_query) == pytest.approx(expected)


def test_duration_floor_preserves_configured_lower_bound():
    from rm27_non_rl.green_guidance import moving_duration_floor

    _, _, config = support_fixture()
    config['green_guidance']['inverse_arrival']['guidance_duration_bounds_s'][0] = 1.1
    assert moving_duration_floor(config, 1.06, 1.2) == 1.1


@pytest.mark.parametrize('feedback,expected', [(True, 1.370), (False, .865)])
def test_legacy_duration_reservation_is_unchanged(feedback, expected):
    from rm27_non_rl.green_guidance import moving_duration_floor

    _, _, config = support_fixture()
    config['green_guidance']['contact_feedback'] = dict(enabled=feedback)
    assert moving_duration_floor(config, 1.06, 1.2) == pytest.approx(expected)


def test_direct_moving_support_keeps_full_successor_brake_blend():
    guide, reference, _ = support_fixture()
    result = guide.moving_support(reference, 1.)
    assert result['passed'] is True
    assert result['next_query_s'] == pytest.approx(1.2)
    assert result['application_s'] == pytest.approx(1.36)
    assert result['required_until_s'] == pytest.approx(1.865)
    assert result['margin_s'] == pytest.approx(.035)
    reference.end = 1.5
    rejected = guide.moving_support(reference, 1.)
    assert rejected['passed'] is False
    assert rejected['reason'] == 'MOVING_SUCCESSOR_HORIZON_EXPIRED'
    assert rejected['required_until_s'] == pytest.approx(1.865)


def test_direct_support_uses_actual_current_blend_instead_of_assuming_one_tick():
    guide, reference, _ = support_fixture()
    reference.blend = .5
    result = guide.moving_support(reference, 1.)
    assert result['next_query_s'] == pytest.approx(1.505)
    assert result['required_until_s'] == pytest.approx(2.170)
    assert result['passed'] is False


def test_default_support_schedule_retains_original_behavior():
    guide, reference, config = support_fixture()
    config['green_guidance']['contact_feedback'].pop('moving_splice')
    reference.blend = .5
    # The legacy method keeps its original caller-owned readiness check.
    result = guide.moving_support(reference, 1.)
    assert result['passed'] is True
    assert result['next_query_s'] == pytest.approx(1.2)
    assert result['required_until_s'] == pytest.approx(1.865)
    assert guide.navigation_renewal_time(reference) == pytest.approx(1.035)


def test_direct_support_still_rejects_solver_window_larger_than_application_lead():
    guide, reference, config = support_fixture()
    config['plan_wall_deadline_s'] = .07
    result = guide.moving_support(reference, 1.)
    assert result['passed'] is False
    assert result['reason'] == 'MOVING_SOLVE_WINDOW_EXCEEDS_LEAD'

