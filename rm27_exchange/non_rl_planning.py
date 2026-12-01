"""Bounded N1-B recorded-prefix planning; never integrate or authorize contact."""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
from dataclasses import replace
import gzip
import json
from pathlib import Path
import time
from unittest.mock import patch

import mujoco
import numpy as np

from .handover import (Blocked, HandoverRegistry, admit_snapshot, digest,
                       _validated_structure)
from .non_rl_navigation import ROOT, NONRL, NonRLHandoverGate, reference_content, file_hash

RUNS = NONRL / '.agents/runs/n1_b_offline'
INTEGRATORS = ('mj_step', 'mj_step1', 'mj_step2', 'mj_Euler', 'mj_RungeKutta',
               'mj_implicit', 'mj_integratePos')


@contextmanager
def no_integration():
    """Static kinematics/collision queries are allowed; physics is forbidden."""
    with ExitStack() as stack:
        for name in INTEGRATORS:
            if hasattr(mujoco, name):
                stack.enter_context(patch.object(mujoco, name, side_effect=AssertionError(
                    'N1-B has zero integration budget: '+name)))
        yield


def candidate_ledger(row, context, case, *, parent_sha256=None):
    """Retain unexecuted stages; do not infer margins absent from the validator."""
    reason = row.get('reason')
    attempts = row.get('attempts', [])
    rejection = attempts[-1].get('rejection') if attempts else reason
    stages = {key:'NOT_RUN' for key in ('generation', 'endpoint', 'dynamics',
                                      'geometry', 'recovery_margin', 'continuity')}
    generated = bool(row.get('generated'))
    if generated:
        stages['generation'] = 'PASS'
        stages['endpoint'] = 'DEFINED_BY_EXISTING_TERMINAL_MODEL_NOT_SEPARATELY_QUALIFIED'
        stages['dynamics'] = ('FAIL' if rejection in ('FORWARD_BRAKING_BOUNDARY',
            'FORWARD_REACCELERATION', 'FLIGHT_ENVELOPE', 'SPEED_TILT_OR_VERTICAL_FORCE',
            'RATE_OR_MOTOR_AUTHORITY', 'INITIAL_TRACKER_SATURATION') else 'PASS')
    if rejection == 'CONTACT_GEOMETRY_OR_RESERVE':
        stages['geometry'] = 'FAIL_UNRESOLVED_GEOMETRY_OR_RESERVE'
    if row.get('independent'):
        stages['geometry'] = row['independent']['status']
        stages['recovery_margin'] = 'LOCAL_COAST_PROXY_ONLY'
    if row.get('scene'):
        stages['geometry'] = 'SAMPLED_PASS' if row['scene']['passed'] else 'FAIL'
    if row.get('status') == 'OFFLINE_FEASIBLE':
        stages['continuity'] = 'PASS'
    margins = {k:v for attempt in attempts for k,v in attempt.items()
               if k not in ('profile', 'duration_s', 'blend_s', 'rejection', 'feasible')}
    if row.get('tracking'):
        margins['tracking'] = row['tracking']
    if rejection == 'FORWARD_BRAKING_BOUNDARY':
        _,_,a,j = context['parent'].at(row['state']['handover_s'])
        margins.update(parent_acceleration_norm_m_s2=float(np.linalg.norm(a)),
            parent_jerk_norm_m_s3=float(np.linalg.norm(j)),
            legacy_zero_derivative_tolerance=1e-8,
            note='Mixed derivative norm is a legacy generator assumption, not a physical unitful safety margin')
    checked = row.get('independent', {})
    for key in ('contact_point_tangent_max_m_s', 'contact_point_normal_range_m_s',
                'minimum_finite_edge_margin_m', 'minimum_precontact_hull_plane_gap_m',
                'minimum_position_margin_m', 'motor_demand', 'footprint_reserve'):
        if key in checked:
            margins[key] = checked[key]
    return dict(row, source_id=case['source'], query_id=case['id'],
        state_time_s=context['estimate']['state_time_s'],
        lead_s=row.get('state', {}).get('handover_s', case['query_time_s'])-case['query_time_s'],
        parent_sha256=(digest(reference_content(context['parent']))
                       if parent_sha256 is None else parent_sha256),
        estimator_epoch=context['estimate']['epoch_id'],
        command_history=context['provenance']['command_history'],
        stages=stages, numeric_margins=margins,
        unexposed_margins='UNKNOWN_NOT_FABRICATED_FROM_COARSE_REJECTION',
        generated=generated, offline_eligible=row.get('status')=='OFFLINE_FEASIBLE',
        software_accepted=False, software_dispatched=False, physically_adopted='NOT_RUN')


def prepare_boundary(context, case):
    """Reconstruct the producer's already-maintained prefix before query time."""
    if case['id'] != 'n1a_first_query':
        return
    source = ROOT/case['source']
    registry = HandoverRegistry.from_dict(json.loads((source/'registry.json').read_text()))
    gate = NonRLHandoverGate(registry, context['config'])
    with gzip.open(source/'commands.jsonl.gz', 'rt') as stream:
        for row in map(json.loads, stream):
            if row['time_s'] >= case['query_time_s']-1e-9:
                break
            gate.commands.append(row)
            gate.command_prefix_sha256 = digest(dict(previous=gate.command_prefix_sha256, issued=row))
    gate.model_activation = context['tracker'].expected_activation.copy()
    context['boundary_gate'] = gate


def _query(context, case, *, mode, variation=None, moving_boundary=False,
           registration=None, nominal_duration_policy=None, began):
    from rm27_non_rl.green_guidance import GreenGuidance, approach_reference
    from rm27_non_rl.asm2_guidance import adjustment_feasible, continuous
    from rm27_non_rl.state_handover import opportunities
    from .handover_consumers import project_estimated_values

    reg = registration if registration is not None else json.loads((RUNS/'registration.json').read_text())
    config = deepcopy(context['config'])
    if moving_boundary:
        if case['id'] != 'n1a_first_query' or not (RUNS/'fix_2_registration.json').exists():
            raise ValueError('Unregistered moving-boundary intervention')
        config['moving_braking_boundary'] = True
    settings = config['green_guidance']['search']
    settings.update(fixed_grid=True, handover_leads_s=reg['leads_s'],
        terminal_durations_s=case['durations_s'], maximum_candidates_per_query=9,
        diagnostic_wall_limit_s=reg['maximum_diagnostic_per_query_s'])
    if nominal_duration_policy is not None:
        if nominal_duration_policy != 'EXISTING_INVERSE_SEED':
            raise ValueError('UNSUPPORTED_NOMINAL_DURATION_POLICY')
        settings['nominal_duration_policy'] = nominal_duration_policy
    estimate, observation = deepcopy(context['estimate']), context['observation']
    if variation in ('lateral_position', 'forward_velocity'):
        key = 'position_m' if variation == 'lateral_position' else 'velocity_m_s'
        axis, amount = (1, .01) if variation == 'lateral_position' else (0, .02)
        estimate[key][axis] += amount
        observation = replace(observation, vehicle=replace(observation.vehicle,
            **{('position' if axis == 1 else 'velocity'):np.asarray(estimate[key])}))
    guide = GreenGuidance(config, context['clearance'], context['mapping']['marker_center_m'])
    guide.current = context['parent']
    now = observation.vehicle.timestamp
    history = deepcopy(context['provenance']['command_history'])
    if variation == 'missing_history':
        history['complete'] = False
    limit = reg['maximum_diagnostic_per_query_s'] if mode == 'diagnostic' else reg['deadline_s']
    deadline = began+limit
    boundary = dict(status='NOT_ADMITTED_FOR_RUNTIME',
        reason='Historical authority/qualified actuator command records unavailable; no backfill')
    result = dict(query_id=case['id'], mode=mode, variation=variation,
        intervention='EXISTING_MOVING_BOUNDARY_BRANCH' if moving_boundary else None,
        input_provenance=context['provenance'], candidates=[], adjustments=[],
        physical_adoption='NOT_RUN', safe_exit='NOT_RUN', contact_recovery='NOT_RUN')
    try:
        if not history['complete']:
            raise Blocked('INCOMPLETE_COMMAND_HISTORY')
        if variation == 'parent_identity':
            from rm27_non_rl.asm2_guidance import PendingPlan
            reservation = PendingPlan(context['parent'], 'TERMINAL', 1, 0,
                estimate['epoch_id'], now, now, now, now+.06)
            reason = reservation.invalid_reason(now=now, parent=1,
                epoch=estimate['epoch_id'], valid=True)
            if reason:
                raise Blocked(reason)
        if case['id'] == 'n1a_first_query':
            gate = context['boundary_gate']
            registry = gate.registry
            snapshot = gate.snapshot(estimate, context['tracker'])
            admit_snapshot(snapshot, registry, now_s=now)
            projection = project_estimated_values(snapshot, registry, now_s=now)
            # The actual adapter values, not the trace truth, enter the planner.
            observation = replace(observation, vehicle=replace(observation.vehicle,
                **{key:np.asarray(value) for key,value in projection['values'].items()}))
            boundary = dict(status='ADMITTED_UNTRUSTED_NONCONTACT_ONLY', snapshot_sha256=digest(snapshot),
                authority='ARCHIVED_N1_A_PREFIX_ONLY_NO_NEW_TERMINAL_LEASE', trusted=False)
        report, reference = guide.evaluate_terminal(observation, estimate, context['tracker'],
            context['geometry'], context['held'], diagnostic=mode=='diagnostic', wall_deadline=deadline)
        result['search'] = report
        parent_sha256 = digest(reference_content(context['parent'])) if report['candidates'] else None
        result['candidates'] = [candidate_ledger(row, context, case, parent_sha256=parent_sha256)
                                for row in report['candidates']]
        # Reuse the same existing adjustment generator and gates, within the
        # remaining WHOLE-query budget; no new reference is dispatched.
        if report.get('selected') is None and time.perf_counter() < deadline:
            predicted = opportunities(observation, estimate, context['parent'], context['tracker'],
                context['held'], config, settings)[0]
            if (reg.get('guidance_policy') == 'EXISTING_GUIDED_ARRIVAL'
                    and config['green_guidance'].get('inverse_arrival')):
                from rm27_non_rl.arrival_selection import guided_arrival
                proposals = [(f'INVERSE_ARRIVAL_{index}', ref, requirement)
                    for index, (_, ref, requirement) in enumerate(guided_arrival(
                        predicted.observation, context['tracker'], config, context['parent']))][:3]
                adjustment_config = guide.adjustment_config
            else:
                proposals = [(kind, None, None) for kind in ('SLOW', 'APPROACH', 'BRAKE')]
                adjustment_config = config
            for kind, ref, requirement in proposals:
                if time.perf_counter() >= deadline:
                    break
                if ref is None:
                    ref = approach_reference(predicted.observation, context['tracker'], config,
                        context['mapping']['marker_center_m'], context['parent'], kind=kind)
                passed = adjustment_feasible(predicted.observation, ref, context['tracker'],
                    adjustment_config, predicted.activation)
                reason = None if passed else 'GUIDANCE_DYNAMICS'
                if passed:
                    passed, reason = context['clearance'].check(ref, ref.start, deadline)
                if passed:
                    passed = continuous(context['parent'], ref, ref.start,
                        context['tracker'], predicted.observation.vehicle)
                    reason = None if passed else 'GUIDANCE_DISCONTINUITY'
                result['adjustments'].append(dict(kind=kind, offline_eligible=bool(passed),
                    reason=reason, requirement=requirement,
                    endpoint_m=ref.at(ref.end)[0].tolist(),
                    endpoint_velocity_m_s=ref.at(ref.end)[1].tolist(),
                    software_dispatched=False, physically_adopted='NOT_RUN'))
                if passed:
                    break
        result['reason'] = report['reason']
        result['terminal_dispatch'] = ('BLOCKED_EXISTING_NONCONTACT_AUTHORITY_SCOPE'
            if report.get('selected') else 'NO_ELIGIBLE_TERMINAL')
    except (Blocked, ValueError, RuntimeError) as exc:
        result['reason'] = str(exc)
    elapsed = time.perf_counter()-began
    result.update(boundary=boundary, elapsed_s=elapsed,
        planning_config_sha256=digest(config),
        whole_query_within_30ms=elapsed<=reg['deadline_s'],
        diagnostic_only=mode=='diagnostic', generated=sum(r['generated'] for r in result['candidates']),
        offline_eligible=sum(r['offline_eligible'] for r in result['candidates']),
        software_accepted=0, software_dispatched=0, physically_adopted='NOT_RUN',
        full_success_path_timing='NOT_RUN' if not result.get('search',{}).get('selected') else
            'INCOMPLETE_TERMINAL_AUTHORITY_AND_APPLICATION_NOT_EXECUTED',
        runtime_truth_used=False, integrator_calls=0)
    for row in result['candidates']:
        row.update(freshness='PASS_AT_QUERY_ONLY', deadline='PASS' if elapsed<=reg['deadline_s'] else 'FAIL')
    return result


def query(context, case, *, mode, variation=None, moving_boundary=False,
          registration=None, nominal_duration_policy=None):
    """One deadline includes input preparation and completed result bookkeeping."""
    began = time.perf_counter()
    reg = registration if registration is not None else json.loads((RUNS/'registration.json').read_text())
    result = _query(context, case, mode=mode, variation=variation,
        moving_boundary=moving_boundary, registration=reg,
        nominal_duration_policy=nominal_duration_policy, began=began)
    # The body has finished config hashing, aggregation and ledger fields. Its
    # early timestamp is kept for diagnosing historical accounting differences.
    result['pre_finalization_elapsed_s'] = result['elapsed_s']
    elapsed = time.perf_counter()-began
    result['elapsed_s'] = elapsed
    result['whole_query_within_30ms'] = elapsed <= reg['deadline_s']
    for row in result['candidates']:
        row['deadline'] = 'PASS' if result['whole_query_within_30ms'] else 'FAIL'
    return result


def main():
    import argparse
    from .non_rl_planning_inputs import load
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', required=True)
    parser.add_argument('--variation', choices=('lateral_position', 'forward_velocity', 'parent_identity', 'missing_history'))
    parser.add_argument('--moving-boundary', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    reg = json.loads((RUNS/'registration.json').read_text())
    case = next(c for c in reg['cases'] if c['id']==args.case)
    for path, expected in case['input_sha256'].items():
        if file_hash(ROOT/path)!=expected:
            raise ValueError('Changed preregistered input: '+path)
    if args.output.exists():
        raise FileExistsError(args.output)
    if args.output.parent.resolve() != RUNS.resolve() or not args.output.name.startswith('query_'):
        raise ValueError('Query evidence must stay in the registered query_ output namespace')
    existing = [r for p in RUNS.glob('query_*.json') for r in json.loads(p.read_text())['queries']]
    modes = ['diagnostic'] if args.variation else reg['primary_runs']
    if len(existing)+len(modes)>reg['maximum_queries'] or sum(r['elapsed_s'] for r in existing)>=reg['maximum_query_compute_wall_s']:
        raise ValueError('Offline query budget exhausted')
    started=time.perf_counter()
    with no_integration():
        context=load(case)
        prepare_boundary(context,case)
        _validated_structure.cache_clear()
        rows=[query(context,case,mode=mode,variation=args.variation,
                    moving_boundary=args.moving_boundary) for mode in modes]
    result=dict(scope='RECORDED_PREFIX_OFFLINE_COUNTERFACTUAL_NOT_PHYSICAL_FLIGHT',
        queries=rows, setup_and_query_wall_s=time.perf_counter()-started, integrator_calls=0,
        future_recorded_suffix_consumed=False,
        source_sha256={str(p.relative_to(ROOT)):file_hash(p) for p in [Path(__file__),
            ROOT/'rm27_exchange/non_rl_planning_inputs.py', NONRL/'rm27_non_rl/state_handover.py',
            NONRL/'rm27_non_rl/green_guidance.py']})
    with args.output.open('x') as stream:
        json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps([dict(query=r['query_id'], mode=r['mode'], reason=r['reason'],
        milliseconds=round(r['elapsed_s']*1000,3), generated=r['generated'],
        eligible=r['offline_eligible']) for r in rows]))


if __name__=='__main__':
    main()
