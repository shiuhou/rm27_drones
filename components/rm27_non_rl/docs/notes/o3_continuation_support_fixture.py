#!/usr/bin/env python3
"""Reproduce the lease-03 terminal support boundary without physics.

This fixture imports the saved private query implementation only to exercise
its finite reference-support guard.  It does not run a controller, simulator,
native process, or scorer.  The completed-tail policy is deliberately kept as
an explicit candidate in this diagnostic; it is not installed in the private
run or in the shared runtime by this file.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[4]
PRIVATE_RUN = (ROOT / "components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01"
              / "state_path/contact_m5_native_lease_03")


def _load_reference_path():
    # The saved experiment is a private source snapshot.  Put its directory
    # first so imports resolve to the exact source used by lease-03.
    sys.path.insert(0, str(PRIVATE_RUN))
    path = PRIVATE_RUN / "fixed_target_query.py"
    spec = importlib.util.spec_from_file_location("o3_private_fixed_target_query", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load saved query source: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ReferencePath


def _support(path, now, lead, project_mean):
    lookahead = lead + (0.016 if project_mean else 0.0)
    try:
        path.check_execution_support(now, now, lookahead)
    except ValueError as error:
        return dict(passed=False, reason=str(error), lookahead_s=lookahead,
                    requested_end_s=now + lookahead)
    return dict(passed=True, reason=None, lookahead_s=lookahead,
                requested_end_s=now + lookahead)


def _candidate_completed_tail(path, now, lead, project_mean, *, completed):
    """Evaluate the proposed narrow exception, without issuing a command.

    A completed continuation may use its reference's clamped endpoint for the
    final hold command.  An incomplete continuation must keep the original
    fail-closed support check.  This is a policy calculation, not authority.
    """
    lookahead = lead + (0.016 if project_mean else 0.0)
    if completed:
        # Preserve the same fail-closed guard, but do not ask it to support
        # the forecast beyond the already-latched static endpoint.
        effective = min(lookahead, max(0.0, path.end - now))
        result = _support(path, now, effective, False)
        result.update(reason="COMPLETED_STATIC_TAIL" if result["passed"] else result["reason"],
                      raw_lookahead_s=lookahead, endpoint_clamped=True)
        return result
    result = _support(path, now, lead, project_mean)
    result["endpoint_clamped"] = False
    return result


def run():
    ReferencePath = _load_reference_path()
    from rm27_non_rl.minco_terminal import _polynomial
    # Values are copied from lease-03's saved plan and last native interval.
    end_s = 26.80799999996038
    final_now_s = 26.80399999995087
    lead_s = 0.004
    start_s = 22.78399999996038
    coefficients = __import__("numpy").zeros((8, 3))
    reference = SimpleNamespace(start=start_s, departure=start_s,
                                end=end_s, trajectory=_polynomial(coefficients, end_s - start_s),
                                previous=None, blend_delay_s=0., blend=0.,
                                forward_segments=None, vertical_segments=None)
    path = ReferencePath(reference, origin=[0.0, 0.0, 0.0])

    ordinary_projected = _support(path, final_now_s, lead_s, True)
    ordinary_unprojected = _support(path, final_now_s, lead_s, False)
    incomplete_candidate = _candidate_completed_tail(
        path, final_now_s, lead_s, True, completed=False)
    completed_candidate = _candidate_completed_tail(
        path, final_now_s, lead_s, True, completed=True)

    assert not ordinary_projected["passed"]
    assert ordinary_projected["reason"] == "TERMINAL_REFERENCE_SUPPORT_EXPIRED"
    assert ordinary_projected["requested_end_s"] > end_s
    assert ordinary_unprojected["passed"]
    assert not incomplete_candidate["passed"]
    assert completed_candidate["passed"]
    assert completed_candidate["endpoint_clamped"]
    assert completed_candidate["lookahead_s"] == end_s - final_now_s
    assert completed_candidate["requested_end_s"] <= end_s + 1e-12

    return dict(
        schema="rm27.non_rl.o3_continuation_support_fixture.v1",
        scope="OFFLINE_PRIVATE_REFERENCE_GUARD_NO_PHYSICS",
        source=str(PRIVATE_RUN / "fixed_target_query.py"),
        source_identity="SAVED_LEASE_03_PRIVATE_SOURCE",
        lease_03=dict(
            reference_end_s=end_s,
            final_native_step_end_s=26.80399999995087,
            final_control_time_s=final_now_s,
            lead_s=lead_s,
            project_mean_extra_lead_s=0.016,
            completion_observed_in_diagnostic=True,
        ),
        original_guard=dict(projected=ordinary_projected,
                            unprojected=ordinary_unprojected),
        candidate_policy=dict(incomplete=incomplete_candidate,
                              completed_static_tail=completed_candidate,
                              status="DIAGNOSTIC_CANDIDATE_NOT_INSTALLED"),
        physics_steps=0,
        native_launches=0,
        scorer_calls=0,
        truth_for_control=False,
        formal_authority=False,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run()
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
    print(text, end="")


if __name__ == "__main__":
    main()
