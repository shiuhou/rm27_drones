# O3 continuation reference-support boundary

This note records a zero-physics fixture for the continuation failure in
`state_path/contact_m5_native_lease_03`. It uses the saved private
`fixed_target_query.py` only as a source-identity check and calls its
`ReferencePath.check_execution_support()` guard directly. It does not run the
controller, MuJoCo, a native process, a scorer, or a hardware path.

## Reproduction

The lease-03 continuation reference ended at `26.80799999996038 s`. The last
native interval ended at `26.80399999995087 s`, and the controller's projected
lookahead was `lead=4 ms + project_mean=16 ms`. Therefore the guard requested
support through `26.82399999995087 s`, which is outside the reference domain and
fails closed with `TERMINAL_REFERENCE_SUPPORT_EXPIRED`.

The same final time with no projection (`4 ms` lookahead) remains supported.
This localizes the recorded failure to the terminal support check after the
saved continuation diagnostic had already reported its internal completion
condition. It does not reclassify the native run as a complete-task PASS.

## Candidate policy under test

The narrow candidate is to cap the support lookahead at the reference endpoint
only when the registered continuation hold has already completed. The existing
fail-closed guard still runs with that capped lead; an incomplete continuation
keeps the original projected lookahead and fails. The fixture result is
diagnostic only: it reports `COMPLETED_STATIC_TAIL` separately and does not
issue a command or grant authority.

This candidate is preferable to extending every reference blindly because it
does not hide a late or incomplete hold. The tracked runtime now contains the
same policy behind the opt-in `completed_endpoint_hold` setting, whose default
is `false`; the lease-03 private source and runner remain unchanged. The seam
has focused coverage for the completion latch, endpoint cap, post-end rejection
and default-off behavior. It is still not native evidence or a continuation
qualification.

## Reproduce

From the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  components/rm27_non_rl/docs/notes/o3_continuation_support_fixture.py \
  --output components/rm27_non_rl/.agents/runs/o3_continuation_support_01/fixture.json
```

Expected receipt fields are `physics_steps=0`, `native_launches=0`,
`scorer_calls=0`, `truth_for_control=false`, and
`formal_authority=false`. The original lease-03 `summary.json`, `failure.txt`
and `replan.json` remain unchanged.
