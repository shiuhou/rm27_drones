# O7 exact-state pair: native gate and outcome

**Date:** 2026-12-06 (Asia/Shanghai)  
**Scope:** private Non-RL simulation research only  
**Run:** `components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01/`

O7 tested whether the O3/O4 completed-continuation endpoint-cap candidate could
be compared against its original support guard with a recorded estimated-state
and issued-control prefix. The candidate was kept in a private source snapshot;
no shared/default controller, scorer, authority contract, PX4 firmware source,
RL line, hardware or Ground Truth control path was changed.

## Gate before native execution

The two branch snapshots shared the registered scene
`637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`, PX4
binary `6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c`,
`flow_no_mag`, `RM27_NWU_FLU`, `MUJOCO_NATIVE_LOCKSTEP`, the same initial
position/attitude/velocity, 3,522 aircraft geometries and 7,273 registered
geometries, and `rm27.contact_outcome.v1`.

The common prefix is recorded PX4 ODOMETRY plus issued controls, never a
MuJoCo truth state:

- cutoff: `25.78799999995324 s`;
- commands: 6,439 rows, SHA-256 `e7d09aded147c0f46826b4cd64272e013e1021ef5257144f1556bfd329e4f56b`;
- frames: 2,442 rows, SHA-256 `92cd7795fc43af7f3080421a9e6d9c9762b24f47f246dd1b77b6346da812eb4f`;
- IMU packets: 6,448 rows, SHA-256 `4b9bc3905f9d035fd6b3e16eb9660ce635cccbe40f27165fbcfaeffae1055c58`;
- combined prefix SHA-256 `2044590f736f384a125e479a9ccd89781c5f71ee1a479e82258449bbfe65c05e`;
- `truth_for_control=false`, host receipt times excluded.

Both branch preflight receipts passed with `physics_steps=0` and
`native_launches=0`. The replay smoke loaded both private `bench.py` snapshots,
projected the first recorded estimator sample at `16.023999999975995 s`, and
obtained identical source/projected hashes. The source is explicitly
`source_kind=estimator`; numeric projection passed, authority remained false,
and no scorer or physics call occurred. The saved receipt is
`prefix_replay_smoke.json`; the pre-native audit is
`pre_native_gate_audit.json`.

## Native trials

The registration reserved one native launch per branch. The first command was
initially attempted without the registered CPU affinity and was rejected before
budget consumption. The authorized retry used `taskset -c 4,6`; no parameter or
firmware write occurred.

| branch | native result | earliest stopping reason | contact / recovery |
|---|---|---|---|
| `baseline` | **FAIL**; 160,240 physics steps; source unchanged; process exited; no reset | `16.023999999975995 s`: `LIVE_QUERY_SOURCE_OR_EPOCH_CHANGED` | no contact; separation, stable recovery, continuation and hold **NOT_RUN** |
| `endpoint_cap` | **FAIL**; 191,440 physics steps; source unchanged; process exited; no reset | `19.143999999968724 s`: `PRIVATE_LIVE_TERMINAL_QUERY_REFUSED` | no contact; separation, stable recovery, continuation and hold **NOT_RUN** |

The baseline failure exposed a private runner defect: the recorded command file
has its first estimator row at `16.024 s`, while release occurs at `16.020 s`.
The old hook fell back to the live PX4 identity at release and then switched to
the recorded `sys=93/epoch=4` row, which the live query correctly rejected.
The candidate branch received a private harness-only adjustment for this
diagnostic: before the first command row it may use the first recorded sample
only when its native source stamp is already no later than `now`; later gaps
hold the latest recorded row, and post-cutoff calls fall back to live state.
The patch is recorded in `prefix_runner_patch.json` and changed only the
candidate snapshot's `bench.py` (`a2f117c6…` → `43d4fdb4…`). It is not a
controller or shared-runtime change.

With that adjustment, the candidate passed its entry screen at
`19.143999999968724 s` and reached the full private query. The query was
rejected under the existing gates: `recovery_scene=false` and
`whole_private_query_deadline=false`; all other physical/family/tracking,
parent/candidate scene, inverse-rate/motor, recovery-envelope and separation
gates passed, while `authority=false` remained required. The query took
`31.07962617650628 ms` in the kernel (`31.569631304591894 ms` validation wall),
above the unchanged 30 ms deadline. No contact event was reached.

## Decision

O7 is **`FAIL_NATIVE_PAIR_NOT_ISOLATED`**. The two launches consumed their
registered budgets, but they are not an exact-state causal pair: baseline ended
on the original runner defect, while candidate used a later private runner
revision and independently failed its existing query deadline/scene gate.
The result therefore does not support or reject the endpoint-cap controller
effect. It does support two narrower conclusions:

1. The original O7 runner did not cover the release-to-first-recorded-row gap;
   a future registration must preflight that boundary explicitly.
2. Under the candidate's actual state at `19.144 s`, the unchanged query
   deadline and recovery-scene gate still blocked terminal adoption. This is a
   planning/query qualification failure, not a contact or recovery failure.

O5 remains the previously recorded private complete action, O6 remains the
correct non-pair audit, and lease-03's continuation failure remains preserved.
The endpoint-cap candidate stays **NO-GO for shared/default promotion**. A new
exact-state pair or held-out start requires a new registration, source snapshots
and an explicitly recorded budget; this O7 budget is exhausted.

## Reproduction and evidence

Zero-physics registration audit and smoke:

```bash
cd /home/shiuhou/Projects/rm27_drones
/home/shiuhou/venvs/mujoco/bin/python -B \
  components/rm27_non_rl/docs/notes/o7_exact_state_pair.py smoke \
  --run-dir components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01
set +e
/home/shiuhou/venvs/mujoco/bin/python -B \
  components/rm27_non_rl/docs/notes/o7_exact_state_pair.py audit \
  --run-dir components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01
```

The final audit writes `audit.json` with status
`FAIL_NATIVE_PAIR_NOT_ISOLATED`, two native launches, 351,680 total physics
steps, zero scorer calls, `truth_for_control=false` and `formal_authority=false`.
Raw branch summaries, traces, interval streams, executed sources and failure
logs remain under `baseline/path_inverse/` and `endpoint_cap/path_inverse/`.
