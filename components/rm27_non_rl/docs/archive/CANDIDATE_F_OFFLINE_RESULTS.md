# Candidate F — Offline NO-GO

## Decision and scope

The fixed-time joint search found **0/98 admissible trajectories**. Every original precheck first rejected `FORWARD_REACCELERATION`. No native validation proposal is warranted for this F. No controller, estimator, physics, scoring or safety limit was changed. No new physical trajectory, contact or recovery was simulated.

All 98 preregistered grid points were evaluated in **37.991 s**, without errors or timeouts. Mean per-candidate evaluation was 0.341 s; maximum 0.463 s. The 98 include two zero-midpoint-offset consistency controls at the two lower terminal speeds; the other **96 actually change the intermediate shape**. These controls reproduce the archived E first-profile precheck values. The original E runner, C/D experiments and A/B native trials were not rerun. Historical evidence is read-only.

See [specification](CANDIDATE_F_SPEC.md), [implementation](rm27_non_rl/candidate_f.py), [configuration](configs/asm2_candidate_f_offline.json), [all candidate rows](artifacts/asm2_handover/candidate_f_01/all_candidates.csv) and [decision](artifacts/asm2_handover/candidate_f_01/decision.json). Raw `candidate_000.json` through `candidate_097.json` preserve every generated polynomial, parameter tuple, precheck and independent measurement. None was deleted because it failed.

## Controlled A / E / F comparison

|Reference|Nominal tangent choice at plane crossing|Midpoint changes (position, velocity)|Peak positive forward acceleration|Original admission|
|---|---:|---|---:|---|
|Archived A|0.12 m/s|Original|+0.004958 m/s²|PASS, archived|
|Archived E|0.08 m/s|Original|+0.209790 m/s²|FAIL, archived|
|F #039, least acceleration in its group|0.08 m/s|+0.008 m, +0.020 m/s|+0.019724 m/s²|FAIL|
|Archived E|0.04 m/s|Original|+0.444549 m/s²|FAIL, archived|
|F #081, least acceleration in its group|0.04 m/s|+0.004 m, +0.020 m/s|+0.091839 m/s²|FAIL|

Limit: **+0.010 m/s²**. A and F peaks above were computed from the stationary points of acceleration in their saved seventh-order segments, with endpoints included. E values are its archived original sampled precheck; dense F consistency rows agree to sampling precision. Analytic readback generates no new reference or physical rollout. The best-by-acceleration entries are **diagnostic failures**, not candidates selected by the registered admission/ranking rule.

The shape variables substantially reduce the specific E violation, but do not create an accepted improvement over A. The most favorable F acceleration is still larger than A's, and the affected references have additional geometric/dynamic failures.

## Earliest and independent constraints

F #039 peaks in the first braking segment at reference time **1.043898 s**; #081 peaks in the second at **1.658764 s**. Forward-speed rebound is **0.004885 / 0.005963 m/s**, respectively, also exceeding the existing **0.001 m/s** rebound allowance. Redistributing midpoint displacement and velocity moves the acceleration violation between phases; endpoint feasibility alone does not ensure a permissible path.

|Independent diagnostic|F #039|F #081|
|---|---:|---:|
|Peak COM speed|0.569661 m/s|0.561298 m/s|
|Peak analytic angular rate|4.973841 rad/s|4.880619 rad/s|
|Peak pad-point tangent speed in the contact-check window|0.491624 m/s|0.548392 m/s|
|Minimum sampled finite edge margin|−6.201 mm|−18.883 mm|
|Minimum precontact hull-to-target-plane margin|−0.314 mm|−0.632 mm|
|Original nominal rate/motor demand check|FAIL|FAIL|
|p/v/a/j phase continuity and fixed boundary check|PASS|PASS|

The point-speed gate remains 0.25 m/s. These violations occur along the approach/contact window; a small prescribed tangent velocity at the intended crossing does not bound earlier `v_COM + omega_world × r_world`. The independent geometry flags concern the nominal reference, not an observed native collision. The combined rate/motor checker returns no demand when rejected; its rejection must not be misreported as measured physical motor saturation.

The stored terminal arrays describe the end of the nominal depth-crossing tail, while the configured slope speed describes the intended plane-crossing state. Original `centered_terminal` propagates the latter through 0.5 mm depth using the same acceleration. Consequently end-of-reference tangent speeds are **0.110899 / 0.070899 m/s**, normal speeds **0.071589 m/s**, and rates approximately zero. These are not the native first-contact velocities. COM terminal vectors and every pad vertex's velocity are retained separately.

Independent failures over each 49-point group overlap:

|Failure|0.08 m/s group|0.04 m/s group|
|---|---:|---:|
|Forward reacceleration|49|49|
|Rate or motor authority|23|25|
|Contact-point velocity|33|42|
|Contact alignment|23|27|
|Finite plate edge|12|23|
|Precontact airframe/forbidden plane|10|22|

All **98/98** preserve initial/terminal conditions and segment C3 continuity at the registered numerical tolerance. Thus a segment discontinuity is not the demonstrated cause. Motor feasibility passes for 50/98 references, but none of those passes all other gates. No whole-scene enclosure query was necessary after rejection; that field is **NOT_RUN**, not PASS.

## Clearance and prediction limits

Every record includes minimum hull-to-target-plane distance over the entire nominal reference, precontact plane clearance, finite edge margin and phase/contact kinematics. These are distinct from distance to every obstacle. Whole-scene minimum clearance remains null and its check NOT_RUN because all candidates fail earlier gates. No unmeasured global clearance is reported as zero or safe.

The reference extends slightly beyond ideal plane crossing by design; its complete-tail plane penetration is not a simulated post-impact collision. The separate precontact failures above occur before that endpoint distinction and cannot be dismissed as the intended terminal depth. Sampling is not a continuous swept-volume certificate.

The source is the same archived synthetic IMU/external-estimator state at 0.76 s, represented at 0.82 s, and motor state reconstructed from command history. No ground-truth attitude substitution, true rotor-state initialization or new physical-state reset occurred. No real VIO or calibrated estimator covariance is demonstrated.

## Answers to the research questions

1. **New feasible trajectory?** No within the frozen 98-point F grid. This is not a proof that the continuous parameter box or all lower-speed trajectories are infeasible.
2. **Improvement over A?** None that meets admission. Compared with E, the best acceleration violation shrank; that partial numerical improvement does not supersede A.
3. **Remaining bottlenecks?** Monotonic deceleration/forward rebound for every grid point, with additional point-speed, finite-edge, alignment and rate/motor limitations on many choices. The two least-acceleration references violate multiple constraints.
4. **Why could a suitable terminal state help recovery?** Lower actual tangent velocity could reduce the velocity that separation/braking must remove. This experiment tests approach compatibility only; it does not demonstrate that benefit. A terminal scalar and a gravity-coast ranking are insufficient to predict impact outcome.
5. **What still needs native validation?** Actual first contact/impulse, rotor response, forbidden secondary contacts, estimator validity, 5 mm release gating, 0.95 m/s envelope, 8 cm separation and one-second hold. This F does not qualify to request those trials.

No `CANDIDATE_F_NATIVE_PROPOSAL.md` was created because no candidate passed. The experiment stops here; it does not expand duration, vertical motion, attitude limits, bounds or controller architecture.

## Reproduction and tests

From `/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl`, use a fresh output path:

```bash
unset PYTHONHOME PYTHONPATH
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MUJOCO_GL=egl
/home/shiuhou/venvs/mujoco/bin/python .agents/runs/asm2_handover/candidate_f_offline.py register --output artifacts/asm2_handover/candidate_f_reproduction
/home/shiuhou/venvs/mujoco/bin/python .agents/runs/asm2_handover/candidate_f_offline.py evaluate --output artifacts/asm2_handover/candidate_f_reproduction
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest -q tests/test_asm2_contact.py tests/test_asm2_estimation_replay.py
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest -q
```

The readback command below only consumes the saved original F records and writes derived CSV/plots, not new candidates:

```bash
/home/shiuhou/venvs/mujoco/bin/python .agents/runs/asm2_handover/candidate_f_report.py
```

- **PASS:** 39 focused tests (0.81 s); 166 full Non-RL tests (4.61 s); complete 98-point evaluation; source/history hash preservation.
- **FAIL:** Candidate F offline admission, 0/98; no full-cycle improvement.
- **NOT_RUN:** whole-scene checks after early rejection, new native trials/replays, shared Sim/M3 regression in this turn, independent held-out evaluation.
- **BLOCKED:** no tooling or dependency blocker. Failure is scientific admission within the declared family.

The isolated code remains as the requested reproducible experiment; it is not installed into FlightRuntime or the production controller. No commits, pushes, RL or hardware operations. New native usage **0**, historical R3.3 consumption still **2/12**.
