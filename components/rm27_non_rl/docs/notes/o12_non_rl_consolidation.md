# O12 Non-RL consolidation and zero-physics preflight

**Date:** 2026-12-06  
**Scope:** saved O5/lease-03/O11 evidence and O1–O11 artifact retention only.

## Result

[CONFIRMED] The read-only preflight is recorded at
`components/rm27_non_rl/.agents/runs/o12_consolidation_01/`, with receipt
`PASS_OFFLINE_CONSOLIDATION_PREFLIGHT`, `physics_steps=0`,
`native_launches=0`, `solver_calls=0`, `scorer_calls=0`,
`hardware_operations=0`, `truth_for_control=false` and
`formal_authority=false`.

[CONFIRMED] The diagnostic read JSON, JSONL-gzip and CSV artifacts only; it did
not import MuJoCo, PX4, a solver, a scorer or a controller.

[REPORTED] The existing O11 offline diagnosis remains unchanged and is the
source of the saved COM/pad/reference alignment CSVs and summaries in
`components/rm27_non_rl/.agents/runs/o11_alignment_diagnosis_01/`.

## 1. Baseline and evaluation-profile matrix

[CONFIRMED] The four M5/legacy registrations and O11 share the following broad
identity in their saved registration and summary files:

- scene SHA-256 `637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`;
- private PX4 binary SHA-256 `6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c`;
- estimator profile `flow_no_mag` and response profile
  `FULL3D_ODOMETRY_FIXED_TARGET_RANGE_NOISE_V1`;
- registered initial position `[10.65, 0.0, 1.1956609949410892]` m, velocity
  `[0, 0, 0]` m/s and attitude `[1, 0, 0, 0]` WXYZ;
- release `16.019999999976005` s;
- state path `Actual native ODOMETRY -> unmodified Onboard
  Telemetry/VehicleState -> axis-only PX4 local NWU/FLU`, with the native
  stream recorded in `RM27_NWU_FLU` / `MUJOCO_NATIVE_LOCKSTEP`;
- `truth_for_control=false` and `formal_authority=false`.

[CONFIRMED] The saved contact outputs use the named profile
`rm27.contact_outcome.v1`; the registration prose still describes the scorer
as “Original outcome-v1”.  Both strings are retained because they are different
identity fields, and no historical result is relabeled.

| Saved case | Registration scope and identity | Saved outcome and scope | Interpretation for comparison |
|---|---|---|---|
| `components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_hold_integral_01/` | [CONFIRMED] `PRIVATE_CONTINUATION_HORIZONTAL_POSITION_INTEGRAL`; 98,480 native steps; no lossless `contact_intervals.jsonl.gz` or receiver lease witness in this path. | [CONFIRMED] Contact `20.4008` s, separation `20.7534` s, recovery PASS, continuation/2 s hold PASS, endpoint error `5.6460` mm; `complete_task=NOT_ASSESSED`. | [CONFIRMED] Best legacy numeric endpoint result, but not canonical receiver-owned evidence. |
| `components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_m5_native_adapter_02/` | [CONFIRMED] Run `n1-m5-native-adapter-02`, `M5_CANONICAL_CONTACT_STREAM_RECEIVER_OWNED_SIMULATION_ONLY_STRICT_CLEARANCE_INIT_RETRY_02`; 258,680 steps; complete lossless interval stream SHA `d033ddd3d803024d8f989f7a31b1e30fd2ed2f82e8fdb7eeb11941cec79ae057`. | [CONFIRMED] Contact `20.4227` s, separation `20.7575` s, recovery PASS, continuation/2 s hold PASS, endpoint error `5.9827` mm; adapter mapping at `canonical_evaluation.json` maps the five canonical terms PASS. | [CONFIRMED] Canonical interval-stream/adapter evidence; it does not contain the receiver snapshot/lease witness used by lease-03/O5. |
| `components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_03/` | [CONFIRMED] Run `n1-m5-native-lease-03`, `M5_RECEIVER_OWNED_CONTACT_LEASE_NATIVE_SIMULATION_ONLY`; 268,040 steps; complete interval stream SHA `7b525a3ddea164be013a2177d59b53337d24ee8c4663b1c8df8cec606871bd49`; receiver snapshot and lease witness present. | [CONFIRMED] Qualified contact `20.3559` s, normal/tangential speed `0.0608629/0.1592314` m/s, separation `20.6942` s, recovery PASS; continuation is `INCOMPLETE` and the saved failure is `TERMINAL_REFERENCE_SUPPORT_EXPIRED`. Canonical Q terms are mapped PASS for the recorded contact/recovery interval, while continuation remains FAIL. | [CONFIRMED] Retained receiver-owned failure comparison; it is not overwritten by O5. |
| `components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_04/` (O5) | [CONFIRMED] Run `n1-m5-native-lease-04`, same M5 receiver-owned scope; 257,880 steps; complete interval stream SHA `a41d0198d41713dd3b2c25c676a16cc0e1407d0ce685595214a72aa2c6b82345`; receiver snapshot and lease witness present. | [CONFIRMED] Qualified contact `20.3262` s, separation `20.6728` s, recovery `21.3621–22.3621` s PASS, 4 cm continuation ends `23.7880` s, 2 s hold ends `25.7880` s, endpoint error `6.7376` mm; all five canonical Q terms map PASS. | [CONFIRMED] Best current canonical/receiver-owned complete-action baseline, still private simulation only and not causal-paired with lease-03. |
| `components/rm27_non_rl/.agents/runs/o11_parent_speed_native_01/` (O11) | [CONFIRMED] Run `n1-o11-parent-speed-native-01`, `PRIVATE_PARENT_BRAKING_CONTACT_RECOVERY_NATIVE_SIMULATION_ONLY`, `flow_no_mag`; 202,471 steps. | [CONFIRMED] FAIL at `20.2471` s with `WRONG_SURFACE_CONTACT`; no qualified contact, separation, recovery or continuation. | [CONFIRMED] Negative native branch evidence; never a baseline success. |

[INFERENCE] “Best Baseline” must be scoped: use O5 for a current canonical
receiver-owned comparison, and retain `contact_hold_integral_01` as the best
legacy numeric endpoint witness.  There is no single unqualified best baseline.

## 2. O1–O11 code and artifact audit

[UNKNOWN] No authoritative current plan or provenance entry recovers an O1
label or a unique O1 artifact.  O1 files are therefore not relabeled; any
historical O1 material remains preserved under its existing path.

[KEEP] The executable `components/rm27_non_rl/rm27_non_rl/` modules remain
core/reusable.  The dependency and test inspection specifically confirms that
`candidate_f.py`, `m3_estimator.py`, `contact_diagnostics.py` and
`approach_feedback.py` are live dependencies, while
`contact_lease_runtime.py` is exercised by the root lease-contract tests.  The
remaining runtime set is also retained:
`__init__.py`, `__main__.py`, `arrival_selection.py`, `asm2_contact.py`,
`asm2_contact_control.py`, `asm2_estimation_integrity.py`,
`asm2_estimation_replay.py`, `asm2_flight_alignment.py`, `asm2_guidance.py`,
`asm2_integrated.py`, `asm2_recoverability.py`, `asm2_recovery_diagnostics.py`,
`asm2_recovery_initialization.py`, `asm2_sensor_estimator.py`,
`continuation.py`, `geometry.py`, `green_guidance.py`, `minco_terminal.py`,
`paths.py`, `planning_policy.py`, `reference_codec.py`, `state_conditioned.py`,
`state_handover.py` and `terminal_selection.py`.

| O artifact | Classification | Reason and retention path |
|---|---|---|
| O2 | [FREEZE] | `docs/notes/o2_contact_window_sensitivity.md/.py` and ignored `o2_contact_window_sensitivity_01/` are timing/recorded-prefix evidence, including the retained negative conclusions. |
| O3 | [FREEZE] | `docs/notes/o3_continuation_support_fixture.md/.py` and ignored fixture preserve the terminal-support guard and default-off candidate evidence. The reusable default-off seam remains in core `continuation.py`. |
| O4 | [FREEZE] | `docs/notes/o4_optin_runtime_replay.md/.py` and ignored receipt preserve the runtime-seam replay; it is not a native qualification. |
| O5 | [FREEZE] | `docs/notes/o5_native_endpoint_retry.md` and `state_path/contact_m5_native_lease_04/` preserve the complete private action, receiver witness, stream and causal limitation. |
| O6 | [FREEZE] | `docs/notes/o6_causal_branch_audit.md/.py` and ignored audit preserve the zero-physics branch/causality result. |
| O7 | [FREEZE] | `docs/notes/o7_exact_state_pair.md/.py` and ignored pair audit preserve `FAIL_NATIVE_PAIR_NOT_ISOLATED`, including the source-transition failure. |
| O8 | [FREEZE] | `docs/notes/o8_query_qualification.md` and ignored split-worker outputs preserve timing PASS / unchanged physical-gate rejection. |
| O9 | [FREEZE] | `docs/notes/o9_terminal_speed_qualification.md` and ignored registrations preserve the terminal-only no-go screen. |
| O10 | [FREEZE] | `docs/notes/o10_parent_speed_qualification.md` and ignored registrations preserve the software-only `+8.5 mm` qualification and negative alternatives. |
| O11 diagnostic | [KEEP] script `docs/notes/o11_native_alignment_diagnosis.py`; [FREEZE] note `o11_native_alignment_diagnosis.md`, native run and ignored output | The script is the current reusable saved-stream geometry/alignment diagnostic; the note and run are historical evidence and remain immutable. |

[FREEZE] The additional historical notes `contact_recovery_research_review.md`,
`history_n1_m1_m4_log.md`, `nr0_evaluation_contract_audit.md` and
`planning_limit_scope.md` remain evidence records rather than competing plans.

[ARCHIVE_CANDIDATE] The already archived Candidate-F snapshots under
`components/rm27_non_rl/docs/archive/` (`CANDIDATE_F_*`,
`CODEX_READ_RECEIPT.md`, `plan_from_gemini.md`) remain archive material; no
new executable module or evidence directory is safe to delete in this audit.

[CONFIRMED] `PROVENANCE.md` records 51 protected/active run directories and 76
unreferenced intermediate directories moved to
`/home/shiuhou/Projects/archive/rm27_non_rl_runs/`, with symlink integrity
`valid=395, broken=0`; O12 did not move, rewrite or delete any run.

## 3. O11 pre-contact divergence decomposition

### Source, epoch and first-row alignment

[CONFIRMED] O11, O5 and lease-03 all have release
`16.019999999976005` s, first recorded frame
`16.023999999975995` s and release-to-first-frame gap
`0.003999999999990678` s.  The same 4 ms gap is present in the first command
row at the first recorded frame.

[CONFIRMED] Their release telemetry channel records all carry source epoch `0`;
the acquired PX4 ODOMETRY source identity is the same
`mavlink:127.0.0.1:18184:sys=93:comp=1:odometry` with source epoch `4`; and the
canonical native frame registration has epoch `0` for all three.

| Case | Original source state time / timestamp / sequence | Source artifact and receiver locator |
|---|---|---|
| O11 | [CONFIRMED] `16.016` s / `16016000000` ns / `16933` | [CONFIRMED] snapshot `n1-o11-parent-speed-native-01:estimated:19.204000`, artifact SHA `1d1a4d51dd82b368572d0837d9443862b4a7697265eb700038bd15842c2656ac`, `telemetry:19.204000` |
| O5 | [CONFIRMED] `16.008` s / `16008000000` ns / `16930` | [CONFIRMED] snapshot `n1-m5-native-lease-04:estimated:19.204000`, artifact SHA `c542254e17f0ad54640f9b52eaeb127682bedafcfc482c39efbb41360bc6972a`, `telemetry:19.204000` |
| lease-03 | [CONFIRMED] `16.008` s / `16008000000` ns / `16930` | [CONFIRMED] snapshot `n1-m5-native-lease-03:estimated:19.224000`, artifact SHA `83eaad24554a28a009745f3f9dcc1a2b362f18a137b8dee276db9dc2512a2c0d`, `telemetry:19.224000` |

[CONFIRMED] Relative to O11, O5 and lease-03 therefore differ by `-8 ms` in
original source time and timestamp and by `-3` source sequence numbers, while
retaining the same source ID and epochs.  Their saved local-NED initial-state
deltas are, respectively, position
`[-0.007748,-0.001296,+0.100754]` mm and velocity
`[-0.006693,-0.011195,+0.099160]` mm/s for O5, and position
`[+2.444697,+0.468127,+0.120478]` mm and velocity
`[+0.481633,-0.013672,+0.097628]` mm/s for lease-03.

[CONFIRMED] The first post-release command at `16.024` s is O11
`[0.000204292,0.000090384,0.000002650]` rad/s and `1.393020` N; O5 is
`[0.000165922,0.000062470,0.000002650]` rad/s and `1.392903` N; lease-03 is
`[0.000174832,-0.000269766,0.000002828]` rad/s and `1.392902` N.  O5 minus
O11 is `[-3.83697e-05,-2.79140e-05,-4.52e-11]` rad/s and `-0.000117310` N;
lease-03 minus O11 is `[-2.94604e-05,-3.60150e-04,+1.77777e-07]` rad/s and
`-0.000117903` N.

[INFERENCE] The saved data support “different initial source sample and first
command” as a real non-pairing difference, but they do not support an epoch
reset or a release-to-first-row discontinuity as the O11-specific cause.

### Tracking error versus estimator error

[CONFIRMED] `frames.jsonl.gz` has no explicit `estimate` field.  Its
`measured` vector is the saved PX4 body-rate telemetry, as shown by the
recorded `executed_bench.py`; the position estimate is instead present in each
saved command row under `observation.local_position`.

[CONFIRMED] O12 maps that saved local-NED estimate with each run's saved
release translation and NED→NWU matrix, then subtracts the same-row saved
truth position offline.  The estimator sample age is retained: approximately
4 ms at 17–19 s, 8 ms at the 19.204 s row, and the source sample age is about
16 ms at 17–19 s and 4 ms at the adoption row.

The table reports `COM actual-reference norm / estimator estimate-actual norm`
in millimetres.  The first term is read from the existing O11 diagnostic CSV;
the second is computed by the zero-physics O12 script.

| Time | O11 | O5 | lease-03 |
|---:|---:|---:|---:|
| `17.000 s` | [CONFIRMED] `2.958 / 1.159` | [CONFIRMED] `2.846 / 1.275` | [CONFIRMED] `2.775 / 1.456` |
| `18.000 s` | [CONFIRMED] `9.158 / 5.175` | [CONFIRMED] `4.650 / 5.912` | [CONFIRMED] `4.071 / 5.855` |
| `19.000 s` | [CONFIRMED] `38.146 / 4.699` | [CONFIRMED] `2.987 / 4.238` | [CONFIRMED] `2.197 / 4.638` |
| `19.204 s` | [CONFIRMED] `43.637 / 5.824` | [CONFIRMED] `2.936 / 5.522` | [CONFIRMED] `2.782 / 5.945` |

[CONFIRMED] The existing O11 alignment diagnosis places the first COM residual
above its 5 mm diagnostic marker at `17.7600` s and the first pad-plane residual
above 5 mm at `18.2840` s.  At terminal adoption `19.2040` s the O11
actual-reference COM residual is `43.637` mm, pad-plane residual `22.192` mm
and attitude residual `0.573°`; at the nearest pre-contact frame `20.2440` s
the intended pad is `60.525` mm from the target plane while its reference is
`10.047` mm away.

[INFERENCE] The earliest demonstrated O11 limitation is free-flight
position/reference tracking or the state-to-terminal handoff: its COM residual
grows from `2.958` mm at 17 s to `43.637` mm at adoption, while its estimator
error at adoption (`5.824` mm) is close to O5 (`5.522` mm) and lease-03
(`5.945` mm).  The saved estimator error is therefore not large enough, by
itself, to explain the O11/O5 divergence.

[UNKNOWN] These non-paired streams cannot identify whether the remaining cause
is reference construction, state freshness/propagation, command timing,
actuator response or their interaction.  The saved traces do not provide a
qualified covariance or PX4 internal actuator state, and the O11 frame-level
command-to-activation mismatch (`0.0169` N at the nearest pre-contact frame)
does not isolate saturation or a gain.

[CONFIRMED] O11's first event at `20.2471` s is
`collision_proxy_00_151 -> rmuc2027_surface_35075`, rejected for
`WRONG_AIRCRAFT_GEOM`, `WRONG_SURFACE`, `OUTSIDE_REGION`, `PLANE_ERROR`,
`SURFACE_NORMAL` and `TANGENT_SPEED`, with normal/tangential speeds
`0.1655/0.3969` m/s; no scorer or threshold was changed.

## 4. Roadmap recommendation

[INFERENCE] **MODIFY** the current ROADMAP priority to closed-loop free-flight
tracking/estimation and independent-start evaluation before local offset or
timing tuning and before any new native launch.  The evidence is strong enough
to prioritize that layer, but the streams are not paired well enough to claim a
single root cause.

[CONFIRMED] Keep O5 as the scoped canonical comparison, preserve lease-03's
continuation FAIL and O11's wrong-surface FAIL, and keep O10's `+8.5 mm` branch
out of shared/default behavior.

[INFERENCE] The next admissible engineering step is another saved-data/zero-
physics alignment check that makes the source sample, first recorded row,
command history, terminal adoption residual and independent-start identity
explicit before a separately registered native proposal is considered.

[UNKNOWN] O11 does not prove global physical infeasibility, and O5 does not
prove that the endpoint-cap candidate caused its PASS.

## 5. Reproduction and verification

[CONFIRMED] Reproduce the new read-only preflight with:

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONDONTWRITEBYTECODE=1 python3 \
  components/rm27_non_rl/docs/notes/o12_consolidation_preflight.py \
  --output components/rm27_non_rl/.agents/runs/o12_consolidation_01
```

[CONFIRMED] The script was compiled with `python3 -m py_compile` and the
existing root-invoked Non-RL suite remains **780 passed, 2 existing
deprecation warnings**:

```bash
PYTHONPATH=/home/shiuhou/Projects/rm27_drones \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 \
  /home/shiuhou/venvs/mujoco/bin/python -m pytest \
  components/rm27_non_rl/tests -q
```

[CONFIRMED] `git diff --check` passes after the O12 note, plan, roadmap and
handoff pointers were updated. The repository still contains unrelated dirty
research changes; none were reset, staged, committed or pushed by this task.

