# O16 free-flight runner replay

**CONFIRMED:** O16 used a new ignored private runner copy under
`.agents/runs/o16_free_flight_runner_01/`. It ran with `taskset -c 4,6` and
patched only that copy. No shared controller, scorer, PX4 source or historical
run changed. MuJoCo stepping and native runtime entry were blocked by the
replay harness.

**CONFIRMED** The O15 adapter sent free-flight settings to the continuation
integrator, which expected `start_s` and `gain_s3`. O16 initializes the separate
free-flight accumulator from the first estimator source timestamp and holds
the bias on repeated source samples. It rejects an excessive source gap or
time reversal. The reset-only version failed the first-command gate at
`19.204 s` with a `0.0223584 rad/s` rate jump and `0.000120062 N` collective
jump against the original `1e-5` limits. The final version fades the issued
correction to zero over the registered 60 ms adoption lead and clears the
accumulator at adoption. The adoption check exercises the same correction as
the issued-command path.

**CONFIRMED:** Saved O11 replay with feedback reached terminal adoption and
passed every adoption gate. Maximum feedback bias was `0.0364048 m/s²`, maximum
rate delta against the saved command was `0.022204 rad/s`, maximum collective
delta `0.0001739 N`, and source-gap/time-order checks both rejected correctly.
The default-off O11 replay had zero command delta and passed adoption.

**CONFIRMED:** Saved O5 replay with feedback reached terminal adoption,
continuation planning and continuation adoption. All continuation gates passed,
the 2 s continuation fixture completed, maximum feedback bias was
`0.0365505 m/s²`, and `757` continuation-integral rows were exercised. The
default-off O5 replay retained zero command delta and the same continuation
result.

**CONFIRMED** Fresh O11 query and adoption passed in the paired run at
`27.86 ms` with feedback off and `26.49 ms` with feedback on for query
validation. An earlier feedback-on query took `35.28 ms` and triggered the
original 30 ms deadline. Timing repeatability remains unverified.

**UNKNOWN** Closed-loop drift, physical contact and recovery for this
candidate. O16 logged zero physics steps and zero native launches.

From the repository root, replay with

```sh
taskset -c 4,6 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:components/rm27_non_rl:components/rm27_sim /home/shiuhou/venvs/mujoco/bin/python3 components/rm27_non_rl/.agents/runs/o16_free_flight_runner_01/replay.py
```

The private directory contains `runner.patch`, `paired_receipt.json`,
`reset_only_receipt.json` and the earlier timing result in `receipt.json`.
Python compilation and `git diff --check` passed.
