# O18 live-estimator baseline

**CONFIRMED** O18 executed one fresh native run with current PX4 ODOMETRY
and free-flight tracking feedback disabled. The registration retains the
O11 +8.5 mm parent setting, 30 ms query deadline and contact/recovery gates.
The run used CPUs 4 and 6, one BLAS thread and the same flow_no_mag profile.

- Scene SHA is `637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`.
- PX4 binary SHA is `6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c`.
- Scorer is `rm27.contact_outcome.v1`.
- `truth_for_control=false`, `formal_authority=false`.

**CONFIRMED** Zero-physics preflight passed. The saved O5 wire replay exercised
Telemetry → AcquiredState → PathController over 2,442 commands. Rate and
collective matched the saved commands exactly, including terminal adoption,
continuation planning/adoption and estimated completion. This used O5's saved
terminal candidate and its own planner configuration. O18's new native query
was independently recomputed.

**CONFIRMED** Native query passed in 29.514 ms. Terminal adoption occurred
at 19.224 s, with COM residual 2.475 mm and attitude residual 0.509°.
The raw-message audit matched every one of 2,695 issued command-state rows
to the most recently received ODOMETRY position and sample timestamp.
Maximum position mismatch was zero, source identity count was one and
sample ages were 4–16 ms.

## Native result

**CONFIRMED** Qualified first contact occurred at 20.3610 s.
The registered rear pad `contact_rear_000` touched
`rmuc2027_surface_35364` and `rmuc2027_surface_36293`.
First-record normal/tangential speeds were 0.04723/0.18124 m/s and
attitude error was 1.194°. The recorded contact checks passed.

| Stage | Observed result |
|---|---|
| Last contact | 20.3634 s |
| Separation | 20.6961 s |
| Stable recovery | 21.4145–22.4145 s, PASS |
| Continuation adoption | 22.7840 s, PASS |
| Planned 4 cm motion end | 23.8080 s |
| Actual target hold for 2 s | INCOMPLETE |
| Run termination | 26.8040 s, TERMINAL_REFERENCE_SUPPORT_EXPIRED |

**CONFIRMED** All five mapped canonical terms Q_contact, Q_clearance,
Q_separation, Q_stable and Q_complete are PASS. Schema validation passed.
These terms cover the contact/recovery aggregate. The whole native summary
is FAIL because continuation's actual target hold remained incomplete.

**CONFIRMED** At the last saved frame, 26.8000 s, estimated goal error was
6.870 mm and the estimator-side completion latch was true. Actual goal error
was 23.668 mm. Over the final two seconds of sampled frames, actual goal
error ranged from 21.483 to 23.668 mm against the original 10 mm tolerance.
The 20 ms lookahead requested at 26.8040 s exceeded the finite reference end
at 26.8080 s. A support-cap change alone would not make those saved positions
pass the hold gate.

**CONFIRMED** The run retained 268,040 complete native intervals, exited PX4,
and reported unchanged frozen sources. Its single allocation is exhausted.
Native runtime was 314.17 s wall.

## Pre-contact comparison

**CONFIRMED** Each cell gives COM mm / signed pad-plane mm / attitude degrees
against that run's reference history. O18 adopted at 19.224 s, 20 ms later
than O11/O17, so the 19.204 s row is a common-clock comparison.

| Time (s) | O18 | O17 | O11 | O5 |
|---:|---:|---:|---:|---:|
| 17.000 | 2.846 / −2.807 / 0.010 | 3.185 / −2.134 / 0.050 | 2.958 / −2.112 / 0.070 | 2.846 / −2.807 / 0.010 |
| 18.000 | 4.650 / −3.988 / 0.140 | 6.912 / +0.981 / 0.175 | 9.158 / +3.038 / 0.137 | 4.650 / −3.988 / 0.140 |
| 19.000 | 2.413 / −0.979 / 0.323 | 40.734 / +17.785 / 0.971 | 38.146 / +17.578 / 0.441 | 2.987 / −0.749 / 0.307 |
| 19.204 | 2.329 / +1.358 / 0.496 | 58.964 / +27.644 / 1.339 | 43.637 / +22.192 / 0.573 | 2.936 / +1.572 / 0.435 |

**INFERENCE** Keep O18 as the current live-estimator contact/recovery baseline.
The evidence supports investigating post-contact estimate-to-actual position
error and continuation reference support next. An exact-state causal effect
and robustness across independent starts remain **UNKNOWN**.

## Evidence and reproduction

Artifacts are in `components/rm27_non_rl/.agents/runs/o18_live_estimator_native_01/`.
They include registration/budget, wire_replay_verified_ports.json,
preflight.json, live_input_audit.json, comparison.json,
canonical_evaluation.json, continuation_diagnosis.json, the alignment plot/CSV,
and original native streams under path_inverse/.

The reused alignment plot follows the terminal/recovery reference through the
full trace. After continuation adoption at 22.784 s, its residual uses that
older reference. The goal-hold figures above instead use the adopted
continuation goal recorded in continuation_diagnosis.json.

From the repository root, offline analysis is reproducible with

```sh
PYTHONPATH=.:components/rm27_non_rl:components/rm27_sim \
  /home/shiuhou/venvs/mujoco/bin/python3 \
  components/rm27_non_rl/.agents/runs/o18_live_estimator_native_01/analyze.py
PYTHONPATH=.:components/rm27_non_rl:components/rm27_sim \
  /home/shiuhou/venvs/mujoco/bin/python3 \
  components/rm27_non_rl/.agents/runs/o18_live_estimator_native_01/audit_live_input.py
```

**CONFIRMED** Focused tests passed 72 cases, the Non-RL suite passed 782,
and simulator M3 regression passed 58 tests plus four subtests. Python
compilation and git diff --check passed. M3 regression is a separate test
workload from the one registered O18 native launch.
