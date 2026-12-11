# O2 contact-window sensitivity map

**Date:** 2026-12-05  
**Scope:** offline recorded-prefix replay; no physics steps and no native launch  
**Purpose:** quantify how much timing, normal-position, attitude and estimator-delay error the already recorded contact event can tolerate before the original contact gates are lost.

This is a diagnostic map, not a controller change, reachable-set estimate or robustness certificate. The analysis reads `contacts.json`, `contact_intervals.jsonl.gz`, `contact_outcome.json` and `summary.json` from two existing native runs. It never reads a native `truth` state for control and never writes a command. The original `rm27.contact_outcome.v1` limits remain in force: normal speed ≤0.4 m/s, tangential speed ≤0.25 m/s, attitude error ≤18°, surface-normal error ≤20°. The historical legacy scorer and both source identities remain unchanged.

## Inputs and identity

| Case | Existing result | Contact event | Active contact window | Stream identity |
|---|---|---:|---:|---|
| `success_adapter_02` | contact, separation, stable recovery and 2 s continuation PASS | 20.4227 s | 6.2 ms | `RM27_NWU_FLU`, `MUJOCO_NATIVE_LOCKSTEP`, `rm27.contact_outcome.v1`, stream SHA `d033ddd3…` |
| `failed_continuation_lease_03` | contact, separation and stable recovery PASS; continuation FAIL `TERMINAL_REFERENCE_SUPPORT_EXPIRED` | 20.3559 s | 3.9 ms | same model/profile/clock, stream SHA `7b525a3d…` |

Both cases use the same ASM2 142 g scene (`637dfcb1…`), PX4 numerical-flow/range estimator profile and all-registered-geometry native interval stream. Both are private exposed development evidence with `truth_for_control=false` and `formal_authority=false`.

## What was perturbed

- **Timing:** shift the recorded first-contact event by −20 to +20 ms and test whether it remains inside the recorded active-contact interval.
- **Normal position:** convert ±1/2/5 mm into an equivalent timing shift using the recorded first-contact normal speed. This is a local linearization only.
- **Attitude:** add a signed bias to the recorded first-contact attitude and surface-normal error, then apply the original limits.
- **Estimator delay:** shift the event by 0–250 ms, while retaining `freshness_unknown=true`; raw PX4 information age is unavailable in these traces, so no formal freshness PASS is emitted.
- **Tangential position:** leave the result `BLOCKED`; neither run contains a registered contact-patch frame and half-size from which pad membership could be evaluated.

The script writes 68 rows (2 cases × 9 timing + 7 normal-position + 3 tangential-position + 7 attitude + 8 delay) to `sensitivity_map.json` and `sensitivity_map.csv`, plus `sensitivity_map.png` and `receipt.json`.

## Results

The successful case has an active contact window of only about 6.2 ms. On the tested grid, timing offsets 0, +2 and +5 ms remain in that window; −2 ms and +10 ms are already outside. The lease retry has a narrower 3.9 ms window: 0 and +2 ms remain, +5 ms does not. The recorded first event is near the leading edge in both cases, so the tolerance is asymmetric.

At the measured normal speeds (0.0471 and 0.0609 m/s), a 1 mm normal position bias corresponds to roughly 16–21 ms of event-time shift. Every nonzero ±1/2/5 mm normal offset in this map therefore exits the recorded contact window. This does **not** prove that a new closed-loop trajectory would fail; it identifies the timing precision that the saved trajectory itself had.

The contact metrics have wide margin for the nominal traces. A ±10° attitude bias still passes the original attitude gates on both cases; ±20° fails the attitude gate. The surface-normal gate is not the first failure in those rows. The failed lease case is not a contact failure: its first failing downstream event remains continuation reference support expiry.

Delay rows at 0 ms pass the event-window check, and the successful case remains inside the recorded window at 5 ms. They are still diagnostic only because measurement age and raw information timestamps are unknown. Delays beyond 10 ms (successful case) or 5 ms (lease case) leave the recorded contact window on the tested grid.

## Decision

**Keep:** the map as O2 diagnostic evidence and use its asymmetric millisecond-scale window to prioritize timestamp/measurement-age and terminal handoff support checks.  
**Do not promote:** a normal-position tolerance, tangential pad tolerance, estimator-freshness guarantee, new scorer threshold, controller gate or hardware claim.  
**Still needed:** a registered contact-patch frame for tangential sensitivity, a causal estimator-age record, and a separate continuation-support fix/0-physics fixture before considering any new native run. The two native cases remain preserved under their original results and denominators.

## Reproduction

From `/home/shiuhou/Projects/rm27_drones`:

```bash
mkdir -p components/rm27_non_rl/.agents/runs/o2_contact_window_sensitivity_01
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  components/rm27_non_rl/docs/notes/o2_contact_window_sensitivity.py \
  --output components/rm27_non_rl/.agents/runs/o2_contact_window_sensitivity_01
```

The ignored run directory contains the raw JSON/CSV/PNG outputs and a receipt with `physics_steps=0`, `native_launches=0`.
