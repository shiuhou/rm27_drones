# O6 causal and branch audit

Date: 2026-12-06 (Asia/Shanghai)

O6 is a zero-physics audit of the saved O3 fixture, O4 runtime replay, and the
two M5 private native leases. It reads JSON receipts and native summaries only;
it does not instantiate MuJoCo or PX4, call a scorer, launch a solver, use
Ground Truth for control, or consume a native budget.

## What was checked

The audit script is [`o6_causal_branch_audit.py`](o6_causal_branch_audit.py).
It verifies:

- O3 reproduces the original projected-support failure at lease-03's endpoint:
  a 4 ms nominal lead plus the 16 ms `project_mean` lead requests support to
  `26.82399999995087 s`, past the `26.80799999996038 s` reference end. The
  same time with only the 4 ms lead passes.
- The completed-tail candidate caps the lead only after completion and only
  within the finite endpoint. Incomplete continuation still fails closed.
- O4 exercises the actual `FlightRuntime.update` path: default-off and opt-in
  first continuation commands are identical (`0.0 rad/s`, `0.0 N`), the
  endpoint command is accepted after completion, and the post-end command is
  rejected as `CONTINUATION_REFERENCE_DOMAIN_EXPIRED`.
- O3/O4 have no physics, native, scorer or hardware operations. Both authority
  and Ground Truth control flags remain false.
- Lease-03 and lease-04 share the registered scene, PX4 binary, estimator
  profile, native frame/clock, geometry counts and outcome profile. They are
  still not an exact-state causal pair: their first released command hashes,
  receiver snapshot IDs/hashes, source artifact hashes and state times differ.
- O5's completion latch is true at the saved two-second hold end
  (`25.78799999995324 s`), but its registered reference endpoint is one second
  later (`26.78799999995324 s`). The raw projected support lead is 20 ms, so
  the endpoint cap is inactive at the final native sample. The actual boundary
  command was never observed in O5.

The generated audit is in the ignored run directory:
`components/rm27_non_rl/.agents/runs/o6_causal_branch_audit_01/audit.json`.
It reports `PASS_AUDIT`, with 0 physics steps, 0 native launches, 0 scorer
calls and 0 hardware operations.

## Decision

Keep O5 as a private complete contact → separation → stable recovery → 4 cm
continuation → 2 s hold result. Preserve lease-03's continuation failure and
the O3/O4 direct branch evidence. Do not promote `completed_endpoint_hold` or
the private `state_path.py` candidate into shared/default behavior, because the
native causal effect is not isolated and the boundary cap was not active in the
only native candidate run.

If the candidate remains worth testing, the next native action needs a fresh
registration, source snapshot and budget for an exact-state paired replay or a
genuinely held-out start. Lease-03 and O5 budgets must not be reused. Contact,
clearance, separation, stable recovery, continuation and the two-second hold
remain separate verdicts.

## Reproduce

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  components/rm27_non_rl/docs/notes/o6_causal_branch_audit.py \
  --output components/rm27_non_rl/.agents/runs/o6_causal_branch_audit_01/audit.json
```

