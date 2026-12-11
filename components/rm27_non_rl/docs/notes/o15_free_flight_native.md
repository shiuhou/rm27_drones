# O15 free-flight feedback native validation

**CONFIRMED:** O15 used a fresh private registration at
`.agents/runs/o15_free_flight_native_01/`. The registration preserves the O11
scene SHA, PX4 binary SHA, `flow_no_mag`, `rm27.contact_outcome.v1`, O10
`+8.5 mm` parent branch, and all existing gates. The only enabled candidate is
`free_flight_tracking_feedback={gain_per_s3:8.0, limit_m_s2:0.12, max_gap_s:0.10}`.
The launch was pinned with `taskset -c 4,6`.

**CONFIRMED:** Zero-physics preflight passed. The single native launch started,
advanced `160240` MuJoCo steps to `16.024 s`, and preserved source identities.

**REPORTED / HARNESS_DEFECT:** The private O15 copy of `state_path.py` raised
`KeyError: 'start_s'` on its first feedback-integrator command. The copied
candidate stored `gain_per_s3`, `limit_m_s2`, and `max_gap_s`, while the runner
expected a separate `start_s` field. The process exited before the 17.0 s
diagnostic window.

The saved outcome has no first contact, separation, recovery, continuation, or
hold result. Therefore O15 COM, pad-plane, and attitude residuals at
17.0/18.0/19.0/19.204 s are **NOT_RUN / UNKNOWN**. First-contact geometry and
normal/tangential speeds are **NOT_RUN / UNKNOWN**. The canonical
`Q_contact`, `Q_clearance`, `Q_separation`, `Q_stable`, and `Q_complete` values
are **NOT_RUN / UNKNOWN**. Continuation and two-second hold are **NOT_RUN**.

The O15 launch record is
`.agents/runs/o15_free_flight_native_01/launch_record.json`, and the traceback
is `path_inverse/failure.txt`. No retry, gain change, limit change, controller
source change, scorer change, or historical-run modification was made after the
failure. Candidate physical improvement remains **UNKNOWN**.
