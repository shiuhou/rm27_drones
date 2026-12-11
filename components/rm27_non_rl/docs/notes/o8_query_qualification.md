# O8 split-worker query qualification

**Date:** 2026-12-06 (Asia/Shanghai)  
**Scope:** private zero-physics qualification from the saved O7 PX4 prefix.  
**Run:** `components/rm27_non_rl/.agents/runs/o8_query_qualification_01/split_fixed_prefix_v4/`

O8 tested one narrow implementation hypothesis: keep the existing geometry
samples, collision predicates, recovery gates and absolute 30 ms deadline, but
run the parent and terminal scene checks serially on their shared scratch model
while checking recovery clearance on its independent scratch model in a second
bounded worker. The registration is diagnostic-only and has no dispatch
authority.

The registered command was:

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  /home/shiuhou/venvs/mujoco/bin/python -B \
  components/rm27_non_rl/.agents/runs/o8_query_qualification_01/split_fixed_prefix_v4/fixed_target_shadow.py \
  --batch-dir components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01/endpoint_cap \
  --query-dir components/rm27_non_rl/.agents/runs/o8_query_qualification_01/split_fixed_prefix_v4
```

The four-query budget completed with `COMPLETED_DIAGNOSTIC`, four C3/C4/C5
constructions, zero physics steps, zero native launches, zero solver calls and
no commands emitted. `sources_unchanged=true` and `inputs_unchanged=true`.
The recorded vehicle source remained the O7 PX4 estimator identity
`mavlink:127.0.0.1:18184:sys=93:comp=1:odometry`, estimator epoch 4; the query
receipt retained an 8 ms sample age and `authority_granted=false`.

| query | wall time | deadline | physical/family | tracking | scene | recovery scene |
|---:|---:|:---:|:---:|:---:|:---:|:---:|
| 0 | 27.651 ms | PASS | FAIL | PASS | PASS | PASS |
| 1 | 28.041 ms | PASS | FAIL | PASS | PASS | PASS |
| 2 | 27.260 ms | PASS | FAIL | PASS | PASS | PASS |
| 3 | 27.263 ms | PASS | FAIL | PASS | PASS | PASS |

Every other preserved gate passed: entry, parent support, tracking, parent and
candidate scene, full inverse rate/motor, first command, recovery envelope and
recovery separation. Recovery diagnostics were stable across all four queries:
box margin 36.207 mm, scheduled separation 376.886 mm, altitude loss 39.805 mm,
peak body rate 3.346 rad/s and recovery-scene clearance true. The worker timing
was concurrent only where the scratch models were independent; all workers were
joined before the result was accepted.

The repeated rejection is physical, not a timing race: dense screening reports
`SPEED_TILT_VERTICAL_FORCE`. The peak reference speed is 0.841417 m/s, above
the unchanged planning reserve `0.85 * maximum_speed = 0.8075 m/s` (with
`maximum_speed=0.95 m/s`). Contact tangent speed (0.224591 m/s), normal range
(0.025623–0.161817 m/s), finite-edge margin (8.300 mm), contact attitude error
(0.057°), motor demand (5.879 rad/s nominal inverse peak, positive 0.305 N
minimum) and the recovery metrics all remain within their respective gates.
The forward policy reports its registered family as applied; its legacy shape
diagnostic is retained and is not used to waive the physical gate.

Two harness failures are preserved beside the successful output:

- `fixed_target_shadow_missing_continuation/`: initial v4 setup stopped before
  the query because the O7 continuation fixture was not copied. The missing
  file was then copied byte-for-byte (SHA-256
  `12cbec0037c69b3c33460157cccb4047a36b774d4e53f6bcfd62d43f44c4b184`).
- `fixed_target_shadow_c5_receipt_none/`: the first query reached construction
  but the recovered wrapper had no C5 receipt. The verifier was corrected to
  verify the retained terminal C5 predecessor outside the timed query; no
  controller, scorer, geometry, threshold or deadline changed.

O8 is therefore **software timing qualification only**. Keep the split-worker
implementation as an isolated research candidate and preserve all O7 evidence;
do not promote it to the default runtime or spend a native launch on this
registration. A future registration must first address the terminal planner's
speed reserve while retaining the same physical gates, then re-run zero-physics
query qualification before any native proposal. Contact, separation, stable
recovery, continuation and two-second hold remain unmeasured in O8.
