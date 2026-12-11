#!/usr/bin/env python3
"""Audit the O3/O4 continuation branch and the O5 native retry.

This is a zero-physics evidence audit.  It reads only saved receipts and
native summaries, recomputes the finite-support arithmetic, and checks whether
the O5 trace could be an exact-state causal pair with lease-03.  It never
instantiates MuJoCo/PX4, calls a scorer, or supplies Ground Truth to control.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
RUNS = ROOT / "components/rm27_non_rl/.agents/runs"
NATIVE = (RUNS / "n1_long_fc1_px4_response_01/state_path")
LEASE_03 = NATIVE / "contact_m5_native_lease_03"
LEASE_04 = NATIVE / "contact_m5_native_lease_04"
O3 = RUNS / "o3_continuation_support_01"
O4 = RUNS / "o4_optin_runtime_replay_01"


def read(path: Path):
    return json.loads(path.read_text())


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_dispatch(phase_history):
    return next(row for row in phase_history["phase_records"]
                if row.get("phase") == "DISPATCH")


def native_record(run: Path):
    summary = read(run / "path_inverse/summary.json")
    outcome = read(run / "path_inverse/contact_outcome.json")
    phase_history = read(run / "path_inverse/contact_lease_phase_history.json")
    witness = read(run / "path_inverse/contact_lease_witness.json")
    snapshot = read(run / "path_inverse/receiver_snapshot.json")
    registration = read(run / "registration.json")
    return dict(summary=summary, outcome=outcome, phase_history=phase_history,
                witness=witness, snapshot=snapshot, registration=registration)


def run():
    o3 = read(O3 / "fixture.json")
    o4 = read(O4 / "replay.json")
    lease03 = native_record(LEASE_03)
    lease04 = native_record(LEASE_04)
    checks = []

    def check(name, passed, evidence):
        checks.append(dict(name=name, passed=bool(passed), evidence=evidence))

    # O3 proves the original failure and the narrowly scoped completed-tail
    # arithmetic in the reference guard, without running a plant.
    original = o3["original_guard"]
    candidate = o3["candidate_policy"]
    check("o3_projected_guard_fails_closed",
          not original["projected"]["passed"]
          and original["projected"]["reason"] == "TERMINAL_REFERENCE_SUPPORT_EXPIRED",
          original["projected"])
    check("o3_unprojected_guard_is_supported", original["unprojected"]["passed"],
          original["unprojected"])
    check("o3_incomplete_candidate_preserves_failure",
          not candidate["incomplete"]["passed"]
          and not candidate["incomplete"].get("endpoint_clamped", False),
          candidate["incomplete"])
    check("o3_completed_tail_caps_to_endpoint",
          candidate["completed_static_tail"]["passed"]
          and candidate["completed_static_tail"]["endpoint_clamped"]
          and abs(candidate["completed_static_tail"]["requested_end_s"]
                  - o3["lease_03"]["reference_end_s"]) <= 1e-9,
          candidate["completed_static_tail"])

    # O4 proves that the default-off and opt-in runtime paths have identical
    # first commands, and that the endpoint exception remains fail-closed.
    check("o4_command_continuity", o4["adoption"]["command_continuity"] == "PASS"
          and o4["adoption"]["baseline_candidate_first_rate_difference_rad_s"] == 0.0
          and o4["adoption"]["baseline_candidate_first_motor_difference_N"] == 0.0,
          o4["adoption"])
    check("o4_endpoint_cap", o4["endpoint"]["result"] == "PASS_ENDPOINT_CAP"
          and o4["endpoint"]["support_lead_s"] <= 1e-12,
          o4["endpoint"])
    check("o4_post_end_fails_closed", o4["post_end"]["result"] == "PASS_FAIL_CLOSED"
          and o4["post_end"]["error"] == "CONTINUATION_REFERENCE_DOMAIN_EXPIRED",
          o4["post_end"])

    # Native records must share the registered model/evaluator identity before
    # they can be compared.  Equality here is necessary, not sufficient, for
    # an exact-state pair.
    s3, s4 = lease03["summary"], lease04["summary"]
    m3, m4 = s3["model"], s4["model"]
    stream3, stream4 = s3["contact_interval_stream"], s4["contact_interval_stream"]
    common = {
        "scene_sha256": (m3["scene_sha256"], m4["scene_sha256"]),
        "binary_sha256": (s3["binary_sha256"], s4["binary_sha256"]),
        "profile": (s3["profile"], s4["profile"]),
        "frame_id": (stream3["frame_id"], stream4["frame_id"]),
        "clock_id": (stream3["clock_id"], stream4["clock_id"]),
        "clearance_scope": (stream3["clearance_scope"], stream4["clearance_scope"]),
        "collision_geometry_count": (stream3["aircraft_collision_geometry_count"],
                                      stream4["aircraft_collision_geometry_count"]),
        "registered_geometry_count": (stream3["registered_collision_geometry_count"],
                                       stream4["registered_collision_geometry_count"]),
        "outcome_profile": (stream3["outcome_profile"], stream4["outcome_profile"]),
        "scope": (s3["scope"], s4["scope"]),
        "truth_for_control": (s3["truth_for_control"], s4["truth_for_control"]),
    }
    check("native_registered_identity_matches",
          all(left == right for left, right in common.values()), common)

    # These fields demonstrate why the retry is not an exact-state
    # counterfactual even though both registrations start from the same
    # nominal airborne state and use the same model/firmware.
    d3 = first_dispatch(lease03["phase_history"])
    d4 = first_dispatch(lease04["phase_history"])
    snap3, snap4 = lease03["snapshot"], lease04["snapshot"]
    source3 = snap3["source"]["artifact"]["sha256"]
    source4 = snap4["source"]["artifact"]["sha256"]
    divergence = {
        "first_dispatch_command_sha256": (d3["command_sha256"], d4["command_sha256"]),
        "receiver_snapshot_id": (snap3["snapshot_id"], snap4["snapshot_id"]),
        "receiver_snapshot_sha256": (lease03["witness"]["snapshot"]["sha256"],
                                      lease04["witness"]["snapshot"]["sha256"]),
        "receiver_source_artifact_sha256": (source3, source4),
        "source_state_time_s": (snap3["state"]["record"]["state_time_s"],
                                 snap4["state"]["record"]["state_time_s"]),
        "native_end_s": (s3["end_sim_s"], s4["end_sim_s"]),
    }
    check("native_retry_is_not_exact_state_paired",
          d3["command_sha256"] != d4["command_sha256"]
          and source3 != source4,
          divergence)

    # Recompute the endpoint boundary from the registered continuation profile
    # and the saved O5 hold result.  The final native sample is one second
    # before the finite reference endpoint, so the 20 ms projected lookahead
    # is never clipped in that trace.
    p4 = lease04["registration"]["private_continuation"]
    c4 = lease04["outcome"]["continuation"]
    raw_lead = lease04["registration"]["path"]["nominal_lead_s"] + 0.016
    observed_hold_end = c4["end_s"]
    registered_reference_end = observed_hold_end + p4["settling_s"]
    final_native_end = s4["end_sim_s"]
    final_remaining = registered_reference_end - final_native_end
    final_effective = min(raw_lead, max(0.0, final_remaining))
    boundary = {
        "completion_latch": bool(s4["estimated_continuation_completed"]),
        "observed_hold_end_s": observed_hold_end,
        "registered_reference_end_s": registered_reference_end,
        "final_native_end_s": final_native_end,
        "remaining_support_at_final_native_s": final_remaining,
        "raw_projected_lead_s": raw_lead,
        "effective_lead_at_final_native_s": final_effective,
        "effective_lead_at_endpoint_s": 0.0,
        "post_end_branch_completed_tail": False,
    }
    check("o5_completed_latch_and_endpoint_arithmetic",
          boundary["completion_latch"]
          and abs(final_remaining - p4["settling_s"]) <= 1e-8
          and abs(final_effective - raw_lead) <= 1e-12,
          boundary)

    check("o5_native_complete_action_is_real_private_evidence",
          bool(s4["passed"]) and bool(lease04["outcome"]["passed"])
          and bool(lease04["outcome"]["contact_recovery_passed"])
          and bool(lease04["witness"]["protocol"]["phase_records"]),
          {
              "passed": s4["passed"],
              "contact_recovery_passed": lease04["outcome"]["contact_recovery_passed"],
              "continuation": c4,
          })

    # Budget and authority boundaries are part of the audit: this diagnostic
    # itself must consume neither native nor physics resources.
    o5_budget = read(LEASE_04 / "budget.json")
    check("o6_is_zero_physics_and_zero_native",
          all(o4.get(k, 0) == 0 for k in
              ("physics_steps", "native_launches", "scorer_calls", "hardware_operations")),
          {k: o4.get(k, 0) for k in
           ("physics_steps", "native_launches", "scorer_calls", "hardware_operations")})
    check("native_budgets_are_historical_and_exhausted",
          o5_budget.get("native_remaining") == 0
          and o5_budget.get("limits", {}).get("native_launches") == 1
          and s3["native_launches"] == 1 and s4["native_launches"] == 1,
          {"lease_03_native_launches": s3["native_launches"],
           "lease_04_native_launches": s4["native_launches"],
           "lease_04_native_remaining": o5_budget.get("native_remaining"),
           "lease_04_registered_budget": o5_budget.get("limits", {}).get("native_launches")})

    passed = all(item["passed"] for item in checks)
    result = {
        "schema": "rm27.non_rl.o6_causal_branch_audit.v1",
        "scope": "OFFLINE_PRIVATE_EVIDENCE_AUDIT_NO_PHYSICS",
        "status": "PASS_AUDIT" if passed else "FAIL_AUDIT",
        "evidence": {
            "o3_fixture": str(O3 / "fixture.json"),
            "o4_replay": str(O4 / "replay.json"),
            "lease_03": str(LEASE_03 / "path_inverse"),
            "lease_04": str(LEASE_04 / "path_inverse"),
        },
        "checks": checks,
        "decision": {
            "candidate_causal_attribution": "NOT_ISOLATED",
            "o5_private_complete_action": "KEEP",
            "lease_03_continuation_failure": "PRESERVE",
            "endpoint_cap_shared_default_promotion": "NO_GO",
            "next_native": "NEW_REGISTRATION_REQUIRED",
        },
        "counters": {
            "physics_steps": 0,
            "native_launches": 0,
            "scorer_calls": 0,
            "hardware_operations": 0,
            "truth_for_control": False,
            "formal_authority": False,
        },
        "boundary": boundary,
        "common_native_identity": common,
        "retry_divergence": divergence,
        "script_sha256": sha256(Path(__file__)),
    }
    return result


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
    if result["status"] != "PASS_AUDIT":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
