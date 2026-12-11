# O10 joint parent/terminal speed qualification on the O7 prefix

**Date:** 2026-12-06 (Asia/Shanghai)  
**Scope:** private zero-physics, same recorded O7 PX4 estimator/issued-command
prefix; no dispatch, native launch, solver, training or hardware operation.  
**Run root:** `components/rm27_non_rl/.agents/runs/o10_parent_speed_qualification_01/`

O8 showed a timing-qualified query that failed the unchanged terminal speed
reserve. O9 showed that terminal duration, normal acceleration and the endpoint
profile alone did not remove that failure. O10 therefore screened a single
state-conditioned parent/entry braking degree of freedom while retaining the
O7 terminal profile (`1.15 s`, normal acceleration `1.5 m/s^2`), all original
physical/family, tracking, geometry, recovery and 30 ms gates, and the same
recorded estimator/issued-command prefix.

Each case had a fresh registration with two saved-context queries. The six
registrations produced 12 queries and 12 C3/C4/C5 constructions, with
`physics=0`, `native=0`, `nonlinear_solver=0`, no dispatch, unchanged source and
input identities, and `formal_authority=false`. `authority=false` is expected
in this shadow mode and is not counted as a preserved qualification gate.

| case | midpoint braking offset | query wall ms | peak reference speed | preserved-gate result | first limiting result |
|---|---:|---:|---:|---|---|
| `p10mm` | -10 mm | 26.908 / 27.485 | 0.916723 m/s | FAIL | physical/family `SPEED_TILT_VERTICAL_FORCE` |
| `p20mm` | -20 mm | 26.813 / 26.429 | 0.980422 m/s | FAIL | physical/family; recovery envelope |
| `p40mm` | -40 mm | 28.828 / 26.953 | 1.110882 m/s | FAIL | physical/family; inverse-rate; recovery envelope |
| `pplus8mm` | +8 mm | 28.645 / 27.627 | 0.809662 m/s | FAIL | physical/family, 2.162 mm/s above reserve |
| `pplus85mm` | +8.5 mm | 28.198 / 26.821 | 0.806930 m/s | **PASS** | none in preserved gates |
| `pplus10mm` | +10 mm | 33.992 / 32.582 | 0.798842 m/s | FAIL | whole-query deadline |

The unchanged planning reserve is `0.85 x 0.95 = 0.8075 m/s`. The +8.5 mm
candidate is below that reserve by about `0.000570 m/s`; both queries also pass
entry, parent support, tracking, parent/candidate/recovery scene, full inverse
rate and motor, first-command continuity, recovery envelope, scheduled
separation and the absolute 30 ms deadline. Its minimum position margin is
`0.0008958 m`, finite edge margin `0.0083000 m`, contact-point tangential
speed `0.22459 m/s`, contact-point normal range `0.02562–0.16353 m/s`, and
peak finite-difference rate `3.31577 rad/s`. These are nominal sampled-query
quantities, not a physical flight or continuous swept-volume proof.

The +10 mm case reduced speed further but increased the dense/full-inverse
portion of the query to 32.582–33.992 ms, so it cannot be used under the
preserved 30 ms gate. Negative offsets increased speed, and +8 mm remained
just above the reserve. This gives a narrow software-qualified window around
+8.5 mm for this recorded state; it does not establish a universal offset or a
robustness interval.

The O10 query uses the private `planner_overrides.knot_position_offsets` path
in the copied run harness. The shared controller, scorer, geometry, thresholds,
deadline, authority interfaces and default configuration were unchanged. The
shadow history still labels motor activation and future state as the declared
surrogates from the O7 prefix; it is not PX4 actuator adoption and does not use
Ground Truth for control.

## Decision

- **KEEP:** `pplus85mm` as the only O10 candidate that passes every preserved
  physical, scene, recovery and 30 ms software gate. Keep its registration,
  executed source copies, query outputs and input/source hashes.
- **PRESERVE/REJECT:** all negative offsets, +8 mm, and +10 mm as negative
  evidence. In particular, +10 mm is a timing failure despite its physical
  speed pass.
- **NO-GO:** do not install the offset in shared/default runtime and do not
  call the shadow result contact, separation, stable recovery, continuation or
  complete-task evidence. No native launch was made by O10.
- **NEXT:** if the candidate remains worth testing, create a separate native
  registration and private source snapshot for +8.5 mm. Preflight the release
  to first recorded estimator row, source/epoch identity, command history,
  query timing and recovery-scene gate before spending one native launch. The
  O7/O8 budgets are not reused.

## Reproduction

From `/home/shiuhou/Projects/rm27_drones`:

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
/home/shiuhou/venvs/mujoco/bin/python -B \
components/rm27_non_rl/.agents/runs/o10_parent_speed_qualification_01/pplus85mm/fixed_target_shadow.py \
--batch-dir components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01/endpoint_cap \
--query-dir components/rm27_non_rl/.agents/runs/o10_parent_speed_qualification_01/pplus85mm
```

The final query record is
`pplus85mm/fixed_target_shadow/query_results.json`; the registration is
`pplus85mm/registration.json`. The output is a diagnostic shadow result with
zero physics/native/solver operations and no authority admission.
