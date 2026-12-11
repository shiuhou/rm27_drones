# O14 free-flight feedback native validation

## Scope

**CONFIRMED:** O14 used a fresh private registration at
`.agents/runs/o14_free_flight_native_01/`. Its source snapshot, scene SHA,
PX4 binary SHA, `flow_no_mag` profile, `rm27.contact_outcome.v1` scorer and
unchanged gates are recorded in `registration.json`. The O10 `+8.5 mm` parent
branch was retained. The only opt-in change was
`free_flight_tracking_feedback={gain_per_s3:8.0, limit_m_s2:0.12, max_gap_s:0.10}`.
`truth_for_control=false` and `formal_authority=false`.

## Implementation and software verification

**CONFIRMED:** `asm2_integrated.py` now clears the opt-in accumulator at
terminal adoption, initial/replacement reference adoption, and entry into
separation, recovery, hold and continuation. Default-off behavior is preserved.
The focused tests cover default-off command identity, handoff clearing, and
source-gap fail-closed behavior.

**CONFIRMED:** `py_compile` and `git diff --check` pass. The full Non-RL test
suite passes with **782 passed / 2 existing warnings**.

**CONFIRMED:** The rerun O13 saved O11-prefix replay remained zero-physics and
unchanged from its receipt. Maximum bias was `0.0366085 m/s²`, minimum rate
margin `5.55259 rad/s`, minimum motor reserve `0.750299 N`, and clipping count
`0`. The rerun receipt is `.agents/runs/o13_free_flight_tracking_02/receipt.json`.

## Preflight and launch

**CONFIRMED:** Zero-physics preflight passed with `physics_steps=0` and
`native_launches=0`.

**CONFIRMED:** The single launch attempt stopped before PX4 process creation
with `REGISTERED_PROCESS_AFFINITY_REQUIRED`. Registration required CPUs
`[4,6]`, while the host exposed `[0..15]`. The run record is
`.agents/runs/o14_free_flight_native_01/launch_record.json`.

## Verdict

**HARNESS_DEFECT:** O14 has no native flight result. COM/pad-plane/attitude
residuals at 17/18/19/19.204 s, first-contact identity, Q_contact,
Q_clearance, Q_separation, Q_stable, Q_complete, continuation and two-second
hold are **NOT_RUN / UNKNOWN**. This is not evidence for or against the
controller candidate. The registration's stop rule forbids a retry.

The O13 candidate remains isolated. A future native attempt requires a reviewed
affinity-compatible environment and a new authorized registration. Historical
O5/O11/O13 records and all scorer gates remain unchanged.
