# O11 native alignment diagnosis

**Date:** 2026-12-06  
**Scope:** saved-stream, zero-physics diagnosis of the O11 parent-braking native
failure, with O5 and lease-03 retained as separate comparison identities.

This note does not change the scorer, controller defaults, contact semantics,
authority, native budget or any historical result. It reads saved frames,
commands, contact intervals, reference records and the compiled rear-pad mesh
after the runs. The recorded truth pose is used only for this offline
diagnosis; it is never sent to a controller.

## Reproduction and receipt

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONPATH=/home/shiuhou/Projects/rm27_drones:/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl:/home/shiuhou/Projects/rm27_drones/components/rm27_sim \
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -B \
  components/rm27_non_rl/docs/notes/o11_native_alignment_diagnosis.py \
  --output components/rm27_non_rl/.agents/runs/o11_alignment_diagnosis_01
```

The receipt is
`components/rm27_non_rl/.agents/runs/o11_alignment_diagnosis_01/receipt.json`.
It reports `PASS_OFFLINE_DIAGNOSTIC`, `physics_steps=0`,
`native_launches=0`, `solver_calls=0`, `scorer_calls=0`,
`hardware_operations=0`, `truth_for_control=false` and
`formal_authority=false`. The CSV timelines and plot are in the same ignored
run directory; the JSON summaries contain the run identity and nearest-frame
snapshot.

## Run identity

| Case | Saved run status | Failure | Native steps | Scene SHA | PX4 binary SHA | Profile |
|---|---|---|---:|---|---|---|
| O11 | `FAIL` | `WRONG_SURFACE_CONTACT` | 202,471 | `637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904` | `6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c` | `flow_no_mag` |
| O5 | `PASS` | none | 257,880 | same | same | `flow_no_mag` |
| lease-03 | `FAIL` | `TERMINAL_REFERENCE_SUPPORT_EXPIRED` | 268,040 | same | same | `flow_no_mag` |

O11 was released at `16.0200 s` and stopped at the first rejected contact at
`20.2471 s`. O5 and lease-03 are the previously preserved private native
streams; they are not exact-state pairs with O11.

## What the aligned timeline shows

The diagnostic transforms the compiled `contact_rear_000` vertices through
the recorded aircraft pose and compares their target-plane and finite-region
coordinates with the adopted reference at each saved frame. It also aligns
the command stream, actual actuator force, contact interval and contact
identity.

### O11

- The first COM residual above the **5 mm diagnostic marker** is at
  `17.7600 s` (`5.038 mm`). The first pad-plane residual above that marker is
  `18.2840 s` (`5.002 mm`). These are labels for locating divergence, not new
  acceptance gates.
- At terminal adoption (`19.2040 s`), actual minus reference COM is
  `[-42.365, -10.026, +2.976] mm`, norm `43.637 mm`. The actual/reference
  rear-pad target-plane residual is `22.192 mm`. Attitude residual is only
  `0.573°`.
- The nearest saved frame to the actual first contact is `20.2440 s`,
  `3.1 ms` before the contact event. The intended rear pad is still
  `60.525 mm` from the target plane there, while the reference pad is
  `10.047 mm` from it. The COM residual is `57.852 mm`; attitude residual is
  `0.581°`.
- The first contact at `20.2471 s` is
  `collision_proxy_00_151 → rmuc2027_surface_35075`, not the registered
  rear-pad/target surface. It is rejected for
  `WRONG_AIRCRAFT_GEOM`, `WRONG_SURFACE`, `OUTSIDE_REGION`, `PLANE_ERROR`,
  `SURFACE_NORMAL` and `TANGENT_SPEED`; normal and tangential speeds are
  `0.1655 m/s` and `0.3969 m/s`.
- The nearest-frame maximum command-to-actual force difference is `0.0169 N`.
  This is retained as a diagnostic mismatch only; the stream does not isolate
  actuator saturation, estimator error or a single gain as the cause.

The first demonstrated loss is therefore position/pad alignment and reference
tracking before the wrong-surface collision. Gross attitude error is not the
earliest limiting signal in this trace.

### O5 and lease-03 comparison

O5 reaches qualified rear-pad contact at `20.3262 s`. The nearest saved frame
(`20.3280 s`) has COM residual `4.662 mm`, pad-plane residual `1.660 mm`, and
attitude residual `1.349°`; the actual pad-plane distance is approximately
`0.014 mm` from the target plane. O5 then records separation, stable recovery,
continuation and the two-second hold as previously reported.

Lease-03 reaches qualified rear-pad contact at `20.3559 s`. Its nearest frame
(`20.3560 s`) has COM residual `4.050 mm`, pad-plane residual `2.258 mm`, and
attitude residual `1.319°`; its continuation still fails closed as
`TERMINAL_REFERENCE_SUPPORT_EXPIRED`. These rows preserve the distinction
between qualified contact/recovery and continuation support.

The comparison is diagnostic rather than causal. O11, O5 and lease-03 have
the same recorded scene, PX4 binary and estimator profile, but their released
commands, snapshots and source histories are not an exact-state pair. The
alignment therefore cannot prove that O10's `+8.5 mm` parent-braking offset
caused either O11's failure or O5's success.

## Interpretation

The O11 trace separates two questions that were previously easy to conflate:

1. **Was the planned terminal state physically close to the target?** No. The
   adopted reference was already tens of millimetres away in COM and pad-plane
   coordinates, and the intended pad remained about 60 mm from the target plane
   at the first collision.
2. **Did the aircraft have the prescribed attitude?** Approximately yes for
   this trace; the aligned attitude residual stayed below one degree near
   adoption and the first collision. That does not qualify contact, because
   position, surface identity, region and velocity gates still failed.

The earliest measured residual is compatible with a source/estimator-to-
reference handoff or tracking divergence before terminal adoption. The saved
data do not identify whether the dominant contributor is reference generation,
state freshness, PX4 estimate response, command timing or actuator response.
The O5 and lease-03 adoption rows show that the same broad native chain can be
close to the reference in other non-paired runs, so O11 is negative evidence
for this executed branch rather than a proof of global physical infeasibility.

## Decision and next step

- **Keep:** O11 as negative native evidence and as a reproducible alignment
  diagnosis; keep O5 as the best private complete action; keep lease-03's
  continuation failure and all original scorer identities.
- **Do not promote:** the O10 offset, the O11 branch, or any residual marker
  into shared/default runtime or a relaxed scorer gate. No causal native claim
  is supported by this run.
- **Still requiring evidence:** a fresh zero-physics source/epoch and
  release-to-first-recorded-row preflight, plus a matched terminal-adoption
  alignment check, before proposing any new native registration. Any future
  native trial needs its own registration, source snapshot and budget; the
  exhausted O11/O7/O8 allocations are not reused.

This is the smallest next diagnostic that can distinguish a query/reference
alignment failure from downstream tracking or actuator response without
starting another native run. It keeps the continuous motion, contact,
separation, recovery and continuation verdicts separate.
