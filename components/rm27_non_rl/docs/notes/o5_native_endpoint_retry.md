# O5 native retry: completed continuation endpoint support

Date: 2026-12-05. This note records one newly registered private native trial. It does not replace or relabel `contact_m5_native_lease_03`.

## Question and isolated change

Lease-03 completed qualified contact, separation and one-second recovery, then stopped at `TERMINAL_REFERENCE_SUPPORT_EXPIRED` near the finite continuation reference endpoint. O3/O4 first reproduced the guard with 0 physics and exercised the default-off runtime seam. O5 copied the lease-03 private source snapshot into a new run and changed only the local `state_path.py` support check:

- after the private continuation completion latch, and while `now <= reference.end`, cap the projected support lead at the finite endpoint;
- incomplete continuations retain the original full lookahead and fail closed;
- after the endpoint the original domain guard still fails closed;
- counterfactual `PathController.__new__` probes without a continuation object are treated as incomplete.

The exact diff is `candidate_tail_support.patch` in the O5 run. The production `continuation.py` seam remains opt-in and default-off; no shared controller or authority profile was changed.

## Registration and execution

Run directory:

`components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_04/`

The run has a fresh registration, `native_remaining=1`, a fresh 0-physics preflight and one `path_inverse` native launch. It reuses the registered ASM2 142 g scene, private PX4 binary, flow/no-mag profile, sensor configuration, controller, actuator chain, collision geometry, `rm27.contact_outcome.v1` outcome profile and unchanged gates. Preflight recorded 0 physics/native launches, scene SHA-256 `637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`, binary SHA-256 `6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c`, and 94 source identities.

Native execution used 257,880 physics steps and one launch, exited normally, preserved source files and did not reset after release. The run stayed `CONTACT_RECOVERY_SIMULATION_ONLY`, with `truth_for_control=false`, `formal_authority=false`, no hardware operation and no RL coupling.

## Measured stages

From `path_inverse/summary.json` and `contact_outcome.json`:

- qualified first contact: **20.3262 s**; normal speed **0.07383 m/s**, tangential speed **0.11402 m/s**, attitude error **1.4019°**, surface-normal error **1.3430°**;
- last contact: **20.3304 s**;
- separation: **20.6728 s**;
- stable recovery: **21.3621–22.3621 s**, one-second hold PASS;
- continuation plan/adoption: plan at **22.7040 s**, adoption at **22.7640 s**, 4 cm motion ends at **23.7880 s**;
- continuation hold: **2.0 s** through **25.7880 s**, endpoint error **6.7376 mm** against the **10 mm** tolerance;
- native outcome summary: PASS, no failure.

The lossless stream has 257,880/257,880 contiguous rows, frame `RM27_NWU_FLU`, clock `MUJOCO_NATIVE_LOCKSTEP`, all 3,522 aircraft and 7,273 registered collision geometries, and stream SHA-256 `a41d0198d41713dd3b2c25c676a16cc0e1407d0ce685595214a72aa2c6b82345`. The receiver lease witness contains an admitted estimated snapshot and `REQUEST → ACCEPT → ACK → COMMIT → DISPATCH ×4 → CLOSE`; its audit passes.

The shared adapter was run after the native trial. Schema validation passed and all five mapped terms are PASS: `Q_contact`, `Q_clearance`, `Q_separation`, `Q_stable`, and adapter-scoped `Q_complete`. The adapter's `Q_complete` is the canonical four-term contact/recovery aggregate; the separate continuation and 2 s hold result above is taken from the native outcome summary.

## Comparison and interpretation

Lease-03 remains unchanged and remains FAIL for continuation:

- lease-03: contact 20.3559 s, separation 20.6942 s, recovery 21.4074–22.4074 s, continuation FAIL at `TERMINAL_REFERENCE_SUPPORT_EXPIRED`;
- lease-04: contact 20.3262 s, separation 20.6728 s, recovery 21.3621–22.3621 s, continuation PASS.

This is a separately registered retry, not an exact-state paired counterfactual. The two native command streams already differ in their first released command because estimator/noise/runtime initialization is not an exact replay pair. Lease-04 ended at 25.7880 s while its registered reference endpoint was 26.7880 s; therefore the trace does not measure a native command at the boundary where the support lead would be materially capped. O3/O4 remain the direct evidence for the endpoint-cap branch and post-end fail-closed behavior. The O5 trial is valid private complete-action evidence compatible with the candidate, but it does **not** isolate the candidate as the cause of the improvement.

## Decision

**Keep:** the O5 source snapshot, receipt, native stream, canonical-shaped mapping and lease witness as a new private simulation PASS for the complete contact → separation → recovery → continuation action.

**Preserve:** lease-03's continuation FAIL, all earlier complete/failed runs, model/scorer/frame identities and budget records.

**Do not promote yet:** the endpoint-cap candidate into shared/default controller behavior or formal/hardware authority. The native causal effect remains unisolated and the actual boundary-cap effect was not observed in this run.

Receipt: `components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_04/receipt.json`.
