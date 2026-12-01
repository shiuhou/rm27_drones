"""CPU-only entry/timing regressions; no planner campaign or physical rollout.

The scheduling tests replace candidate generation with a rejecting stub. Their
small polynomial fixtures are mathematical unit inputs, not reachable states.
"""
import ast
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from rm27_contact_physics.control import Septic
from rm27_contact_physics.model import TargetState, VehicleEstimate
from rm27_exchange.non_rl_navigation import NONRL
from rm27_exchange.non_rl_planning import no_integration
from rm27_non_rl import arrival_selection, state_handover
from rm27_non_rl.asm2_contact_control import Observation, Reference


@pytest.fixture(autouse=True)
def prohibit_physical_integration():
    with no_integration():
        yield


def _parent(position=None, velocity=None, acceleration=None, jerk=None):
    start = tuple(np.asarray(value, dtype=float) for value in (
        [.4, .002, 1.11] if position is None else position,
        [.45, 0., -.02] if velocity is None else velocity,
        [-.2, .03, .05] if acceleration is None else acceleration,
        [.1, -.02, .04] if jerk is None else jerk))
    p, v, a, j = start
    duration = 2.
    end = (p + v*duration + .5*a*duration**2 + j*duration**3/6,
           v + a*duration + .5*j*duration**2, a + j*duration, j)
    return Reference(Septic(start, end, duration), 1.)


def test_planning_prefix_stops_before_future_and_excludes_truth_inputs(tmp_path):
    import gzip
    import json
    from rm27_exchange.non_rl_planning_inputs import _prefix

    path = tmp_path/'trace.jsonl.gz'
    rows = [dict(time_s=t, estimate=dict(state_time_s=t), issued_motors=[.3]*4,
                 truth_offline=dict(forbidden='never enter planner')) for t in (0., .005)]
    with gzip.open(path, 'wt') as stream:
        for row in rows:
            stream.write(json.dumps(row)+'\n')
        # A parser attempting to inspect even one suffix row would fail here.
        stream.write('INVALID FUTURE ROW\n')
    selected = _prefix(path, .005)
    assert [row['time_s'] for row in selected] == [0., .005]
    assert all('truth_offline' not in row for row in selected)
    with pytest.raises(ValueError, match='Registered query row is unavailable'):
        _prefix(path, .003)


@pytest.mark.parametrize('phase', [None, 0, 'false', False, True])
def test_normal_feedback_prefix_requires_explicit_phase_without_reading_future(tmp_path, phase):
    import gzip
    import json
    from rm27_exchange.non_rl_planning_inputs import _prefix
    row = dict(time_s=0., estimate={})
    if phase is not None:
        row['terminal_normal_feedback_active'] = phase
    path = tmp_path/'trace.jsonl.gz'
    with gzip.open(path, 'wt') as stream:
        stream.write(json.dumps(row)+'\nINVALID FUTURE ROW\n')
    assert len(_prefix(path, 0.)) == 1  # Old configurations retain compatibility.
    if type(phase) is bool:
        assert _prefix(path, 0., require_normal_feedback_phase=True)[0][
            'terminal_normal_feedback_active'] is phase
    else:
        with pytest.raises(ValueError, match='explicit boolean phase history'):
            _prefix(path, 0., require_normal_feedback_phase=True)


def _inputs():
    parent = _parent()
    p, v, _, _ = parent.at(1.)
    state = VehicleEstimate(p + [.003, -.001, .002], v + [.005, .001, 0.],
                            np.eye(3), np.array([.01, -.02, .03]), 1.,
                            'SENSOR_ESTIMATED_SYNTHETIC')
    target = TargetState(np.array([1., 0., 1.]), np.array([-.46, 0., .89]),
                         np.zeros((3, 3)), 1., source='REGISTERED_STATIC_MAP')
    config = dict(forward_braking_s=.33, contact_alignment_s=.04, control_dt_s=.005,
        plan_apply_lead_s=.06, plan_period_s=.2, max_observation_age_s=.09,
        plan_wall_deadline_s=.03, plan_blend_s=[.5],
        green_guidance=dict(inverse_arrival=dict(duration_bounds_s=[.5, 2.5],
            contracts=[dict(eligible=True, distance_m=.44, parameters=[.48, .11, -.04, 1.03])])))
    return Observation(state, target), parent, config


def _search_context():
    observation, parent, config = _inputs()
    estimate = dict(epoch_id=3, world_alignment_observed=True, covariance=None,
        channels={key:dict(valid=True, acquisition_s=.98, delivery_s=.99,
                          represented_s=1., epoch_id=3)
                  for key in ('position', 'velocity', 'attitude', 'body_rate')})
    tracker = SimpleNamespace(expected_activation=np.ones(4)*.35,
                               activation_at=lambda lead, command: np.asarray(command).copy())
    settings = dict(fixed_grid=True, nominal_duration_policy='EXISTING_INVERSE_SEED',
        handover_leads_s=[.06, .11, .16], terminal_durations_s=[.84, 1.05, 1.26],
        maximum_candidates_per_query=9, diagnostic_wall_limit_s=2.,
        dense_sample_s=.001, scene_sample_s=.005)
    return observation, estimate, parent, tracker, config, settings


@pytest.mark.parametrize('speed', [.45, 0., -.1])
def test_seed_matches_archived_original_adaptive_duration_initial_guess(speed):
    observation, parent, config = _inputs()
    parent = _parent(velocity=[speed, 0., -.02])
    source = NONRL/'artifacts/asm2_handover/inverse_arrival_01/dev04/runtime_sources/arrival_selection.py'
    node = next(node for node in ast.parse(source.read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name == 'adaptive_duration')
    # Execute only the archived function. A zero-cost objective makes its first
    # guess observable without optimization or real candidate generation.
    reference = SimpleNamespace(forward_axis=np.array([1., 0., 0.]),
        samples=lambda times: (np.zeros((len(times), 3)),
            np.tile([.3, 0., 0.], (len(times), 1)),
            np.zeros((len(times), 3)), np.zeros((len(times), 3))))
    namespace = dict(np=np, Septic=lambda *args: None,
        control=SimpleNamespace(Reference=lambda *args, **kwargs: reference,
                                coordinate_braking=lambda ref, *args: ref))
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), namespace)
    geometry = SimpleNamespace(terminal=lambda *args: (np.ones(3), np.zeros(3), np.zeros(3), np.eye(3)))
    original, receipt = namespace['adaptive_duration'](
        observation, parent, geometry, config, 1., lambda: 0.)
    duration, report = arrival_selection.entry_duration_seed(observation, parent, config,
        require_forward_motion=False)
    assert receipt['calls'] == 1
    assert duration == pytest.approx(original[0], abs=1e-14)
    assert config['green_guidance']['inverse_arrival']['duration_bounds_s'][0] <= duration <= config['green_guidance']['inverse_arrival']['duration_bounds_s'][1]


def test_seed_depends_on_parent_distance_speed_and_reports_unmodified_acceleration_jerk():
    observation, parent, config = _inputs()
    before = deepcopy(parent.trajectory.c)
    duration, report = arrival_selection.entry_duration_seed(observation, parent, config)
    farther, _ = arrival_selection.entry_duration_seed(observation, _parent(position=[.35, .002, 1.11]), config)
    faster, _ = arrival_selection.entry_duration_seed(observation, _parent(velocity=[.50, 0., -.02]), config)
    altered, changed = arrival_selection.entry_duration_seed(observation,
        _parent(acceleration=[-.4, .03, .05], jerk=[.3, -.02, .04]), config)
    assert farther > duration > faster
    # The extracted heuristic uses p/v. Nonzero a/j remain gate inputs rather
    # than being falsely presented as new duration-optimization variables.
    assert altered == pytest.approx(duration)
    assert report['parent_acceleration_forward_m_s2'] == pytest.approx(-.2)
    assert report['parent_jerk_forward_m_s3'] == pytest.approx(.1)
    assert changed['parent_acceleration_forward_m_s2'] == pytest.approx(-.4)
    assert changed['parent_jerk_forward_m_s3'] == pytest.approx(.3)
    np.testing.assert_array_equal(parent.trajectory.c, before)
    np.testing.assert_allclose(report['required_position_m'], [.56, 0., 1.11])
    np.testing.assert_allclose(report['required_velocity_m_s'], [.48, 0., -.04])
    assert report['actual_state_requires_revalidation'] is True
    assert report['physical_reachability'] == 'NOT_RUN'
    assert report['parent_boundary'] == 'PRESERVED_P_V_A_J'
    assert report['uncertainty'] == 'UNCALIBRATED_REQUIREMENT'


@pytest.mark.parametrize('source', ['SYNTHETIC_SENSORS', 'SENSOR_ESTIMATE', 'SENSOR_ESTIMATED_SYNTHETIC'])
def test_seed_accepts_known_synthetic_sources_without_relabeling(source):
    observation, parent, config = _inputs()
    observation = replace(observation, vehicle=replace(observation.vehicle, source=source))
    arrival_selection.entry_duration_seed(observation, parent, config)
    assert observation.vehicle.source == source


@pytest.mark.parametrize('source', ['GROUND_TRUTH', 'MUJOCO_ORACLE', 'UNREGISTERED'])
def test_seed_rejects_truth_or_unknown_source(source):
    observation, parent, config = _inputs()
    observation = replace(observation, vehicle=replace(observation.vehicle, source=source))
    with pytest.raises(ValueError, match='SENSOR_STATE_REQUIRED'):
        arrival_selection.entry_duration_seed(observation, parent, config)


@pytest.mark.parametrize('speed', [0., -.1, float('nan')])
def test_seed_rejects_unavailable_forward_motion(speed):
    observation, parent, config = _inputs()
    if np.isfinite(speed):
        parent = _parent(velocity=[speed, 0., 0.])
    else:
        values = list(parent.at(1.))
        values[1] = np.array([speed, 0., 0.])
        parent = SimpleNamespace(at=lambda when: tuple(values))
    with pytest.raises(ValueError, match='NONPOSITIVE_APPROACH_SPEED'):
        arrival_selection.entry_duration_seed(observation, parent, config)


def test_seed_without_eligible_requirements_does_not_fabricate_one():
    observation, parent, config = _inputs()
    config['green_guidance']['inverse_arrival']['contracts'][0]['eligible'] = False
    with pytest.raises(ValueError, match='NO_INVERSE_REQUIREMENTS'):
        arrival_selection.entry_duration_seed(observation, parent, config)


@pytest.mark.parametrize('policy', ['EXISTING_INVERSE_SEED', None, 'MISSING_REQUIREMENTS'])
def test_per_lead_seed_keeps_nine_stub_attempts_and_original_no_policy_behavior(monkeypatch, policy):
    observation, estimate, parent, tracker, config, settings = _search_context()
    if policy is None:
        settings.pop('nominal_duration_policy')
    if policy == 'MISSING_REQUIREMENTS':
        config['green_guidance'].pop('inverse_arrival')
    expected = []
    for lead in settings['handover_leads_s']:
        when = observation.vehicle.timestamp + lead
        if policy == 'EXISTING_INVERSE_SEED':
            predicted = replace(observation, vehicle=replace(observation.vehicle, timestamp=when))
            seed, _ = arrival_selection.entry_duration_seed(predicted, parent, config)
            durations = [factor*seed for factor in (.8, 1., 1.2)]
        else:
            durations = settings['terminal_durations_s']
        expected.extend((when, duration) for duration in durations)
    calls = []

    def reject(obs, parameters, geometry, actual_tracker, previous, activation, *,
               diagnostics, prepared_boundary):
        assert previous is parent and actual_tracker is tracker
        np.testing.assert_allclose(prepared_boundary[0][2:], parent.at(obs.vehicle.timestamp)[2:])
        calls.append((obs.vehicle.timestamp, parameters['plan_durations_s'][0]))
        diagnostics.append(dict(rejection='FORWARD_REACCELERATION', feasible=False))
        return None

    def no_refinement(*args, **kwargs):
        raise AssertionError('fixed nine-candidate scheduling must not run scalar optimization')

    monkeypatch.setattr(state_handover, '_plan_profile', reject)
    monkeypatch.setattr(arrival_selection, 'adaptive_duration', no_refinement)
    geometry = SimpleNamespace(terminal=lambda *args: (
        np.array([3., 0., 1.]), np.zeros(3), np.zeros(3), np.eye(3)))
    report, reference = state_handover.search(observation, estimate, parent, tracker, np.ones(4)*.35,
        geometry, None, config, settings, clock=lambda: 0.)
    np.testing.assert_allclose(calls, expected, atol=1e-14, rtol=0)
    assert len(report['candidates']) == 9 and reference is None
    assert all(row['generated'] and not row['runtime_adoption'] for row in report['candidates'])
    if policy == 'MISSING_REQUIREMENTS':
        assert all(row['entry_requirement']['status'] == 'UNAVAILABLE_NO_INVERSE_REQUIREMENTS'
                   for row in report['candidates'])
    elif policy is None:
        assert all(row['entry_requirement'] is None for row in report['candidates'])


@pytest.mark.parametrize('inverse_arrival', [False, True])
def test_real_rejecting_generator_does_not_mutate_shared_nested_candidate_config(monkeypatch, inverse_arrival):
    observation, estimate, parent, tracker, config, settings = _search_context()
    settings.pop('nominal_duration_policy')
    if not inverse_arrival:
        config['green_guidance'].pop('inverse_arrival')
    config.update(moving_braking_boundary=True,
        contact_planning=dict(read_only_sentinel=[dict(value='preserve')]),
        release_profiles=[dict(id='preserve', nested=[1, 2])])
    tracker.dt = config['control_dt_s']
    held = np.full(4, .35)
    next_observation = replace(observation, vehicle=replace(observation.vehicle,
        position=observation.vehicle.position+[.002, -.001, .001],
        velocity=observation.vehicle.velocity+[.003, -.001, 0.]))
    next_parent = _parent(position=[.405, .002, 1.11], velocity=[.44, 0., -.02])
    next_tracker = SimpleNamespace(dt=tracker.dt,
        expected_activation=tracker.expected_activation+.01, activation_at=tracker.activation_at)
    actual_plan = state_handover._plan_profile
    actual_boundary, actual_at = state_handover._profile_boundary, Reference.at
    calls, preparations, parent_reads, terminal_calls = [], [], [], []
    preparing = [None]

    def at(reference, when):
        if reference is preparing[0]:
            parent_reads.append((reference, when))
        return actual_at(reference, when)

    def prepare(obs, parameters, geometry, previous):
        count = len(parent_reads)
        preparing[0] = previous
        try:
            boundary = actual_boundary(obs, parameters, geometry, previous)
        finally:
            preparing[0] = None
        assert len(parent_reads) == count+1
        expected_parent = previous.at(obs.vehicle.timestamp)
        start, end, frame = boundary
        np.testing.assert_allclose(start[:2], expected_parent[:2] if inverse_arrival else
                                   (obs.vehicle.position, obs.vehicle.velocity), atol=1e-12, rtol=0)
        np.testing.assert_allclose(start[2:], expected_parent[2:], atol=1e-12, rtol=0)
        preparations.append(dict(boundary=boundary, when=obs.vehicle.timestamp,
            previous=previous, before=deepcopy(boundary)))
        return boundary

    def plan(obs, parameters, *args, **kwargs):
        assert parameters is not config
        assert parameters['green_guidance'] is config['green_guidance']
        assert parameters['contact_planning'] is config['contact_planning']
        assert parameters['plan_blend_s'] is not config['plan_blend_s']
        assert 'release_profiles' not in parameters
        assert kwargs['prepared_boundary'] is preparations[-1]['boundary']
        calls.append(dict(when=obs.vehicle.timestamp, duration=parameters['plan_durations_s'][0],
                          boundary=kwargs['prepared_boundary'], activation=args[3].copy()))
        return actual_plan(obs, parameters, *args, **kwargs)

    # A mathematical endpoint deliberately beyond the deceleration budget makes
    # the actual Septic/braking/sampling path reject before motor/scene work.
    # This is a mutation regression, not evidence of a reachable contact state.
    def terminal(*args):
        terminal_calls.append(args)
        return np.array([3., 0., 1.]), np.zeros(3), np.zeros(3), np.eye(3)

    geometry = SimpleNamespace(terminal=terminal)
    monkeypatch.setattr(Reference, 'at', at)
    monkeypatch.setattr(state_handover, '_profile_boundary', prepare)
    monkeypatch.setattr(state_handover, '_plan_profile', plan)
    inputs = ((observation, estimate, parent, tracker, held),
              (next_observation, deepcopy(estimate), next_parent, next_tracker, held+.02))
    for query_index, (obs, est, previous, actual_tracker, command) in enumerate(inputs):
        before = deepcopy((config, settings, est))
        arrays = [obs.vehicle.position, obs.vehicle.velocity, previous.trajectory.c,
                  actual_tracker.expected_activation, command]
        before_arrays = [value.copy() for value in arrays]
        report, reference = state_handover.search(obs, est, previous, actual_tracker,
            command, geometry, None, config, settings, clock=lambda: 0.)
        assert reference is None and len(report['candidates']) == 9
        assert len(preparations) == len(terminal_calls) == 3*(query_index+1)
        assert len(calls) == 9*(query_index+1)
        assert all(row['generated'] and row['reason'] == 'FORWARD_REACCELERATION'
                   and row['attempts'][-1]['maximum_forward_acceleration_m_s2'] > .01
                   for row in report['candidates'])
        assert (config, settings, est) == before
        for value, saved in zip(arrays, before_arrays):
            np.testing.assert_array_equal(value, saved)
        for lead_index in range(3):
            prepared = preparations[query_index*3+lead_index]
            triplet = calls[query_index*9+lead_index*3:query_index*9+(lead_index+1)*3]
            assert prepared['previous'] is previous
            assert prepared['when'] == pytest.approx(obs.vehicle.timestamp+settings['handover_leads_s'][lead_index])
            assert [call['duration'] for call in triplet] == settings['terminal_durations_s']
            assert all(call['boundary'] is prepared['boundary'] for call in triplet)
            for call in triplet:
                np.testing.assert_array_equal(call['activation'], command)
    assert len({id(prepared['boundary']) for prepared in preparations}) == 6
    for prepared in preparations:
        for current, saved in zip(prepared['boundary'], prepared['before']):
            np.testing.assert_array_equal(current, saved)
    assert not np.allclose(preparations[0]['boundary'][0][0], preparations[3]['boundary'][0][0])


def test_seed_work_consumes_shared_deadline_instead_of_restarting_it(monkeypatch):
    observation, estimate, parent, tracker, config, settings = _search_context()
    now = [0.]
    actual_seed = arrival_selection.entry_duration_seed

    def seed(*args):
        now[0] = .02  # Spent before candidate generation, beyond outer 10 ms.
        return actual_seed(*args)

    def unexpected_generation(*args, **kwargs):
        raise AssertionError('seed computation consumed the shared deadline')

    monkeypatch.setattr(arrival_selection, 'entry_duration_seed', seed)
    monkeypatch.setattr(state_handover, '_plan_profile', unexpected_generation)
    report, reference = state_handover.search(observation, estimate, parent, tracker, np.ones(4)*.35,
        None, None, config, settings, clock=lambda: now[0], wall_deadline=.01)
    assert report['elapsed_s'] == .02 < config['plan_wall_deadline_s']
    assert reference is None and report['within_online_deadline'] is False
    assert len(report['candidates']) == 9
    assert all(row['reason'] == 'BUDGET' and not row['generated'] for row in report['candidates'])


def test_seed_policy_keeps_tracking_rejection_before_generation(monkeypatch):
    observation, estimate, parent, tracker, config, settings = _search_context()
    config['green_guidance']['tracking_feedback'] = True

    def unexpected_generation(*args, **kwargs):
        raise AssertionError('unsettled tracking must not reach candidate generation')

    monkeypatch.setattr(state_handover, '_plan_profile', unexpected_generation)
    monkeypatch.setattr(arrival_selection, 'tracking_margin', lambda *args, **kwargs: {'passed': False})
    report, reference = state_handover.search(observation, estimate, parent, tracker, np.ones(4)*.35,
        None, None, config, settings, clock=lambda: 0.)
    assert reference is None and len(report['candidates']) == 9
    assert all(row['reason'] == 'TRACKING_NOT_SETTLED' and not row['generated']
               and row['entry_requirement']['policy'] == 'EXISTING_INVERSE_SEED'
               for row in report['candidates'])


def test_optional_seed_policy_explicitly_rejects_reverse_parent_without_generation(monkeypatch):
    observation, estimate, _, tracker, config, settings = _search_context()
    parent = _parent(velocity=[-.1, 0., -.02])

    def forbidden(*args, **kwargs):
        raise AssertionError('reverse parent must be refused before generation')

    monkeypatch.setattr(state_handover, '_plan_profile', forbidden)
    report, reference = state_handover.search(observation, estimate, parent, tracker, np.ones(4)*.35,
        None, None, config, settings, clock=lambda: 0.)
    assert reference is None and len(report['candidates']) == 9
    assert all(r['reason']=='NONPOSITIVE_APPROACH_SPEED' and not r['generated'] for r in report['candidates'])


def test_whole_query_cost_includes_completed_body_and_final_ledger(monkeypatch):
    from rm27_exchange import non_rl_planning as planning

    now = [10.]
    received = []

    def completed_body(context, case, **kwargs):
        received.append(kwargs['began'])
        now[0] += .05  # Represents setup, config hashing and ledger finalization.
        return dict(elapsed_s=.002, candidates=[dict(deadline='PASS')])

    monkeypatch.setattr(planning, '_query', completed_body)
    monkeypatch.setattr(planning, 'time', SimpleNamespace(perf_counter=lambda: now[0]))
    report = planning.query({}, {}, mode='cold', registration={'deadline_s': .03})
    assert received == [10.]
    assert report['pre_finalization_elapsed_s'] == .002
    assert report['elapsed_s'] == pytest.approx(.05)
    assert report['whole_query_within_30ms'] is False
    assert report['candidates'][0]['deadline'] == 'FAIL'


def test_parent_content_is_hashed_once_for_nine_rows_inside_whole_query_timer(monkeypatch):
    from rm27_exchange import non_rl_planning as planning
    from rm27_non_rl import green_guidance

    observation, estimate, parent, tracker, config, settings = _search_context()
    estimate['state_time_s'] = observation.vehicle.timestamp
    config['green_guidance']['search'] = settings
    context = dict(config=config, estimate=estimate, observation=observation,
        parent=parent, tracker=tracker, held=np.full(4, .35), geometry=None,
        clearance=None, mapping=dict(marker_center_m=[1., 0., 1.]),
        provenance=dict(command_history=dict(complete=True)))
    case = dict(id='unit_bookkeeping', source='MATHEMATICAL_CPU_FIXTURE',
        query_time_s=1., durations_s=[.84, 1.05, 1.26])
    registration = dict(leads_s=[.06, .11, .16], deadline_s=.03,
                        maximum_diagnostic_per_query_s=.75)
    actual_content, actual_digest = planning.reference_content, planning.digest
    expected_hash = actual_digest(actual_content(parent))
    now, serialized, hash_times = [10.], [], []

    def content(reference):
        assert reference is parent
        value = actual_content(reference)
        serialized.append(value)
        return value

    def digest(value):
        if serialized and value is serialized[-1]:
            hash_times.append(now[0])
            now[0] += .04  # Parent hashing alone exhausts the whole-query budget.
        return actual_digest(value)

    class Guide:
        def __init__(self, *args):
            pass

        def evaluate_terminal(self, *args, **kwargs):
            assert kwargs['wall_deadline'] == pytest.approx(10.03)
            rows = [dict(identity=f'candidate_{i}', status='NOT_RUN', reason='BUDGET',
                         generated=False, runtime_adoption=False) for i in range(9)]
            return dict(candidates=rows, selected=None, reason='NO_SCREENED_CANDIDATE'), None

    monkeypatch.setattr(green_guidance, 'GreenGuidance', Guide)
    monkeypatch.setattr(planning, 'reference_content', content)
    monkeypatch.setattr(planning, 'digest', digest)
    monkeypatch.setattr(planning, 'time', SimpleNamespace(perf_counter=lambda: now[0]))
    report = planning.query(context, case, mode='cold', registration=registration)
    assert len(serialized) == 1 and hash_times == [10.]
    assert len(report['candidates']) == 9
    assert {row['parent_sha256'] for row in report['candidates']} == {expected_hash}
    assert report['elapsed_s'] == pytest.approx(.04)
    assert report['whole_query_within_30ms'] is False
    assert all(row['deadline'] == 'FAIL' for row in report['candidates'])
    assert report['adjustments'] == []


def test_completed_registration_cannot_restart_or_overwrite_queries(tmp_path):
    import json
    from rm27_exchange.non_rl_entry_feedback import execute

    registration = tmp_path/'registration.json'
    registration.write_text(json.dumps({'scope': 'N1_B_ENTRY_TIMING_FEEDBACK_OFFLINE_ONLY'}))
    evidence = tmp_path/'queries.jsonl'
    evidence.write_text('preserved existing evidence\n')
    with pytest.raises(FileExistsError, match='already started'):
        execute(registration)
    assert evidence.read_text() == 'preserved existing evidence\n'
