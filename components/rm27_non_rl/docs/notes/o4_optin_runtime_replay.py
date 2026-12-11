#!/usr/bin/env python3
"""Run the opt-in completed-tail continuation seam with no physics.

The replay deliberately reuses the existing handmade estimator/runtime fixture
from ``test_asm2_estimation_replay.py``.  It exercises FlightRuntime.update,
the actual PostRecoveryContinuation state machine, tracker command generation,
the completion latch, endpoint support cap, and post-end rejection.  It never
creates a plant or calls MuJoCo/native scoring.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from pytest import MonkeyPatch


ROOT = Path(__file__).resolve().parents[4]
COMPONENT = ROOT / "components/rm27_non_rl"
sys.path[:0] = [str(ROOT), str(COMPONENT)]

from components.rm27_non_rl.tests.test_asm2_estimation_replay import continuation_fixture
from rm27_non_rl.continuation import PostRecoveryContinuation


def _prepare(enabled):
    patch = MonkeyPatch()
    runtime, view, geometry = continuation_fixture(patch)
    runtime.config['post_recovery_continuation']['completed_endpoint_hold'] = enabled
    runtime.continuation = PostRecoveryContinuation(runtime.config)
    extension = runtime.continuation
    patch.setattr(extension, 'qualify', lambda *args: (True, dict(reason=None)))
    runtime.update(1.5, geometry)
    runtime.update(2.5, geometry)
    start = extension.pending.start
    action, motors, diagnostic = runtime.update(start, geometry)
    adoption_phase = runtime.phase
    return patch, runtime, view, geometry, extension, start, action, motors, diagnostic, adoption_phase


def run():
    baseline = _prepare(False)
    candidate = _prepare(True)
    try:
        _, base_runtime, _, _, base_ext, base_start, base_action, base_motors, _, base_phase = baseline
        patch, runtime, view, geometry, extension, start, action, motors, diagnostic, adoption_phase = candidate

        np.testing.assert_allclose(base_start, start, rtol=0., atol=0.)
        first_rate_difference = float(np.max(np.abs(
            base_action.body_rates_flu_rad_s - action.body_rates_flu_rad_s)))
        first_motor_difference = float(np.max(np.abs(base_motors - motors)))
        assert first_rate_difference <= 1.e-12
        assert first_motor_difference <= 1.e-12
        assert runtime.phase == 'POST_RECOVERY_CONTINUATION'
        assert extension.adopted_at == start

        # Move the handmade delivered estimate to the registered goal.  This
        # is a fixture state update, not a plant integration or GT controller
        # input; the runtime still consumes the estimator's delivered state.
        view['position'] = extension.goal.tolist()
        view['velocity'] = [0., 0., 0.]
        motion_end = start + extension.duration
        timeline = []
        for now in (motion_end, motion_end + .5, motion_end + 1.0,
                    motion_end + 1.5, extension.reference.end-runtime.config['control_dt_s'],
                    extension.reference.end):
            _, _, diag = runtime.update(now, geometry)
            row = dict(time_s=now, completed=bool(extension.completed),
                       final_since_s=extension.final_since,
                       support_lead_s=diag['continuation']['support_lead_s'],
                       tracking_error_m=diag['continuation']['tracking_error_m'])
            timeline.append(row)
        assert timeline[2]['completed']
        assert timeline[-1]['completed']
        assert timeline[-1]['support_lead_s'] <= 1.e-12

        post_end_error = None
        try:
            runtime.update(extension.reference.end + runtime.config['control_dt_s'], geometry)
        except RuntimeError as error:
            post_end_error = str(error)
        assert post_end_error == 'CONTINUATION_REFERENCE_DOMAIN_EXPIRED'

        return dict(
            schema='rm27.non_rl.o4_optin_runtime_replay.v1',
            scope='OFFLINE_HANDMADE_RUNTIME_NO_PHYSICS',
            source='components/rm27_non_rl/tests/test_asm2_estimation_replay.py::continuation_fixture',
            controller='FlightRuntime + PostRecoveryContinuation + ApproachTracker',
            configuration=dict(completed_endpoint_hold=True, control_dt_s=runtime.config['control_dt_s'],
                               displacement_m=extension.displacement, duration_s=extension.duration,
                               hold_s=extension.hold, settling_s=extension.settling),
            adoption=dict(time_s=start, phase=adoption_phase,
                          baseline_candidate_first_rate_difference_rad_s=first_rate_difference,
                          baseline_candidate_first_motor_difference_N=first_motor_difference,
                          command_continuity='PASS'),
            timeline=timeline,
            endpoint=dict(time_s=extension.reference.end,
                          support_lead_s=timeline[-1]['support_lead_s'],
                          completed=True, result='PASS_ENDPOINT_CAP'),
            post_end=dict(error=post_end_error, result='PASS_FAIL_CLOSED'),
            physics_steps=0,
            native_launches=0,
            scorer_calls=0,
            truth_for_control=False,
            formal_authority=False,
            hardware_operations=0,
        )
    finally:
        for item in (candidate, baseline):
            item[0].undo()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = run()
    text = json.dumps(result, indent=2, sort_keys=True) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
    print(text, end='')


if __name__ == '__main__':
    main()
