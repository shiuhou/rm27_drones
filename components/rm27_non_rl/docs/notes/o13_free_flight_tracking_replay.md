# O13: isolated free-flight tracking replay

This checkpoint addresses only the O11 pre-contact position divergence. It does not re-audit O1–O11 or alter any historical PASS/FAIL record.

## Finding

- **CONFIRMED:** O11's saved COM residual grows from **2.958 mm at 17.000 s** to **43.637 mm at 19.204 s**. O5 is **2.846 → 4.650 → 2.987 → 2.936 mm** at 17/18/19/19.204 s. These are saved evaluator-side truth/reference values from [`o11_alignment.csv`](../../.agents/runs/o11_alignment_diagnosis_01/o11_alignment.csv) and [`o5_alignment.csv`](../../.agents/runs/o11_alignment_diagnosis_01/o5_alignment.csv).
- **CONFIRMED:** Across **796 matching command ticks, 16.024–19.204 s**, O11 versus O5 reference differences are small: position max **0.171 mm**, velocity max **0.135 mm/s**, acceleration max **0.301 mm/s²**, jerk max **1.023 mm/s³**. Issued body-rate difference is at most **5.62e-5 rad/s** and collective difference at most **0.161 mN**. Source id and epoch remain the same (`mavlink:127.0.0.1:18184:sys=93:comp=1:odometry`, epoch 4); the saved source rows begin at sequence 16933 and end at 19820 for both runs.
- **CONFIRMED:** The O7 endpoint-cap saved prefix is command-side identical to O11 through 19.140 s. The retained O7 baseline branch has **0 estimator/reference rows** in `commands.jsonl.gz`, so it is explicitly `BLOCKED_MISSING_COMMAND_SIDE_ESTIMATOR_FIELDS`; no fabricated O7 state was used.
- **INFERENCE:** The 43.637 mm divergence is not explained by an O11 parent reference demanding materially different kinematics. The first observable difference is in the closed-loop actual/actuator response while estimator/reference residuals remain O5-like. The exact split among actuator dynamics, estimator/command timing, and model mismatch remains **UNKNOWN**; this replay does not claim a unique root cause.

## Isolated candidate

The candidate adds an opt-in `free_flight_tracking_feedback` seam in [`asm2_contact_control.py`](../../rm27_non_rl/asm2_contact_control.py) and wires it through [`asm2_integrated.py`](../../rm27_non_rl/asm2_integrated.py). It integrates the measured estimator/reference horizontal position error with a causal trapezoid rule, clamps acceleration bias to the configured limit, rejects time reversal or source gaps, and forces the vertical bias to zero. It is absent by default, so the historical command path is unchanged unless a caller supplies:

```json
{"gain_per_s3": 8.0, "limit_m_s2": 0.12, "max_gap_s": 0.10}
```

The correction enters before the existing force/motor caps; no scorer threshold, physical reserve, attitude/rate limit, PX4 setting, RL path, or default configuration changed. The focused contract is `test_free_flight_tracking_feedback_is_bounded_and_default_off`.

## Zero-physics replay

[`o13_free_flight_tracking_replay.py`](o13_free_flight_tracking_replay.py) feeds the saved estimator state and saved `current_reference_pvaj` rows into baseline and opt-in `ApproachTracker` instances. It never creates a plant or native process. The receipt is [`receipt.json`](../../.agents/runs/o13_free_flight_tracking_01/receipt.json), with per-tick details in `o11_tracker_rows.jsonl` and `o7_endpoint_cap_tracker_rows.jsonl`.

| replay | rows | max horizontal bias | max rate | min rate margin | min motor reserve | clipped |
|---|---:|---:|---:|---:|---:|---:|
| O11 saved prefix | 796 (552 in 17–19.204 s) | 0.03661 m/s² | 0.14741 rad/s | 5.553 rad/s | 0.7503 N | 0 |
| O7 endpoint-cap prefix | 780 (536 through 19.140 s) | 0.03637 m/s² | 0.14741 rad/s | 5.553 rad/s | 0.7503 N | 0 |

**CONFIRMED:** The candidate remains inside the existing software rate and motor bounds, with no clipping; maximum command change versus the no-feedback tracker is **0.0261 rad/s** and **0.316 mN** on O11. The largest measured candidate tick wall time was **1.14 ms** (O7), below the 30 ms software deadline used by the surrounding path gate.

**UNKNOWN / limitation:** This is a recorded-estimator closed-loop command replay, not a dynamic rollout. It cannot produce a new actual truth/reference residual. The historical 43.637 mm O11 residual therefore remains unchanged in this turn; physical improvement requires one separately registered native validation.

## Decision

**Candidate status: ISOLATED / READY FOR ONE FRESH NATIVE VALIDATION; native GO is not claimed yet.** The next native registration must enable only this candidate, preserve the O11 scene/PX4/scorer/gates, and compare against the retained O11/O5 identities. No native launch was made here.

Replay receipt counters are `physics_steps=0`, `native_launches=0`, `solver_calls=0`, `scorer_calls=0`, and `hardware_operations=0`.
