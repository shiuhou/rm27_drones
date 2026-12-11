# O17 free-flight feedback native validation

**CONFIRMED** One PX4/MuJoCo run on CPUs 4 and 6 consumed the O17 allocation.
The O16 runner source matched byte for byte. The O11 scene, PX4 binary,
`flow_no_mag` profile, recorded estimator prefix, start, `+8.5 mm` parent
branch and `rm27.contact_outcome.v1` gates matched the registration. The
zero-physics preflight passed and the exact runner adopted the terminal
reference in the saved-input replay. Replay query validation took 25.45 ms
with feedback on.

**CONFIRMED** Native query validation passed in 26.77 ms at 19.144 s. Terminal
adoption passed at 19.204 s in 5.27 ms with zero collective jump and a
(4.16 × 10⁻¹⁷) rad/s rate difference. Native execution stopped before first
contact at 20.4854 s with `NATIVE_FLIGHT_ENVELOPE`. Speed reached
0.9500547 m/s against the 0.95 m/s limit. The interval had no contact,
19.25° tilt and 2.535 rad/s body rate. The runner saved all 204,854
native intervals and PX4 exited. First-contact identity and speed are
unavailable. Separation, recovery, continuation and the 2 s hold were
unreached. Canonical mapping and schema validation completed.

| Q_contact | Q_clearance | Q_separation | Q_stable | Q_complete |
|---|---|---|---|---|
| BLOCKED | PASS | BLOCKED | BLOCKED | BLOCKED |

**CONFIRMED** The table uses native COM and the signed contact-pad plane
residual relative to each run's saved reference history. Each cell shows
COM mm / pad-plane mm / attitude degrees.

| Time (s) | O17 | O11 | O5 |
|---:|---:|---:|---:|
| 17.000 | 3.185 / −2.134 / 0.050 | 2.958 / −2.112 / 0.070 | 2.846 / −2.807 / 0.010 |
| 18.000 | 6.912 / +0.981 / 0.175 | 9.158 / +3.038 / 0.137 | 4.650 / −3.988 / 0.140 |
| 19.000 | 40.734 / +17.785 / 0.971 | 38.146 / +17.578 / 0.441 | 2.987 / −0.749 / 0.307 |
| 19.204 | 58.964 / +27.644 / 1.339 | 43.637 / +22.192 / 0.573 | 2.936 / +1.572 / 0.435 |

**CONFIRMED** The maximum horizontal feedback bias was 0.03640 m/s².
All 1,056 common O17/O11 command rows used identical saved estimator records.
Before adoption, peak component differences in commanded rate and collective
were 0.02220 rad/s and 0.174 mN. The 261 common rows after adoption had
identical commands. Both runs acquired a 16.016 s estimator sample at release.
Their complete native internal states were unpaired.

**INFERENCE** Park this candidate on the recorded-estimator profile. The
feedback changed pre-adoption commands while consuming the same estimator
trajectory, and adoption COM error grew by 15.327 mm. A fixed estimator
replay cannot show how a live estimator would respond to the changed flight.
The effect with a live estimator and the contribution of launch-state or
actuator history remain **UNKNOWN**.

Run artifacts are under `.agents/runs/o17_free_flight_native_01/`.
`runner_replay.json` and `preflight.json` record the launch checks.
`path_inverse/summary.json`, `budget.json`, `comparison.json` and
`alignment/` hold the physical result, allocation, comparison and plot.
The saved traces can be reanalyzed from the repository root using

```sh
PYTHONPATH=.:components/rm27_non_rl:components/rm27_sim \
  /home/shiuhou/venvs/mujoco/bin/python3 \
  components/rm27_non_rl/.agents/runs/o17_free_flight_native_01/analyze.py
```
