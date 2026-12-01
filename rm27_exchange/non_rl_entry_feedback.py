"""Preregistered entry/timing comparison using recorded sensor prefixes only.

No candidate state is fabricated, no changed-decision recording suffix is used,
and all physics integration is prohibited. Run once per registration directory.
"""
from collections import Counter
from pathlib import Path
import argparse
import json
import time
from unittest.mock import patch

import numpy as np

from .handover import _validated_structure
from .non_rl_navigation import NONRL, ROOT, file_hash
from .non_rl_planning import no_integration, prepare_boundary, query
from .non_rl_planning_inputs import load

DEFAULT_REGISTRATION = NONRL/'.agents/runs/n1_b_entry_timing/registration.json'


def observed_boundary(context):
    state, target = context['observation'].vehicle, context['observation'].target
    axis = -np.r_[target.normal[:2], 0.]
    axis /= np.linalg.norm(axis)
    p, v, a, j = context['parent'].at(state.timestamp)
    return dict(time_s=state.timestamp,
        estimated_distance_m=float((target.position-state.position)@axis),
        estimated_speed_m_s=float(state.velocity@axis),
        estimated_height_above_plate_center_m=float(state.position[2]-target.position[2]),
        estimated_vertical_speed_m_s=float(state.velocity[2]),
        estimated_position_m=state.position.tolist(), estimated_velocity_m_s=state.velocity.tolist(),
        parent_distance_m=float((target.position-p)@axis), parent_speed_m_s=float(v@axis),
        parent_acceleration_forward_m_s2=float(a@axis), parent_jerk_forward_m_s3=float(j@axis),
        parent_position_residual_m=(state.position-p).tolist(),
        parent_velocity_residual_m_s=(state.velocity-v).tolist(),
        motor_estimate_N=context['tracker'].expected_activation.tolist(),
        command_history=context['provenance']['command_history'],
        trusted=False, covariance=context['estimate'].get('covariance'),
        source='RECORDED_SYNTHETIC_SENSOR_ESTIMATE_NOT_GT')


def derivative_audit(ref, context, duration):
    """Evaluate the already-generated object; never generate another proposal."""
    times = ref.start+np.linspace(0., duration, int(np.ceil(duration/.001))+1)
    values = ref.samples(times)
    axis = ref.forward_axis
    forward_a = values[2]@axis
    speed = values[1]@axis
    parent_a = context['parent'].samples(times)[2]@axis
    peak = int(np.argmax(forward_a))
    violations = np.flatnonzero(forward_a > .01)
    delta_v = speed-np.minimum.accumulate(speed)
    lo, hi = np.asarray(context['config']['flight_box_relative_m'])+context['observation'].target.position
    return dict(sample_dt_max_s=float(np.max(np.diff(times))),
        peak_forward_acceleration_m_s2=float(forward_a[peak]), peak_at_s=float(times[peak]),
        first_acceleration_excess_s=float(times[violations[0]]) if len(violations) else None,
        inherited_parent_acceleration_at_peak_m_s2=float(parent_a[peak]),
        initial_parent_acceleration_m_s2=float(parent_a[0]),
        initial_parent_jerk_m_s3=float(context['parent'].at(ref.start)[3]@axis),
        maximum_forward_speed_rebound_m_s=float(delta_v.max()),
        first_segment_duration_s=ref.forward_segments[0].duration,
        terminal_braking_duration_s=ref.forward_segments[1].duration,
        minimum_position_margin_m=float(min((values[0]-lo).min(), (hi-values[0]).min())),
        initial_splice_pvaj_max_difference=float(np.max(np.abs(
            np.asarray(ref.at(ref.start))-np.asarray(context['parent'].at(ref.start))))),
        offline_polynomial_diagnostic_only=True, physical_reachability='NOT_RUN')


def execute(registration_path):
    from rm27_non_rl import asm2_contact_control as control
    from rm27_non_rl.arrival_selection import entry_duration_seed

    registration_path = Path(registration_path).resolve()
    out = registration_path.parent
    reg = json.loads(registration_path.read_text())
    if reg['scope'] != 'N1_B_ENTRY_TIMING_FEEDBACK_OFFLINE_ONLY':
        raise ValueError('Wrong registration scope')
    query_path, ledger_path = out/'queries.jsonl', out/'ledger.jsonl'
    if any(p.exists() for p in (query_path, ledger_path, out/'receipt.json')):
        raise FileExistsError('Registered batch already started; do not overwrite or spend more queries')
    for relative, expected in reg['protected_sha256'].items():
        if file_hash(ROOT/relative) != expected:
            raise ValueError('Protected input changed before experiment: '+relative)
    started = time.perf_counter()
    queries, ledger, boundaries, setup_rows = [], [], [], []
    original = control.coordinate_braking
    with no_integration(), query_path.open('x') as qstream, ledger_path.open('x') as lstream:
        for case in reg['cases']:
            began = time.perf_counter()
            context = load(case)
            prepare_boundary(context, case)
            setup_rows.append(dict(query_id=case['id'], ingestion_and_static_setup_s=time.perf_counter()-began))
            boundary = observed_boundary(context)
            # Offline explanatory extraction only; never substitutes its desired
            # state into the observation. Online policy recomputes inside timer.
            try:
                _, boundary['navigation_requirement'] = entry_duration_seed(
                    context['observation'], context['parent'], context['config'])
            except ValueError as exc:
                boundary['navigation_requirement'] = dict(status=str(exc))
            boundaries.append(dict(query_id=case['id'], **boundary))
            for policy in reg['policies']:
                for mode in reg['primary_runs']:
                    if (len(queries) >= reg['maximum_queries'] or
                        sum(r['elapsed_s'] for r in queries) >= reg['maximum_query_compute_wall_s'] or
                        time.perf_counter()-started >= reg['maximum_entry_wall_s']):
                        raise RuntimeError('Registered experiment budget reached; partial evidence retained')
                    captured = []

                    def capture(*args, **kwargs):
                        reference = original(*args, **kwargs)
                        captured.append(reference)
                        return reference

                    if mode == 'cold':
                        _validated_structure.cache_clear()
                    with patch.object(control, 'coordinate_braking', capture):
                        call_started = time.perf_counter()
                        result = query(context, case, mode=mode,
                            moving_boundary=case['id']=='n1a_first_query', registration=reg,
                            nominal_duration_policy=policy if policy=='EXISTING_INVERSE_SEED' else None)
                        returned_span = time.perf_counter()-call_started
                    result.update(policy=policy,
                        complete_query_return_span_s=returned_span,
                        cold_definition='MODEL_ALREADY_LOADED_STRUCTURAL_CACHE_CLEARED_NOT_PROCESS_STARTUP',
                        instrumentation='Capture existing polynomial objects; no extra generation')
                    # After measured query: dense diagnostics of the exact objects
                    # that were generated. Never count them as independent gates.
                    generated = [r for r in result['candidates'] if r['generated']]
                    if len(generated) != len(captured):
                        raise RuntimeError('Captured candidate mapping incomplete')
                    for row, ref in zip(generated, captured):
                        row['derivative_audit'] = derivative_audit(ref, context, row['duration_s'])
                        row['forward_coefficients'] = [dict(duration_s=s.duration, coefficients=s.c.tolist())
                                                       for s in ref.forward_segments]
                    for row in result['candidates']:
                        row.update(policy=policy, mode=mode)
                        ledger.append(row)
                        lstream.write(json.dumps(row, allow_nan=False)+'\n')
                    queries.append(result)
                    qstream.write(json.dumps(result, allow_nan=False)+'\n')
                    qstream.flush(); lstream.flush()
                    print(json.dumps(dict(case=case['id'], policy=policy, mode=mode,
                        generated=result['generated'], eligible=result['offline_eligible'],
                        milliseconds=round(result['elapsed_s']*1000, 3))), flush=True)
    counts = Counter(r.get('reason') or 'OFFLINE_FEASIBLE' for r in ledger)
    receipt = dict(scope=reg['scope'], decision='ANALYZE_REGISTERED_RESULTS_BEFORE_NEXT_STAGE',
        registration_sha256=file_hash(registration_path), cases=boundaries, setup=setup_rows,
        queries=len(queries), ledger_rows=len(ledger), generated=sum(r['generated'] for r in ledger),
        offline_eligible=sum(r['offline_eligible'] for r in ledger),
        software_accepted=0, software_dispatched=0, physically_adopted='NOT_RUN',
        query_compute_wall_s=sum(r['elapsed_s'] for r in queries),
        ingestion_queries_and_dense_audit_wall_s=time.perf_counter()-started,
        first_rejection_counts=dict(counts), native_steps=0, other_physical_integrations=0,
        runtime_truth_used=False, future_suffix_consumed_after_changed_decision=False,
        paired_inputs='Same recorded estimate, parent, history and activation in both timing arms',
        full_runtime_adoption_cost='NOT_RUN_NO_TERMINAL_AUTHORITY',
        source_sha256={str(p.relative_to(ROOT)):file_hash(p) for p in
            [Path(__file__), ROOT/'rm27_exchange/non_rl_planning.py',
             NONRL/'rm27_non_rl/arrival_selection.py', NONRL/'rm27_non_rl/state_handover.py']})
    (out/'receipt.json').write_text(json.dumps(receipt, indent=2, allow_nan=False)+'\n')
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registration', type=Path, default=DEFAULT_REGISTRATION)
    parser.add_argument('--analyze', action='store_true', help='Read completed evidence without generating candidates')
    args = parser.parse_args()
    if args.analyze:
        print(json.dumps(analyze(args.registration), indent=2, allow_nan=False))
        return
    receipt = execute(args.registration)
    print(json.dumps({k:receipt[k] for k in ('queries','generated','offline_eligible','query_compute_wall_s')}))


def analyze(registration_path):
    """Summarize saved query/derivative evidence; no planner or physics calls."""
    from dataclasses import replace
    from rm27_non_rl.arrival_selection import tracking_margin

    out = Path(registration_path).resolve().parent
    reg = json.loads(Path(registration_path).read_text())
    queries = [json.loads(line) for line in (out/'queries.jsonl').read_text().splitlines()]
    receipt = json.loads((out/'receipt.json').read_text())
    pairs, eligible = [], []
    for case in reg['cases']:
        for policy in reg['policies']:
            matched = [r for r in queries if r['query_id']==case['id'] and r['policy']==policy]
            diagnostic = next(r for r in matched if r['mode']=='diagnostic')
            derivatives = [r['derivative_audit'] for r in diagnostic['candidates'] if 'derivative_audit' in r]
            pairs.append(dict(query_id=case['id'], policy=policy,
                diagnostic_rejections=dict(Counter(r['reason'] or 'OFFLINE_FEASIBLE' for r in diagnostic['candidates'])),
                min_dense_peak_forward_acceleration_m_s2=min((r['peak_forward_acceleration_m_s2'] for r in derivatives), default=None),
                initial_parent_acceleration_range_m_s2=[min(r['initial_parent_acceleration_m_s2'] for r in derivatives),
                    max(r['initial_parent_acceleration_m_s2'] for r in derivatives)] if derivatives else None,
                diagnostic_offline_eligible=diagnostic['offline_eligible'],
                timing_ms={r['mode']:r['elapsed_s']*1000 for r in matched},
                timed_eligible={r['mode']:r['offline_eligible'] for r in matched if r['mode']!='diagnostic'},
                guidance=diagnostic['adjustments']))
            for row in diagnostic['candidates']:
                if not row['offline_eligible']:
                    continue
                with no_integration():
                    context = load(case)
                    state = replace(context['observation'].vehicle,
                        position=np.array(row['state']['position_m']), velocity=np.array(row['state']['velocity_m_s']),
                        rotation=np.array(row['state']['rotation']), omega_body=np.array(row['state']['angular_rate_rad_s']),
                        timestamp=row['state']['handover_s'])
                    observation = replace(context['observation'], vehicle=state)
                    residual = tracking_margin(observation, context['parent'], context['config'],
                        row['independent']['footprint_reserve'])
                eligible.append(dict(query_id=case['id'], identity=row['identity'],
                    duration_s=row['duration_s'], handover_s=row['state']['handover_s'],
                    entry_requirement=row['entry_requirement'], derivative_audit=row['derivative_audit'],
                    independent=row['independent'], scene=row['scene'],
                    observed_tracking_reserve_diagnostic=residual,
                    source_tracking_feedback_enabled=context['config']['green_guidance'].get('tracking_feedback', False),
                    qualification='ORIGINAL_SOURCE_PROFILE_REFERENCE_ONLY',
                    runtime_trust=False, physical_reachability='NOT_RUN'))
    return dict(pairs=pairs, offline_eligible=eligible,
        decisions=dict(timing_hypothesis='SUPPORTED_LOCALLY' if eligible else 'NOT_SUPPORTED_IN_REGISTERED_CASES',
            navigation_adjustment='REFERENCE_FEASIBLE_ONLY_NOT_PHYSICALLY_ADOPTED',
            native_validation='NO_GO', next_offline='MODIFY', batch='STOP'),
        total_queries=receipt['queries'], generated=receipt['generated'],
        offline_eligible_count=receipt['offline_eligible'], software_accepted=0, software_dispatched=0,
        physically_adopted='NOT_RUN', new_physics=0,
        timing_qualification='ORIGINAL_PREFINALIZATION_LOWER_BOUNDS; corrected whole-return timing NOT_RUN; no extra queries',
        duration_bounds_scope='Existing inverse bounds clip CENTRAL seed; fixed .8/1/1.2 factors retain original fixed-grid semantics',
        final_seeded_duration_range_s=[min(r['duration_s'] for q in queries if q['policy']=='EXISTING_INVERSE_SEED' for r in q['candidates']),
            max(r['duration_s'] for q in queries if q['policy']=='EXISTING_INVERSE_SEED' for r in q['candidates'])])

if __name__ == '__main__':
    main()
