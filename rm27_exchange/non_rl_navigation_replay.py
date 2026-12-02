"""Replay N1-A recorded sensors through unchanged estimation and control.

No plant is constructed or stepped. Saved truth is excluded from the runtime
input path. Fixed scheduling isolates deterministic command/limit behavior;
native trial logs remain authoritative for planning deadline measurements.
"""
from pathlib import Path
import gzip
import json
from unittest.mock import patch

import mujoco
import numpy as np

from .handover import HandoverRegistry, encode
from .non_rl_navigation import ROOT, NonRLHandoverGate, file_hash, seconds


def replay(source):
    from rm27_contact_physics.teacher_interface import apply_proxy
    from rm27_non_rl.asm2_contact_control import ApproachTracker, _requested_force
    from rm27_non_rl.asm2_integrated import FlightRuntime
    from rm27_sim.simulation.clearance import SceneClearance

    source = Path(source)
    output = source / 'input_replay.json'
    if output.exists():
        raise FileExistsError(output)
    summary = json.loads((source / 'summary.json').read_text())
    config = json.loads((source / 'config.json').read_text())
    registry = HandoverRegistry.from_dict(json.loads((source / 'registry.json').read_text()))
    for path, expected in summary['source_sha256'].items():
        if file_hash(ROOT / path) != expected:
            raise ValueError(f'Runtime source differs from saved trial: {path}')
    for name in ('sensors.jsonl.gz', 'trace.jsonl.gz', 'scene.mjb'):
        expected = summary['scene_sha256'] if name == 'scene.mjb' else summary['output_sha256'][name]
        if file_hash(source / name) != expected:
            raise ValueError(f'Replay input provenance differs: {name}')
    with gzip.open(source / 'sensors.jsonl.gz', 'rt') as stream:
        packets = list(map(json.loads, stream))
    with gzip.open(source / 'trace.jsonl.gz', 'rt') as stream:
        # Only commands/times enter the offline comparator. No state from this
        # trace is passed to estimation, planning, the dispatcher or tracker.
        observed = [dict(time_s=r['time_s'], ctbr=r['ctbr'],
                         motors=r['applied_motor_command_N']) for r in map(json.loads, stream)]
    aircraft = ROOT / 'data/shared_aircraft/aircraft.json'
    metadata = json.loads((aircraft.parent / json.loads(aircraft.read_text())['plant_metadata']).read_text())
    mapping = json.loads((ROOT / 'components/rm27_sim' / config['target_mapping']).read_text())
    gate = NonRLHandoverGate(registry, config, mode=summary['mode'])
    runtime = FlightRuntime(metadata, mapping, config, method='fixed', handover_gate=gate,
                            clearance=SceneClearance(source / 'scene.mjb', (), ()))
    native_command = ApproachTracker.command
    calls = []
    now = 0.

    def instrumented_command(tracker, state, reference, when):
        action, motors, clipped = native_command(tracker, state, reference, when)
        if tracker is runtime.tracker:
            requested = tracker.mass * (_requested_force(state, reference.at(when)) @ state.rotation[:, 2])
            calls.append(dict(time_s=seconds(when), rate_limited=bool(tracker.rate_limited),
                              motor_lead_clipped=bool(clipped),
                              collective_clipped=bool(requested < 0. or requested > 4. * tracker.maximum)))
        return action, motors, clipped

    cursor = 0
    proxy_clipped = rails = 0
    peak_ctbr_error = peak_motor_error = peak_model_error = 0.
    first_divergence = None
    with patch.object(mujoco, 'mj_step', side_effect=AssertionError('No native integration during input replay')), \
            patch('rm27_non_rl.green_guidance.time.perf_counter', return_value=0.), \
            patch.object(ApproachTracker, 'command', instrumented_command):
        for saved in observed:
            now = seconds(saved['time_s'])
            incoming = []
            while cursor < len(packets) and seconds(packets[cursor]['acquisition_s']) <= now:
                incoming.append(packets[cursor]); cursor += 1
            runtime.receive(incoming)
            action, motors, diagnostic = runtime.update(now, None)
            if motors is None:
                motors, clipped = apply_proxy(action, diagnostic['estimate']['angular_velocity_body_rad_s'],
                    runtime.tracker.inertia, runtime.tracker.inverse_mixer,
                    runtime.tracker.rate_gain, runtime.tracker.maximum, return_saturation=True)
                proxy_clipped += int(clipped)
                runtime.tracker.expected_activation += (1. - runtime.tracker.activation_decay) * (
                    motors - runtime.tracker.expected_activation)
            rails += int(np.any((motors <= 0.) | (motors >= runtime.tracker.maximum)))
            gate.record_command(now, action, motors, runtime.tracker)
            ctbr_error = float(np.max(abs(np.asarray(gate.commands[-1]['ctbr']) - saved['ctbr'])))
            motor_error = float(np.max(abs(np.asarray(motors) - saved['motors'])))
            peak_ctbr_error, peak_motor_error = max(peak_ctbr_error, ctbr_error), max(peak_motor_error, motor_error)
            peak_model_error = max(peak_model_error, float(np.max(abs(
                gate.model_activation - runtime.tracker.expected_activation))))
            if first_divergence is None and max(ctbr_error, motor_error) > 1e-10:
                first_divergence = dict(time_s=now, ctbr_error=ctbr_error, motor_error_N=motor_error)
    result = dict(scope='RECORDED_SENSOR_INPUT_REPLAY_NOT_NEW_PHYSICS', native_steps_added=0,
        wall_clock_scheduling='FROZEN_FOR_BEHAVIOR_ONLY_NOT_DEADLINE_EVIDENCE',
        status='PASS' if first_divergence is None else 'FAIL', control_ticks=len(observed),
        tracker_command_ticks=len(calls), final_phase=runtime.phase,
        max_ctbr_difference=peak_ctbr_error, max_motor_difference_N=peak_motor_error,
        command_equality_tolerance=1e-10, first_divergence=first_divergence,
        max_command_history_model_difference_N=peak_model_error,
        original_controller_flags=dict(
            tracker_rate_limited_ticks=sum(c['rate_limited'] for c in calls),
            tracker_motor_lead_clipped_ticks=sum(c['motor_lead_clipped'] for c in calls),
            tracker_collective_clipped_ticks=sum(c['collective_clipped'] for c in calls),
            startup_proxy_clipped_ticks=proxy_clipped, actual_motor_rail_ticks=rails),
        limit_interpretation='Tracker flags include incoming controller during explicit startup blend',
        runtime_inputs='Saved synthetic sensor packets, static registered map, config, command-derived history',
        truth_used_for_runtime=False, trusted=False,
        source_sha256={str(Path(__file__).relative_to(ROOT)): file_hash(__file__)},
        input_sha256={name:file_hash(source / name) for name in
                      ('config.json', 'summary.json', 'registry.json', 'sensors.jsonl.gz', 'trace.jsonl.gz', 'scene.mjb')})
    with output.open('x') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(encode(result), flush=True)
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    replay(parser.parse_args().source)
