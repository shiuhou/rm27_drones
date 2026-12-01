"""Saved-reference reconstruction; no generator, solver or physical stepping."""
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest

from rm27_contact_physics.control import Septic
from rm27_non_rl.asm2_contact_control import Reference
from rm27_non_rl.asm2_integrated import reference_record
from rm27_non_rl.minco_terminal import DeferredReference
from rm27_non_rl.reference_codec import execution_projection, reference_from_record, reference_history
from rm27_non_rl.state_conditioned import NoncontactPrefix


def polynomial(duration, offset=0., width=3):
    result = Septic.__new__(Septic)
    result.c = np.zeros((8, width))
    result.c[0] = offset
    result.c[1] = .12
    result.c[2] = -.03
    result.duration = duration
    return result


def references():
    parent = Reference(polynomial(3.), 0.)
    motion = Reference(polynomial(1., .2), 1.005, aligned=.04)
    terminal = DeferredReference(polynomial(1.005, .8), 1., previous=parent,
        aligned=.04, blend_delay_s=.005, motion=motion,
        construction_receipt=dict(adoption_s=1., departure_s=1.005,
                                  flight_qualification='NOT_CHECKED'))
    brake = Reference(polynomial(.8, .4), 1.25, previous=terminal,
                      blend=.2, blend_delay_s=.005)
    package = NoncontactPrefix(terminal.trajectory, terminal.start, terminal.previous,
        terminal.blend, terminal.aligned, None, terminal.blend_delay_s,
        terminal.forward_segments, terminal.forward_axis, terminal.vertical_segments,
        terminal, brake, dict(scope='NONCONTACT_ONLY'))
    return parent, terminal, package


def assert_same_motion(original, restored):
    times = np.array([.3, .9, 1., 1.004, 1.005, 1.006, 1.1, 1.25, 1.5, 2., 2.1])
    np.testing.assert_array_equal(original.samples(times), restored.samples(times))
    for now in times:
        np.testing.assert_array_equal(original.at(now), restored.at(now))
    assert restored.start == original.start and restored.end == original.end


def test_plain_history_and_embedded_ancestry_preserve_blend_and_segments():
    parent, _, _ = references()
    child = Reference(polynomial(1., .3), 1., previous=parent, blend=.4,
        aligned=.04, blend_delay_s=.005,
        forward_segments=(polynomial(.4, .2, 1), polynomial(.6, .4, 1)),
        forward_axis=np.array([1., 0., 0.]),
        vertical_segments=(polynomial(.4, .5, 1), polynomial(.6, .7, 1)))
    embedded = reference_from_record(reference_record(child, include_history=True))
    mapped = reference_from_record(reference_record(child), history={parent.start:parent})
    assert_same_motion(child, embedded)
    assert_same_motion(child, mapped)
    assert mapped.previous is parent


def test_deferred_roundtrip_executes_motion_instead_of_header():
    _, terminal, _ = references()
    restored = reference_from_record(reference_record(terminal))
    assert isinstance(restored, DeferredReference)
    assert restored.departure == terminal.departure
    assert_same_motion(terminal, restored)
    assert not np.array_equal(restored.at(1.1)[0], restored.trajectory.sample(.1)[0])


@pytest.mark.parametrize('handover', [False, True])
def test_noncontact_prefix_is_decoded_before_inherited_deferred_tag(handover):
    _, _, package = references()
    if handover:
        from rm27_exchange.non_rl_navigation import reference_content
        record = reference_content(package)
    else:
        record = reference_record(package)
    assert record['reference_type'] == 'DEFERRED_REFERENCE'
    assert 'deferred_reference' not in record and 'previous' not in record
    assert record['end_s'] != record['noncontact_prefix']['terminal']['end_s']
    restored = reference_from_record(record)
    assert isinstance(restored, NoncontactPrefix)
    assert isinstance(restored.terminal_reference, DeferredReference)
    assert_same_motion(package, restored)
    assert restored.brake_reference.previous is restored.terminal_reference


@pytest.mark.parametrize('conflict', [False, True])
def test_historical_prefix_duplicate_ancestry_requires_exact_match(conflict):
    _, _, package = references()
    record = reference_record(package, include_history=True)
    terminal = record['noncontact_prefix']['terminal']
    record['deferred_reference'] = deepcopy(terminal['deferred_reference'])
    if 'previous' in terminal:
        record['previous'] = deepcopy(terminal['previous'])
    if conflict:
        record['deferred_reference']['departure_s'] += .01
        with pytest.raises(ValueError, match='HEADER_MISMATCH'):
            reference_from_record(record)
    else:
        assert_same_motion(package, reference_from_record(record))


def test_history_resolves_legacy_parents_and_ignores_future_payload():
    parent, _, _ = references()
    child = Reference(polynomial(1., .4), 1., previous=parent, blend=.3)
    rows = [dict(time_s=0., adopted_reference=reference_record(parent)),
            dict(time_s=1., adopted_reference=reference_record(child)),
            dict(time_s=2., adopted_reference=dict(reference_type='UNKNOWN_FUTURE'))]
    restored = reference_history(rows, 1.5)
    assert_same_motion(child, restored)


@pytest.mark.parametrize('fault', [
    'unknown_type', 'missing_motion', 'missing_type', 'wrong_role',
    'wrong_departure', 'wrong_end', 'wrong_header_end', 'missing_parent',
    'wrong_parent_start', 'nonfinite_coefficient'])
def test_deferred_corruption_fails_closed(fault):
    _, terminal, _ = references()
    record = reference_record(terminal)
    if fault == 'unknown_type': record['reference_type'] = 'FUTURE_REFERENCE'
    elif fault == 'missing_motion': record.pop('deferred_reference')
    elif fault == 'missing_type': record.pop('reference_type')
    elif fault == 'wrong_role': record['polynomial_role'] = 'EXECUTE_HEADER'
    elif fault == 'wrong_departure': record['deferred_reference']['departure_s'] += .01
    elif fault == 'wrong_end': record['end_s'] += .01
    elif fault == 'wrong_header_end': record['polynomial_duration_s'] += .01
    elif fault == 'missing_parent': record['deferred_reference']['parent'] = None
    elif fault == 'wrong_parent_start': record['previous_start_s'] += .01
    elif fault == 'nonfinite_coefficient': record['polynomial_coefficients'][0][0] = np.nan
    with pytest.raises(ValueError):
        reference_from_record(record)


@pytest.mark.parametrize('fault', ['outer_header', 'end', 'terminal_type', 'brake_parent'])
def test_prefix_corruption_fails_closed(fault):
    _, _, package = references()
    record = reference_record(package)
    if fault == 'outer_header': record['polynomial_coefficients'][0][0] += .01
    elif fault == 'end': record['end_s'] += .01
    elif fault == 'terminal_type': record['noncontact_prefix']['terminal']['reference_type'] = 'FUTURE'
    elif fault == 'brake_parent': record['noncontact_prefix']['brake']['previous_start_s'] = .99
    with pytest.raises(ValueError):
        reference_from_record(record)


def test_record_and_history_are_not_mutated_and_restored_values_are_owned():
    parent, terminal, _ = references()
    record = reference_record(terminal)
    before = deepcopy(record)
    history = {parent.start:parent}
    restored = reference_from_record(record, history=history)
    assert record == before and history == {parent.start:parent}
    record['polynomial_coefficients'][0][0] = 99.
    record['deferred_reference']['construction_receipt']['flight_qualification'] = 'FORGED'
    assert restored.trajectory.c[0, 0] != 99.
    assert restored.construction_receipt['flight_qualification'] == 'NOT_CHECKED'


def test_ordinary_unknown_type_and_missing_history_are_rejected():
    parent, _, _ = references()
    record = reference_record(replace(parent, start=1., previous=parent))
    with pytest.raises(ValueError, match='ANCESTRY'):
        reference_from_record(record)
    record['reference_type'] = 'UNKNOWN'
    with pytest.raises(ValueError, match='UNKNOWN_SAVED_REFERENCE_TYPE'):
        reference_from_record(record, history={parent.start:parent})
    with pytest.raises(ValueError, match='NO_RECORDED_REFERENCE'):
        reference_history([], 1.)


@pytest.mark.parametrize('boundary', ['before', 'equal', 'after'])
def test_execution_domain_trims_only_inactive_deferred_ancestors(boundary):
    parent, terminal, _ = references()
    for start in (1.1, 1.2):
        motion = replace(terminal.motion, start=start+.005)
        terminal = replace(terminal, start=start, previous=terminal, motion=motion)
    departure = terminal.previous.departure
    domain = dict(before=np.nextafter(departure, -np.inf), equal=departure,
                  after=np.nextafter(departure, np.inf))[boundary]
    record = reference_record(terminal, include_history=True)
    before = deepcopy(record)
    projected = execution_projection(record, domain, source_reference_sha256='a'*64)
    assert record == before
    inner_parent = projected['reference']['deferred_reference']['parent']
    assert inner_parent is not None  # The root still needs its parent.
    assert (inner_parent['deferred_reference']['parent'] is None) == (boundary == 'after')
    assert (inner_parent['previous_start_s'] is None) == (boundary == 'after')
    restored = reference_from_record(projected)
    times = np.unique(np.r_[domain, departure, terminal.departure,
        np.nextafter(terminal.departure, np.inf), np.arange(1.21, 2.3, .005),
        terminal.end, 14.])
    times = times[times >= domain]
    np.testing.assert_array_equal(restored.samples(times), terminal.samples(times))
    for now in times:
        np.testing.assert_array_equal(restored.at(now), terminal.at(now))
    assert restored.start == terminal.start and restored.end == terminal.end


def test_execution_projection_keeps_prefix_header_brake_and_ordinary_blend():
    parent, terminal, package = references()
    terminal = replace(terminal,
        motion=replace(terminal.motion,
            forward_segments=(polynomial(.4, .2, 1), polynomial(.6, .4, 1)),
            forward_axis=np.array([1., 0., 0.]),
            vertical_segments=(polynomial(.4, .5, 1), polynomial(.6, .7, 1))))
    package = replace(package, terminal_reference=terminal,
                      brake_reference=replace(package.brake_reference, previous=terminal))
    domain = np.nextafter(terminal.departure, np.inf)
    projected = execution_projection(reference_record(package, include_history=True), domain,
                                     source_reference_sha256='b'*64)
    restored = reference_from_record(projected)
    assert restored.terminal_reference.previous is None
    assert restored.brake_reference.previous is restored.terminal_reference
    assert restored.end == package.end
    times = np.r_[domain, 1.1, 1.249, 1.25, 1.3, 1.6, package.end, 14.]
    np.testing.assert_array_equal(restored.samples(times), package.samples(times))
    for now in times:
        np.testing.assert_array_equal(restored.at(now), package.at(now))
    # Ordinary weighted blending is retained even where its own parent is unused.
    ordinary = Reference(polynomial(1., .3), 1., previous=parent, blend=.2)
    projected = execution_projection(reference_record(ordinary, include_history=True), 2.,
                                     source_reference_sha256='c'*64)
    assert projected['reference']['previous'] is not None
    segmented = replace(ordinary, forward_segments=(polynomial(.4, .2, 1),
        polynomial(.6, .4, 1)), forward_axis=np.array([1., 0., 0.]))
    restored = reference_from_record(execution_projection(reference_record(segmented,
        include_history=True), 2., source_reference_sha256='d'*64))
    np.testing.assert_array_equal(restored.forward_values(np.array([2., 14.])),
                                  segmented.forward_values(np.array([2., 14.])))


@pytest.mark.parametrize('time', [np.nextafter(1.006, -np.inf), np.nan, np.inf, -np.inf])
def test_execution_domain_rejects_earlier_or_nonfinite_times_through_every_evaluator(time):
    _, terminal, _ = references()
    restored = reference_from_record(execution_projection(reference_record(terminal), 1.006,
                                     source_reference_sha256='a'*64))
    for call in (lambda:restored.at(time), lambda:restored.samples([1.006, time]),
                 lambda:restored.forward_values([time])):
        with pytest.raises(ValueError, match='OUTSIDE_EXECUTION_DOMAIN'):
            call()


@pytest.mark.parametrize('fault', ['version', 'domain', 'hash', 'nested', 'null_inner'])
def test_execution_envelope_validation(fault):
    _, terminal, _ = references()
    record = execution_projection(reference_record(terminal), 1.006,
                                  source_reference_sha256='a'*64)
    if fault == 'version': record['version'] = '2'
    elif fault == 'domain': record['valid_from_s'] = np.nan
    elif fault == 'hash': record['source_reference_sha256'] = 'x'*64
    elif fault == 'nested': record['reference'] = deepcopy(record)
    else: record['reference'] = None
    with pytest.raises(ValueError):
        reference_from_record(record)


def test_projection_uses_executed_motion_clock_with_tolerated_saved_clock_roundoff():
    _, terminal, _ = references()
    record = reference_record(terminal)
    record['deferred_reference']['departure_s'] -= 5.e-11
    domain = terminal.departure-2.e-11
    restored = reference_from_record(execution_projection(record, domain,
                                     source_reference_sha256='a'*64))
    assert restored.previous is not None
    np.testing.assert_array_equal(restored.at(domain), terminal.at(domain))
    with pytest.raises(ValueError, match='IS_NOT_A_LIVE_REFERENCE'):
        reference_record(restored)


def test_full3d_c5_deferred_reference_retains_forward_axis_while_non_c5_fails_closed():
    from rm27_non_rl.planning_policy import C5_GENERATOR
    parent, terminal, _ = references()
    c5_ref = replace(terminal, forward_axis=np.array([1., 0., 0.]),
        construction_receipt=dict(generator=C5_GENERATOR,
            construction='LOCAL_C5_COLLARS_OF_FRESH_QUERY_C4',
            forward_axis_nwu=[1., 0., 0.]))
    record = reference_record(c5_ref, include_history=True)
    restored = reference_from_record(record)
    np.testing.assert_array_equal(restored.forward_axis, [1., 0., 0.])
    np.testing.assert_array_equal(restored.forward_values([1.1, 1.5]), c5_ref.forward_values([1.1, 1.5]))
    # Non-C5 deferred or plain references with axis but no forward_segments stay rejected.
    bad_deferred = deepcopy(record)
    bad_deferred['deferred_reference']['construction_receipt']['generator'] = 'DYNAMIC_PARENT_C3_MINIMUM_SNAP'
    with pytest.raises(ValueError, match='INCOMPLETE_SAVED_REFERENCE_FORWARD_COMPONENT'):
        reference_from_record(bad_deferred)
    bad_plain = reference_record(replace(parent, forward_axis=np.array([1., 0., 0.])))
    with pytest.raises(ValueError, match='INCOMPLETE_SAVED_REFERENCE_FORWARD_COMPONENT'):
        reference_from_record(bad_plain)
    mismatched_axis = deepcopy(record)
    mismatched_axis['forward_axis'] = [0., 1., 0.]
    with pytest.raises(ValueError, match='SAVED_REFERENCE_FORWARD_AXIS_MISMATCH'):
        reference_from_record(mismatched_axis)
