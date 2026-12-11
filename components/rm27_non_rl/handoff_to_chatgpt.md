# RM27 Non-RL handoff

**Snapshot:** 2026-12-10
**Research line:** RM27 Non-RL

M20 airborne noncontact sensor-only SITL: one completed speed-and-stop flight each at 0.50, 0.80 and 1.20 m/s. Numerical optical flow/range and PX4 attitude; no GT or odometry feedback/scoring. No absolute position witness. Archived M19 first-contact speed predicates stayed 6/6 observable across all three bounds, three unavailable. Static 15/30/50 cm checkerboard views and RGB corner checks recorded; field marker recognition untested. [Versioned results and reproduction](docs/notes/evidence/m20_sensor_free_space_01/README.md).

使用者確認中心為理想位置，實際接觸斑在有效區內為幾何判準，保留歷史 scorer。非接觸來速更新為 0.50／0.80／1.20 m/s。四趟舊 ULog 的光流速度旁路重算完成，非純感測器閉環。新三組閉環尚未執行；現有 runner 依賴里程計且限速 0.95 m/s。水平保持候選半徑 10 cm，無獨立位置觀測時不可驗證。 [光流回放](.agents/runs/m20_noncontact_flow_review_01/flow.csv)。

M20 真機感測器限制：後續非接觸試驗的任務控制與評估均不讀真值、里程計或等價的融合位置／速度。已用六份舊 ULog 單獨回放向下測距，末兩秒相對靜止初值增加 6.00–9.89 mm。舊飛行本身使用里程計；新的感測器閉環與三維保持尚未驗證。 [回放](.agents/runs/m20_noncontact_height_01/range_only.csv)。

六趟最後兩秒，控制器看到的平均高度偏差為 −1.25 至 +1.21 mm，實際則高出 9.58–11.86 mm。離線用當趟 PX4 測距相對釋放時的變化估算高度，六例的絕對誤差 P95 均下降（12.33–15.67 → 4.12–8.96 mm）。保留此方法作非接觸保持階段候選，閉環保持效果待驗。 [六趟結果](.agents/runs/m20_noncontact_height_01/height.csv)。

M20 free-space brake test, 0.20 / 0.50 / 0.80 m/s. Six independent PX4 SITL flights finished, zero of six held the registered point within 10 mm for 2 s. Adaptive duration reached sustained low speed 68 and 128 ms earlier at the two faster speeds, and 188 ms later at low speed. At high speed final position P95 grew from 13.82 to 17.46 mm. Retain fixed duration for comparison. Next check the saved vertical estimate against actual height through the hold. [Results](.agents/runs/m20_fast_noncontact_brake_01/results.csv).

Noncontact brake candidate implemented in a private mission. Archived 334-tick baseline replay exact; candidate changes references by up to 6.856 mm. New localhost flow/range PX4 baseline refused before arming at 0.02 m, below the existing 0.08 m near-ground gate. One native launch; candidate comparison NOT_RUN. [Results](docs/notes/multidirectional_entry.md#m20-非接觸平移制動候選).

Noncontact sensor preflight on the saved four-second moving prefix. Front 112° HFOV and straight-down mono OpenVINS P95 errors were 50.14 and 34.54 mm versus 5.46 mm for saved PX4 flow/range. Same IMU and 73 pose times. Nominal pinhole optics and assumed mount, no hardware calibration. No new native flight or external-vision fusion. [Metrics](.agents/runs/m20_front_flow_preflight_01/metrics.json).

M20 recovery localization replay, one development flight. Using the exposure-time attitude reduced the final visible anchor’s vehicle-position error from 12.734 to 2.831 mm. Subsequent OpenVINS displacement still produced 11.207–12.318 mm position error over the last 2 s of recorded imagery. The private runner includes the endpoint patch. Its six-case replay matched all 22,080 saved command rows and passed the original end-window checks; out-of-support previews were rejected. Across the six flights the maximum PX4 relative travel error in the final 2 s was 5.36–7.02 mm relative to continuation adoption. Closed-loop outcome remains untested. [Results and reproduction](docs/notes/multidirectional_entry.md#m20-分離後的定位回放).

M19 saved-flight recovery review (zero physics). Nine archived outcomes retained. Six reached qualified contact, separation and stable recovery. From first contact to the end of the stable interval their sampled maximum height losses were 20.7–38.1 mm. The lowest saved height occurred 0.276–0.299 s after first touch in all six cases, before scored separation at 0.338–0.360 s. At the frame nearest scored separation, vertical velocity was upward at 0.116–0.136 m/s and horizontal speed was 0.724–0.841 m/s. Three of six had multiple contact episodes. No whole-run continuation pass. See [nine-case CSV](.agents/runs/m19_recovery_review_01/cases.csv) and [recovery curves](.agents/runs/m19_recovery_review_01/recovery.png). The contact load column sums solver-local normal forces at each instant; it is a simulation diagnostic. No native launches were consumed.
**Long goal:** continuous navigation → state-conditioned planning → qualified contact → separation → stable recovery

The [active milestone sequence](.agents/plans/plan_asm2_autonomous_handover_01.md#m19-至-m22-融入順序) starts with a three-way replay of the same last plate observation using a held relative pose, PX4 ego-motion, or OpenVINS ego-motion. M20 compares trajectory timing and schedules a paired noncontact SITL test once the VIO inputs pass replay checks. M21 reserves the confirmation and perception cases for the frozen candidate. M22 can prepare measured sensor and airframe inputs in parallel.

**Pre-contact vision proposal.** On the archived −45° / 0.35 m/s trajectory, an ideal 45° downward camera brings all four plate corners into 137/330 frames, versus 120/330 at the original 12°. Its last full view occurs 830 ms before contact versus 310 ms. This geometric comparison keeps the camera centre fixed. Detection with alternate optics is untested. Proposed next experiment compares PX4 and OpenVINS propagation of the same last plate observation, followed by visibility-aware yaw and braking candidate assessment. See [paper evidence, experiment and suggested implementation](docs/notes/multidirectional_entry.md#碰前視覺與-m19-的下一個候選).

**Current state:** The approved M19–M22 programme now has a generated entry matrix, an analytic yaw schedule and a continuous acceleration predecessor. Nine current-PX4-estimator development flights completed across −45/0/+45 degrees and nominated speeds 0.20/0.35/0.50 m/s. Qualified contact, separation and stable recovery passed in 6/9. Three failures remain at entry tracking reserve, terminal physical reserve and requested-rate headroom. Whole-run continuation remains incomplete. M20 is partial, confirmation/perception evaluation is NOT_RUN, and the domain is unqualified. M22 input and hardware preparation requirements are recorded in DESIGN. There are no active jobs.

**M19 OpenVINS sidecar (2026-12-10).** The −45° / 0.35 m/s run supplies 330 synchronized virtual front-camera images and 4,280 original HIL IMU windows. Pinned OpenVINS emits 278 poses with 231 accepted visual updates. Against the saved PX4 flow/range/IMU estimator, position P95 is 53.76 versus 5.46 mm during entry and 9.50 versus 19.44 mm in the last 2 s. A byte-matched extra 1.352 s of support yields 56.11 mm entry P95 and identical first pose/update times. Ideal labeled plate corners give valid metric PnP in 120 frames. The final direct plate measurement precedes first contact by 310 ms. The nearest contact frame has 2.36 mm plate-center error when coasting the last plate location with VIO. The camera and HIL timing, transport and modeled plate geometry pass. Continuous position aiding remains unqualified and both noncontact SITL cases are NOT_RUN, with native budget 9/27. Next preflight needs image-update support and measurement uncertainty for staged aiding plus the relative plate age during loss of visibility. 148 sensor/replay tests pass. See the [reproduction and findings](docs/notes/multidirectional_entry.md#m19-openvins-and-relative-plate-replay) and [raw artifacts](.agents/runs/m19_vision_replay_01/).

**M19 continuation diagnosis (2026-12-10).** All six contact/recovery passes adopted the 4 cm successor and satisfied the estimate-side 2 s dwell. Their estimate-to-actual position difference was 12.04–24.41 mm at aligned sample times in the final 2 s. Five stayed outside the real 10 mm goal tolerance at every saved post-motion sample. The sixth had a longest sampled span of 0.372 s inside tolerance. All six reference-expiry stops were reproduced 4 ms before the reference end when the controller requested 20 ms of preview. A private patch supplies 20 ms of screened constant-tail preview and ends assessment at the original deadline. Both replays exactly matched 22,080 saved commands, and the patch computed all six formerly refused ticks under the original gates. Continuation query/adoption took 8.72–11.41 ms and 17 focused tests passed. Simulation of the patch remains NOT_RUN and the six physical holds retain their INCOMPLETE status. See the [diagnosis and reproduction](docs/notes/multidirectional_entry.md#continuation-endpoint-and-observed-hold-error) and [private patch](.agents/runs/m19_continuation_endpoint_01/continuation_endpoint.patch).

**M19/M20 evidence (2026-12-09):** [Development report](docs/notes/multidirectional_entry.md), `.agents/runs/m19_multidirection_01/native_results.json` and `native_approaches.png`. The original fixed-X approach had 45-degree seams for oblique starts. The private C5 lead-in and C3 yaw references pass nine nominal geometry/actuator screens and fly the entry continuously. All measured entry roll/pitch values lie within ±5 degrees. The 6/9 successful contact cases have total active contact time 1.1–12.9 ms. Development timings are still fixed-family choices, so online joint timing selection and physically completed rejection exits remain pending. Native allocation consumed 9/27. Focused 163, full Non-RL 784, simulator/M3 64 tests plus four subtests passed. The first hardware milestone remains qualified first contact with separately reviewed post-contact handling.

**O18 evidence (2026-12-09):** [Report](docs/notes/o18_live_estimator_native.md) and `.agents/runs/o18_live_estimator_native_01/`. Raw ODOMETRY audit passed for all 2,695 command rows, one source identity and sample ages 4–16 ms. Native query passed at 29.514 ms, actual terminal adoption at 19.224 s had 2.475 mm COM residual. First contact 20.3610 s, separation 20.6961 s, stable interval 21.4145–22.4145 s. The final two seconds of actual sampled goal error were 21.483–23.668 mm. One launch consumed, 268,040 complete intervals, PX4 exited, sources unchanged. Focused tests 72, Non-RL 782, M3 58 plus four subtests passed. Full-state pairing and independent-start robustness remain UNKNOWN.

**O17 update (2026-12-08):** One native O16 validation passed the terminal query at 26.77 ms and adopted at 19.204 s. The native envelope stopped it before first contact at 20.4854 s, when speed reached 0.9500547 m/s against 0.95 m/s. COM residual at adoption was 58.964 mm versus 43.637 mm in O11 and 2.936 mm in O5. Canonical clearance passed through the stop. Other Q terms were blocked, and continuation and hold were unreached. Keep the integration evidence and park the feedback candidate for this saved-estimator profile. Live-estimator performance remains unknown. See [O17 result](docs/notes/o17_free_flight_native.md).

**O16 update (2026-12-08):** Saved-input replay qualifies the isolated runner wiring and its 60 ms feedback taper through the original terminal adoption gates. O11 default-off commands match all 1,056 saved rows exactly. With feedback, the O5 fixture passes terminal and continuation adoption and reaches the recorded estimate-based hold. The paired O11 fresh queries pass at 27.86 ms off and 26.49 ms on. An earlier on query failed at 35.28 ms against the same 30 ms limit. O16 has zero native launches and physical drift improvement remains unknown. See [O16 replay](docs/notes/o16_free_flight_runner_replay.md).

This is the self-contained handoff for the Non-RL component. It records what is actually evidenced, what remains incomplete, and how to inspect the evidence. It does not grant deployment, hardware, shared-authority or additional experiment permission.

## 1. Authority and documents

The current repository documents own requirements and status:

- [SPEC](.agents/docs/SPEC.md) owns contact semantics, N1 acceptance and gates.
- [DESIGN](.agents/docs/DESIGN.md) owns component boundaries, state/reference/authority flow and optional controller paths.
- [ROADMAP](.agents/docs/ROADMAP.md) owns milestone summaries and dependencies.
- The unique active plan is [plan_asm2_autonomous_handover_01.md](.agents/plans/plan_asm2_autonomous_handover_01.md); its §0 is the only current progress and budget ledger.
- This file is the ChatGPT export required by `components/rm27_non_rl/AGENTS.md`; it is derived from the plan and evidence, not a second plan.

The attached documents were treated as research inputs and checked against the repository:

- `rm27_docs_control_guide_v3.zip`, SHA-256 `41b1f5be920cee36afac558020025a88c6c31149dddeaad041d0072db38c8435`. Its `docs/control/README.md` is the bundle entry point and `FLIGHT_CONTACT_RECOVERY_GUIDE.md` is the main guide. Plan A/B/C files are historical reference snapshots.
- `RM27_FLIGHT_CONTACT_RECOVERY_GUIDE_v3.md`, SHA-256 `135ab136ab5a43e8c4d3670d480cc90fafc88aa1296ae0699873b22622a0660a`.
- `NON_RL_WORK_PLAN.md`, SHA-256 `63d50428ff9d421b70c701400d5e73f4ae9c1f2e4f00d9efe39252df34166759`.

Those attachments do not override the current SPEC, DESIGN, or the active plan. No RL result was copied into Non-RL. The BC exchange at `components/rm27_non_rl/.agents/runs/rl-bc2048-exchange-20261130/evidence/README.md` remains separate development evidence: BC contact 6/7, recovery 0/7.

## 2. Overall status

The first implementation checkpoint from the accepted evaluation-correction review is now complete: **NR-0 evaluation contract audit PASS**. It exercises the existing adapter and semantic contract checks across six declared cases, with 11 focused tests and 285 semantic subtests passing. This is contract-level evidence only; it does not change the scorer, control law, authority, native budget or hardware status.

The Non-RL line now has a new private native retry that completed qualified contact, separation, one-second recovery, a 4 cm continuation and a two-second hold. The full M1–M5 objective is **not formally complete**. The remaining gaps are real:

- no shared or hardware contact authority;
- no qualified real-aircraft contact, separation or recovery;
- N1-B complete-query/independent-start acceptance is still incomplete;
- visual reacquisition and calibrated real sensing are not implemented;
- O5 is a separately registered retry, not an exact-state causal pair; the native trace finished before the registered endpoint where the support lead would be materially capped.
- O6 confirms the O3/O4 branch arithmetic and finds O5's final native sample still 1.0 s before its endpoint, while the raw projected support lead is only 20 ms. The candidate therefore did not materially affect the O5 trace.
- O7's zero-physics prefix smoke passed for both snapshots, but its two native trials are `FAIL_NATIVE_PAIR_NOT_ISOLATED`: baseline stopped at `16.023999999975995 s` with `LIVE_QUERY_SOURCE_OR_EPOCH_CHANGED`; endpoint-cap stopped at `19.143999999968724 s` with `PRIVATE_LIVE_TERMINAL_QUERY_REFUSED` because `recovery_scene=false` and `whole_private_query_deadline=false` (`31.0796 ms`). The private runner fix used only the candidate snapshot and cannot restore causal pairing.
- O10's six fresh zero-physics registrations used the same O7 prefix and preserved gates. `pplus85mm` passed physical/family, tracking, scene, inverse, recovery and 30 ms gates in both queries (peak `0.806930 m/s`; wall `28.198/26.821 ms`). `pplus10mm` passed the physical speed reserve but failed the deadline at `33.992/32.582 ms`; negative offsets and `+8 mm` remain negative evidence. This is a software qualification only; no native launch or authority admission occurred.
- O11's saved native identity is scene `637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`, PX4 binary `6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c`, profile `flow_no_mag`, 202,471 native steps, status `FAIL`/`WRONG_SURFACE_CONTACT`. Its offline diagnosis used zero physics/native/scorer/hardware operations: first COM residual >5 mm at `17.7600 s`, terminal-adoption COM residual `43.637 mm`, and first collision at `20.2471 s` was the wrong aircraft/surface while the intended pad remained `60.525 mm` from the target plane. This is negative branch evidence, not a causal rejection of the O10 offset.

Lease-03's continuation FAIL remains unchanged. The historical complete private task PASS, O5 private PASS, lease-03 FAIL and real ULog visualization are separate evidence identities.

## 3. Milestone audit

| Milestone | Current verdict | Evidence and exact boundary |
|---|---|---|
| **M1 — controlled contact/recovery witness** | **PASS, scoped** | `state_path/m1_left_contact_recovery_01/`: two runs with qualified contact, separation, one-second hold, 4 cm continuation and 2 s hold; same exposed start and seed, so not independent robustness evidence. Private runner only; not normal navigation, PX4 deployment or canonical authority. |
| **M2 — state-conditioned planning/applicability** | **PASS, scoped research close** | `state_path/m2_state_conditioned_entry_01/` and its follow-up led to a reproducible local candidate in one narrow entry case. Different entries, deadline rejections and safe exits remain in the denominator. M2 does not establish broad entry coverage, N1-B acceptance or full mission completion. |
| **M3 — event-aware recovery research** | **PASS, scoped research** | `state_path/m3_event_recovery_01/` exercised two saved event cases with the direct tracker path and preserved impact data. It reduced a local event/recovery failure under the registered synthetic setup; callback p95 was about 34.7 ms, so this is not a hard-real-time guarantee. |
| **M4 — acquired-state/PX4-chain integration** | **PARTIAL** | `fixed_target_m4_live_prefix_launch/` demonstrated a private live prefix, state/reference handoff and actual adoption under the PX4-in-the-loop simulator. `imu_window_01/` checked a private sub-step IMU generation path. These do not qualify the complete contact action, hardware, lower-loop equivalence or formal contact authority. |
| **M5 — canonical evaluation and lease handoff** | **PRIVATE PASS / FORMAL BLOCKED** | O5 (`contact_m5_native_lease_04`) has a complete private native stream, receiver-owned estimated snapshot/phase witness and lossless frame mapping; contact, separation, stable recovery, continuation and two-second hold pass. Lease-03 remains an explicitly retained continuation FAIL. O5 is not an exact-state causal pair and remains `CONTACT_RECOVERY_SIMULATION_ONLY`, `truth_for_control=false`, `formal_authority=false`. |
| **O6 — endpoint-support causal/branch audit** | **PASS / diagnostic-only** | `docs/notes/o6_causal_branch_audit.py` checks O3/O4 branch semantics, O5 endpoint timing, shared native identities and retry divergence with 0 physics/native/scorer/hardware operations. O5 remains a private complete-action PASS, but endpoint-cap causality is `NOT_ISOLATED`; a new registration is required for any follow-up native test. |
| **O7 — exact-state pair** | **FAIL / pair not isolated** | Both branches passed 0-physics preflight and recorded-estimator prefix smoke. Baseline native stopped at the release-to-first-row source transition; endpoint-cap reached the full query but failed existing `recovery_scene` and 30 ms gates. Each branch consumed its one registered launch; no contact or recovery verdict was reached. See `docs/notes/o7_exact_state_pair.md` and the ignored O7 run. |
| **O8 — split-worker query qualification** | **TIMING PASS / PHYSICAL FAIL** | Four zero-physics queries from the saved O7 prefix used serial parent/terminal checks plus one independent recovery worker. Wall times were 27.260–28.041 ms and all preserved scene/recovery/deadline gates passed. Every query failed unchanged `SPEED_TILT_VERTICAL_FORCE` because peak reference speed was 0.841417 m/s versus the 0.8075 m/s reserve. No native or authority claim. See [`docs/notes/o8_query_qualification.md`](docs/notes/o8_query_qualification.md) and `o8_query_qualification_01/split_fixed_prefix_v4/`. |
| **O9 — terminal speed qualification** | **NO-GO / terminal-only branch** | Five fresh zero-physics registrations (ten queries) varied terminal duration, normal acceleration and the endpoint profile on the same O7 prefix. All queries stayed within 30 ms, but none passed every preserved gate: peak speed remained 0.837818–0.894716 m/s versus the 0.8075 m/s reserve; lower acceleration also caused early predicted contact/rate failure. No native or authority claim. See [`docs/notes/o9_terminal_speed_qualification.md`](docs/notes/o9_terminal_speed_qualification.md). |
| **O10 — joint parent/terminal speed qualification** | **SOFTWARE QUALIFIED / NATIVE NOT RUN** | Six fresh zero-physics registrations (12 queries) varied one parent/entry braking offset while retaining the O7 terminal profile. `+8.5 mm` passed every preserved physical, scene, recovery and 30 ms gate twice (`0.806930 m/s`, `28.198/26.821 ms`); `+8 mm` missed the reserve and `+10 mm` missed the deadline. No contact, recovery or authority claim. See [`docs/notes/o10_parent_speed_qualification.md`](docs/notes/o10_parent_speed_qualification.md). |
| **O11 — native alignment diagnosis** | **NATIVE FAIL / OFFLINE DIAGNOSTIC PASS** | The separately registered `+8.5 mm` branch stopped at `20.2471 s` on `WRONG_SURFACE_CONTACT`; earliest saved COM residual >5 mm was `17.7600 s`, and terminal adoption already had `43.637 mm` COM / `22.192 mm` pad-plane residual. The intended pad was `60.525 mm` from the target plane at the nearest first-contact frame. O11 is not an exact-state pair with O5 or lease-03; no offset causality or global physical impossibility claim. See [`docs/notes/o11_native_alignment_diagnosis.md`](docs/notes/o11_native_alignment_diagnosis.md). |
| **O12 — saved-data consolidation/preflight** | **PASS / DIAGNOSTIC-ONLY; ROADMAP MODIFY** | [`docs/notes/o12_non_rl_consolidation.md`](docs/notes/o12_non_rl_consolidation.md) reconciles O5, `contact_hold_integral_01`, adapter-02, lease-03 and O11 identities, classifies O1–O11 artifacts, and compares saved tracking versus estimator error. Receipt records zero physics/native/solver/scorer/hardware operations. It does not alter gates, scorer, controller or authority. |
| **O13 — isolated free-flight tracking candidate** | **ZERO-PHYSICS PASS / NATIVE PENDING** | [`docs/notes/o13_free_flight_tracking_replay.md`](docs/notes/o13_free_flight_tracking_replay.md) compares 796 O11/O5 command-side ticks, replays O11 and the O7 endpoint-cap estimator/reference prefixes through default-off and opt-in trackers, and preserves the O7 baseline missing-field block. Candidate rate/motor bounds and command timing pass in software; actual truth residual improvement remains UNKNOWN until one fresh native registration. |
| **O14 — fresh native validation** | **HARNESS DEFECT / NATIVE NOT RUN** | Fresh registration and zero-physics preflight passed. The one launch attempt stopped before PX4 creation on registered CPU affinity `[4,6]` versus host `[0..15]`. No contact, recovery, residual or Q-phase outcome exists, and no retry was made. |
| **O15 — affinity-pinned native validation** | **HARNESS DEFECT / NATIVE STOPPED** | Fresh registration and preflight passed. One `taskset -c 4,6` native launch reached `16.024 s` and stopped on private runner `KeyError: 'start_s'` before 17 s. Contact, recovery, residual and Q-phase results are unavailable. |

No row above means hardware qualification or shared deployment authority.

## 4. Best complete private action

The current best complete private task witness is:

`components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_hold_integral_01/`

Recorded result:

- qualified contact: 20.4008 s;
- separation: 20.7534 s;
- stable recovery: 21.4526–22.4526 s;
- continuation adopted at 22.844 s;
- 4 cm motion: 23.868–25.868 s;
- two-second hold: PASS;
- final endpoint error: 5.646 mm;
- summary: private full-task PASS, source/process unchanged, no reset.

This is an exposed development-family result using synthetic sensing and the private native scorer. It is not a held-out result, hardware flight, canonical shared-authority result, or proof of general robustness.

## 5. Latest native lease evidence

The retained lease-03 comparison run is:

`components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_03/`

It used one 0-physics preflight and exactly one native `path_inverse` launch. The native source was frozen for the run; the prior retry-02 directory was not overwritten.

### 5.0 O5 latest native retry: completed endpoint-support candidate

The newest isolated run is:

`components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_04/`

It used a fresh registration, 0-physics preflight and exactly one native `path_inverse` launch. Only the private copied `state_path.py` candidate changed: after the continuation completion latch, finite support lead is capped at the reference endpoint; incomplete and post-end paths remain fail-closed. A counterfactual probe without a continuation object is treated as incomplete. Lease-03 was not modified.

Measured outcome from `path_inverse/summary.json`:

- qualified first contact: **20.3262 s**; normal speed **0.07383 m/s**, tangential speed **0.11402 m/s**, attitude error **1.4019°**, surface-normal error **1.3430°**;
- last contact: **20.3304 s**;
- separation: **20.6728 s**;
- stable recovery: **21.3621–22.3621 s**, PASS;
- continuation adopted at **22.7640 s**, 4 cm motion ended at **23.7880 s**;
- two-second hold through **25.7880 s**, endpoint error **6.7376 mm** against the **10 mm** tolerance;
- summary: PASS, 257,880 physics steps, source unchanged, process exited, no reset.

The native interval stream is complete (`257880/257880`), frame `RM27_NWU_FLU`, clock `MUJOCO_NATIVE_LOCKSTEP`, all 3,522 aircraft and 7,273 registered geometries, SHA-256 `a41d0198d41713dd3b2c25c676a16cc0e1407d0ce685595214a72aa2c6b82345`. The receiver witness has an admitted estimated snapshot and `REQUEST → ACCEPT → ACK → COMMIT → DISPATCH ×4 → CLOSE`; its audit passes. The adapter record is `path_inverse/canonical_evaluation.json`; schema validation passes and `Q_contact`, `Q_clearance`, `Q_separation`, `Q_stable`, `Q_complete` all map PASS. Adapter `Q_complete` is the four-term contact/recovery aggregate; continuation and its two-second hold remain separately reported above.

O5 is private simulation only: `CONTACT_RECOVERY_SIMULATION_ONLY`, `truth_for_control=false`, `formal_authority=false`, no hardware authority and no RL coupling. It is not an exact-state pair with lease-03: the first released commands already differ, and O5 finished at `25.7880 s` before the registered reference endpoint `26.7880 s`. Therefore O5 is compatible with the candidate but does not isolate a native boundary-cap effect. Direct endpoint branch evidence remains O3/O4. The receipt is `state_path/contact_m5_native_lease_04/receipt.json`.

### 5.0.1 O6 causal/branch audit

The reproducible audit is [`docs/notes/o6_causal_branch_audit.py`](docs/notes/o6_causal_branch_audit.py), with interpretation in [`docs/notes/o6_causal_branch_audit.md`](docs/notes/o6_causal_branch_audit.md). It reads the saved O3 fixture, O4 replay, lease-03/04 summaries, receiver snapshots, phase histories, registrations and budgets. It performs no physics, native launch, scorer call, solver, hardware operation or Ground Truth control.

All checks passed. O3 reproduces the projected `TERMINAL_REFERENCE_SUPPORT_EXPIRED` guard, keeps incomplete continuation fail-closed and caps only a completed finite tail. O4 confirms zero first-command difference between default-off and opt-in runtime paths, accepts the endpoint command and rejects the post-end command. Lease-03 and lease-04 share the registered scene, binary, profile, frame/clock and geometry identity, but differ in first released command hash, receiver snapshot/source identity and state time, so they are not an exact-state causal pair.

For O5, the completion latch is true at the saved hold end `25.78799999995324 s`; the registered endpoint is `26.78799999995324 s`, leaving `1.0 s` of support. The raw projected lead is `20 ms`, so the endpoint cap is inactive at the final native sample. O6 decision: **KEEP** O5 as private complete-action evidence, **PRESERVE** lease-03 FAIL and O3/O4 branch evidence, **NO-GO** promotion of the endpoint-cap candidate into shared/default behavior. Any further native trial requires a new registration, source snapshot and budget.

Audit receipt: `components/rm27_non_rl/.agents/runs/o6_causal_branch_audit_01/audit.json` (`PASS_AUDIT`, 0 physics/native/scorer/hardware operations).

### 5.0.2 O7 exact-state pair: failed isolation

O7 registration and final audit are under
`components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01/`. The common
recorded PX4 ODOMETRY/issued-control prefix is cutoff at
`25.78799999995324 s` with 6,439 command rows, 2,442 frame rows and 6,448 IMU
rows; combined SHA-256 is
`2044590f736f384a125e479a9ccd89781c5f71ee1a479e82258449bbfe65c05e`. Both
branch preflights and the two-snapshot prefix smoke passed with zero physics and
native launches; `truth_for_control=false`, source kind `estimator`, and
authority false.

Each branch then consumed its one registered native launch serially on CPUs 4
and 6. The baseline stopped at `16.023999999975995 s` after 160,240 physics
steps with `LIVE_QUERY_SOURCE_OR_EPOCH_CHANGED`: release was at `16.020 s`,
before the first recorded estimator row at `16.024 s`, so the original hook
used a live source then switched identity. It had no contact. A private
candidate-only runner adjustment handled this source-stamp-safe row gap. The
endpoint-cap branch then reached its entry screen and full query at
`19.143999999968724 s`, but the query was rejected: `recovery_scene=false`,
`whole_private_query_deadline=false`, kernel `31.07962617650628 ms` and
validation `31.569631304591894 ms`. No contact, separation, stable recovery,
continuation or hold was reached.

The final `audit.json` status is `FAIL_NATIVE_PAIR_NOT_ISOLATED`. The baseline
and candidate outputs are therefore not a causal pair; the candidate-only
runner adjustment also means the two native source snapshots are not identical
after the baseline stopped. This trial does not support or reject the endpoint
cap. The exact runner adjustment is recorded in `prefix_runner_patch.json` and
is not installed in shared/default runtime. O7's two native budgets are
exhausted; any retry needs a new registration and budget.

### 5.0.3 O8 split-worker query qualification: timing pass, physical rejection

The O8 research note is [`docs/notes/o8_query_qualification.md`](docs/notes/o8_query_qualification.md).
The saved run is
`components/rm27_non_rl/.agents/runs/o8_query_qualification_01/split_fixed_prefix_v4/`;
its final query output is `fixed_target_shadow/query_results.json` and its
registration is `registration.json`. It reuses the O7 endpoint-cap recorded
PX4 estimator/issued-control prefix and does not relaunch physics or PX4.

The split implementation keeps parent/terminal scene checks serial on their
shared mutable scratch model and checks recovery clearance on an independent
scratch model in a second bounded worker. The four registered queries completed
with `COMPLETED_DIAGNOSTIC`, C3/C4/C5 counts 4/4/4, zero physics/native/solver
operations, `sources_unchanged=true`, `inputs_unchanged=true`, no commands and
`authority_granted=false`. Their wall times were **27.651, 28.041, 27.260 and
27.263 ms**, so every `whole_private_query_deadline` gate passed. Parent scene,
candidate scene, recovery scene, tracking, inverse rate/motor, first command,
recovery envelope and scheduled separation all passed.

Every query was still rejected by the unchanged `physical_and_family` gate with
dense failure `SPEED_TILT_VERTICAL_FORCE`: peak reference speed was **0.841417
m/s**, above the preserved `0.85 × 0.95 = 0.8075 m/s` planning reserve. The
recovery diagnostics were otherwise positive (36.207 mm box margin, 376.886 mm
scheduled separation, 39.805 mm altitude loss, 3.346 rad/s peak rate), and
finite edge/alignment/contact-point and motor checks passed. This is a terminal
physical-envelope rejection, not evidence of a race, contact failure or
recovery failure. O8 has no contact, separation, stable hold, continuation or
two-second hold result.

Two setup failures are retained in `fixed_target_shadow_missing_continuation/`
and `fixed_target_shadow_c5_receipt_none/`. The first lacked the byte-identical
O7 continuation fixture; the second exposed that the complete recovery wrapper
has no C5 construction receipt. The isolated verifier fix checks the retained
terminal predecessor outside the timed query. No shared controller, scorer,
geometry, threshold, deadline or authority code changed. The split-worker
candidate is kept as a private timing study and is **not** promoted to default
runtime or native registration. The next research step is a fresh, small
zero-physics terminal-planner candidate that can pass the existing speed reserve
before any new native proposal.

### 5.0.4 O9 terminal-only screen: no safe terminal shortcut

O9 is recorded in [`docs/notes/o9_terminal_speed_qualification.md`](docs/notes/o9_terminal_speed_qualification.md)
and under
`components/rm27_non_rl/.agents/runs/o9_terminal_speed_qualification_01/`.
It used five fresh private registrations and two queries per case on the exact
same O7 saved prefix. The cases were `a15_t112`, `a15_t120`, `a05_t115`,
`a10_t115` and `a15_base_t115`; they varied only terminal duration, terminal
normal acceleration or the existing endpoint profile. The aggregate used ten
C3 constructions, ten C4 constructions and ten C5 constructions across the
five cases, with zero physics/native/solver operations.

Every case completed with unchanged source/input hashes, authority false and no
dispatch. Query wall times were 26.005–29.093 ms. The 1.12/1.20 s cases at
1.5 m/s² peaked at 0.841512/0.844830 m/s; 0.5/1.0 m/s² at 1.15 s peaked at
0.837818/0.844097 m/s but caused early predicted contact or inverse-rate
rejection; restoring the base depth/speed/slope profile peaked at 0.894716 m/s.
All exceeded the unchanged 0.8075 m/s planning reserve or hit another preserved
gate, so no case passed the full gate set. The split worker itself remained
within the deadline.

O9 rules out the terminal-only shortcut for this state. It does not prove that
the task is physically impossible: the evidence points to the parent/entry
forward velocity and terminal state needing joint state-conditioned planning.
No candidate is promoted to shared/default runtime and no native registration
is justified. A future trial must first pass a fresh zero-physics joint
parent/terminal screen with the original physical, scene, recovery and deadline
gates.

### 5.0.5 O10 joint parent/terminal speed qualification

The O10 note is [`docs/notes/o10_parent_speed_qualification.md`](docs/notes/o10_parent_speed_qualification.md) and the ignored run root is
`components/rm27_non_rl/.agents/runs/o10_parent_speed_qualification_01/`.
It uses six fresh registrations (`p10mm`, `p20mm`, `p40mm`, `pplus8mm`,
`pplus85mm`, `pplus10mm`) and two queries per registration on the exact O7
recorded estimator/issued-command prefix. The aggregate is 12 queries and 12
C3/C4/C5 constructions, with zero physics, native launches and nonlinear
solver calls. Source and input identities are unchanged; no command is
released and formal authority remains false.

The negative offsets increased peak speed to `0.916723`, `0.980422` and
`1.110882 m/s`. `+8 mm` reduced it to `0.809662 m/s` but remained above the
unchanged `0.8075 m/s` reserve. The `+8.5 mm` candidate passed every preserved
gate in both queries: peak speed `0.806930 m/s`, query wall `28.198/26.821 ms`,
entry/parent support, tracking, parent/candidate/recovery scene, inverse rate
and motors, first-command continuity, recovery envelope and scheduled
separation. `+10 mm` reduced speed to `0.798842 m/s` but took `33.992/32.582 ms`
and failed the preserved 30 ms deadline.

O10 therefore keeps only `pplus85mm` for a separately registered native
proposal. It does not install a shared/default offset and does not establish
contact, separation, stable recovery, continuation, a complete task or a
universal offset. The run harness's `planner_overrides.knot_position_offsets`
path is private to the copied snapshots. Before a native launch, the new
registration must preflight the release-to-first-recorded-row gap, source and
epoch identity, command history, query timing and recovery-scene gate; O7/O8
budgets are not reused.

### 5.0.6 O11 native alignment diagnosis

The O11 note is [`docs/notes/o11_native_alignment_diagnosis.md`](docs/notes/o11_native_alignment_diagnosis.md),
the offline script is [`docs/notes/o11_native_alignment_diagnosis.py`](docs/notes/o11_native_alignment_diagnosis.py),
and the derived run is
`components/rm27_non_rl/.agents/runs/o11_alignment_diagnosis_01/`.
The script reads the saved O11, O5 and lease-03 streams and writes aligned
CSV timelines, JSON summaries, a plot and a receipt. It performs zero physics,
native, solver, scorer or hardware operations.

O11's saved identity is scene SHA
`637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`, PX4
binary SHA
`6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c`,
profile `flow_no_mag`, 202,471 native steps, and status `FAIL` with
`WRONG_SURFACE_CONTACT`. The first COM residual above the 5 mm diagnostic
marker is at `17.7600 s`; the first pad-plane residual marker is at
`18.2840 s`. At terminal adoption (`19.2040 s`), actual/reference COM
residual is `43.637 mm` and pad-plane residual is `22.192 mm`, while attitude
residual is `0.573°`.

At the nearest saved frame to first contact (`20.2440 s`, 3.1 ms before the
event), the intended pad is still `60.525 mm` from the target plane while its
reference is `10.047 mm` away. The actual COM residual is `57.852 mm` and
attitude residual `0.581°`. The event at `20.2471 s` is
`collision_proxy_00_151 → rmuc2027_surface_35075`, rejected for wrong aircraft
geometry, wrong surface, outside region, plane error, surface-normal and
tangent-speed reasons; normal/tangent speed is `0.1655/0.3969 m/s`.

The nearest O5 and lease-03 first-contact frames have COM residual
`4.662/4.050 mm` and pad-plane residual `1.660/2.258 mm`; O5 retains its
complete private action and lease-03 retains its continuation support FAIL.
These are not exact-state pairs with O11. The diagnosis therefore identifies
an executed-branch position/pad alignment or handoff/tracking divergence, but
does not attribute causality to the `+8.5 mm` offset, actuator saturation,
estimator freshness or any single gain. It also does not show physical
impossibility.

Decision: keep O11 as negative native evidence, keep O5 and lease-03 under
their original identities, and do not promote the O10 offset or change any
gate. Before any future native proposal, run a zero-physics source/epoch,
release-to-first-recorded-row and terminal-adoption alignment preflight. The
O7/O8/O11 native allocations are exhausted and cannot be reused.

### 5.0.7 O12 saved-data consolidation and preflight

The read-only O12 report is
[`docs/notes/o12_non_rl_consolidation.md`](docs/notes/o12_non_rl_consolidation.md)
and its diagnostic is
[`docs/notes/o12_consolidation_preflight.py`](docs/notes/o12_consolidation_preflight.py).
The receipt is
`components/rm27_non_rl/.agents/runs/o12_consolidation_01/receipt.json` with
`PASS_OFFLINE_CONSOLIDATION_PREFLIGHT`, zero physics/native/solver/scorer/
hardware operations, `truth_for_control=false` and `formal_authority=false`.

The exact profile matrix resolves the baseline naming ambiguity: O5
(`state_path/contact_m5_native_lease_04/`) is the current scoped
receiver-owned complete-action comparison; `contact_hold_integral_01/` remains
the best legacy numeric endpoint witness; adapter-02 is complete lossless
interval/adapter evidence; lease-03 remains a receiver-owned contact/recovery
run with `TERMINAL_REFERENCE_SUPPORT_EXPIRED`; O11 remains a native
`WRONG_SURFACE_CONTACT` negative branch. All use the saved scene/PX4/profile
identity in the report, and none is hardware or shared authority.

O12 also classifies the accumulated O1–O11 material: runtime modules are
`KEEP`; O2–O10 notes/runs are `FREEZE`; the O11 diagnostic script is `KEEP`
while its note/run are `FREEZE`; already archived Candidate-F snapshots are
`ARCHIVE_CANDIDATE`; no evidence was deleted or relabeled. O1's label remains
`UNKNOWN`.

For the saved O11/O5/lease-03 comparison, all release-to-first-frame gaps are
about 4 ms and source ID/epochs agree, but O11 starts from source row
`16.016 s`, sequence `16933`, versus `16.008 s`, sequence `16930` for O5 and
lease-03. O11 COM tracking residual grows `2.958 → 9.158 → 38.146 →
43.637 mm` at `17.0/18.0/19.0/19.204 s`; estimator error stays in the same
few-millimetre range as both comparisons. This supports a free-flight
reference/tracking or state-to-terminal-handoff divergence, while the
non-paired data cannot isolate reference construction, freshness/timing,
actuator response or a single gain.

O12 decision: **MODIFY** the roadmap toward closed-loop free-flight
tracking/estimation and independent-start alignment before local offset/timing
tuning or another native proposal. Existing gates, scorer profiles, O5,
lease-03 and O11 identities remain unchanged.

### 5.0.8 O13 isolated free-flight tracking candidate

The O13 note and read-only replay are
[`docs/notes/o13_free_flight_tracking_replay.md`](docs/notes/o13_free_flight_tracking_replay.md)
and [`docs/notes/o13_free_flight_tracking_replay.py`](docs/notes/o13_free_flight_tracking_replay.py).
The receipt is
`components/rm27_non_rl/.agents/runs/o13_free_flight_tracking_01/receipt.json`.

Across 796 matching O11/O5 command-side rows from `16.024–19.204 s`, reference
differences were at most `0.171 mm` position, `0.135 mm/s` velocity,
`0.301 mm/s²` acceleration and `1.023 mm/s³` jerk. Issued body-rate and
collective differences were at most `5.62e-5 rad/s` and `0.161 mN`; source id
and epoch agree. This is **CONFIRMED** evidence against a materially steeper
O11 reference as the direct explanation. The exact actuator/estimator/timing
cause remains **UNKNOWN** because these are not a causal pair.

The tracked code adds an opt-in `free_flight_tracking_feedback` setting to
`rm27_non_rl/asm2_contact_control.py` and passes its bounded horizontal
acceleration bias through `asm2_integrated.py`. Configuration is absent by
default; the existing force, motor, attitude/rate and timing gates remain in
place. The candidate uses estimator/reference rows only and rejects source
clock gaps or reversed time.

The O11 replay used 796 rows (552 in `17–19.204 s`) and the O7 endpoint-cap
prefix used 780 rows (536 through `19.140 s`). Maximum bias was `0.03661` and
`0.03637 m/s²`; minimum rate margin was `5.553 rad/s`, minimum motor reserve
`0.7503 N`, and clipping was zero. Maximum candidate tracker tick wall time
was `1.14 ms`. The O7 baseline branch has zero saved estimator/reference
command rows and remains explicitly `BLOCKED_MISSING_COMMAND_SIDE_ESTIMATOR_FIELDS`.

After the O14 handoff hardening, `py_compile` and `git diff --check` pass and
the full Non-RL suite is **782 passed / 2 existing warnings**.

These are **ZERO-PHYSICS / diagnostic-only** results:
`physics_steps=0`, `native_launches=0`, `solver_calls=0`, `scorer_calls=0`,
`hardware_operations=0`, `truth_for_control=false`, `formal_authority=false`.
The historical O11 `43.637 mm` actual residual is unchanged; the candidate is
**isolated and ready for one fresh native validation**, but is not a native
GO and is not promoted to shared/default behavior.

### 5.0.9 O14 fresh native registration and harness stop

O14 registration and preflight are retained under
`components/rm27_non_rl/.agents/runs/o14_free_flight_native_01/`. The fresh
source snapshot records the O11 scene SHA
`637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`, PX4
binary SHA
`6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c`,
`flow_no_mag`, `rm27.contact_outcome.v1`, unchanged gates, and the O10
`+8.5 mm` parent branch. The only candidate setting is
`free_flight_tracking_feedback={gain_per_s3:8.0, limit_m_s2:0.12, max_gap_s:0.10}`.

**CONFIRMED:** zero-physics preflight passed. **CONFIRMED:** the single launch
attempt stopped before creating a PX4 process because the registration required
CPU affinity `[4,6]`, while this host exposed `[0..15]`. The saved
`launch_record.json` marks `HARNESS_DEFECT`, `native_launches=0`,
`physics_steps=0`, `truth_for_control=false`, and `formal_authority=false`.
No residual/contact/Q-phase result exists. Q_contact, Q_clearance,
Q_separation, Q_stable, Q_complete, continuation and two-second hold are
**NOT_RUN / UNKNOWN**, not failures of the controller. The stop rule forbids a
retry in this registration.

### 5.1 Lease-03 retained failure

### 5.1.1 Run identity

- aircraft: ASM2, 142 g;
- model scene SHA-256: `637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`;
- private PX4 binary SHA-256: `6845f0c319b2e6006ba7fb7a0f75be865555137ef268156c108ad23ce0c2ee1c`;
- estimator profile: `flow_no_mag`, PX4 EKF numerical-flow/range path;
- MuJoCo: 3.12.0, physics step 0.0001 s;
- native stream frame/clock: `RM27_NWU_FLU` / `MUJOCO_NATIVE_LOCKSTEP`;
- canonical registered frame: `RM27_NED_FRD` via `frame_registration.json`;
- collision geometry: 3,522 aircraft geometries and 7,273 registered geometries;
- evaluator scope: `ALL_REGISTERED_COLLISION_GEOMETRY`, metric `CONTINUOUS_NATIVE_COLLISION_PREDICATE`;
- native interval stream: 268,040/268,040 contiguous rows, SHA-256 `7b525a3ddea164be013a2177d59b53337d24ee8c4663b1c8df8cec606871bd49`.

### 5.1.2 Measured outcome

- qualified first contact: **20.3559 s**;
- first-contact normal speed: **0.06086 m/s**;
- first-contact tangential speed: **0.15923 m/s**;
- attitude error: **1.3213°**;
- surface-normal error: **1.2443°**;
- last contact: **20.3597 s**;
- separation: **20.6942 s**;
- stable recovery: **21.4074–22.4074 s**, PASS;
- continuation: **INCOMPLETE**;
- terminal failure: `TERMINAL_REFERENCE_SUPPORT_EXPIRED`;
- last native interval: finite, no active contact, speed 0.01047 m/s, rate 0.01038 rad/s.

The receiver-owned lease witness is `path_inverse/contact_lease_witness.json`. It contains an admitted estimated snapshot and the phase sequence:

`REQUEST → ACCEPT → ACK → COMMIT → DISPATCH ×4 → CLOSE`

The lease audit is `path_inverse/contact_lease_audit.json` and reports PASS. The lease is still explicitly untrusted private simulation: `CONTACT_RECOVERY_SIMULATION_ONLY`, `truth_for_control=false`, `formal_authority=false`. It never emits a hardware command or elevates authority.

The adapter output is `path_inverse/canonical_evaluation.json`. Its five schema terms map to PASS for the recorded contact/recovery stream, but this scoped `Q_complete` does not include the failed continuation hold. Do not report it as a complete mission continuation PASS.

### 5.1.3 Earlier retry retained

`state_path/contact_m5_native_adapter_02/` remains the earlier complete private native stream:

- qualified contact 20.4227 s;
- separation 20.7575 s;
- stable recovery 21.4474–22.4474 s;
- 4 cm continuation and 2 s hold 23.868–25.868 s;
- endpoint error 5.983 mm;
- 258,680/258,680 native interval rows;
- stream SHA-256 `d033ddd3d803024d8f989f7a31b1e30fd2ed2f82e8fdb7eeb11941cec79ae057`.

`canonical_evaluation_lossless_v2.json` uses an explicit `RM27_NWU_FLU → RM27_NED_FRD` registration and actual run identities. The older template-shaped `canonical_evaluation.json` and the blocked `private_lease_witness.json` are preserved as historical evidence; they are not silently upgraded.

## 6. Physical and control diagnosis

The evidence points to a coupled action problem rather than one isolated threshold:

1. **Approach and terminal timing:** terminal adoption can be late or rejected when tracking residual, parent support or the 30 ms whole-query deadline is exhausted. A safe brake or a clean exit is not contact success.
2. **Contact capture:** the same nominal reference can miss the physical contact window when estimated position, range/terrain scale or attitude timing differs by a few millimetres or tens of milliseconds. Contact-point velocity is `v_COM + omega × r`; COM speed alone is insufficient.
3. **Post-contact momentum:** normal release, gravity along the plate, leveling and horizontal braking interact. Isolated normal-release and fixed seam candidates reduced one constraint while increasing rate, speed, motor demand or geometry risk. Those candidates were rejected and not installed.
4. **Geometry:** the current task profile records every aircraft/surface contact. The user clarified that incidental aircraft-part contact is diagnostic and is not an automatic failure by part identity. The new `rm27.contact_outcome.v1` profile keeps target pose/motion, non-target obstacle collisions, clearance, separation and stable-flight requirements; the historical patch-exclusive scorer and its results retain their identity.
5. **Continuation:** the latest lease retry demonstrates contact through one-second recovery but loses the continuation reference horizon. The continuation failure is a support/scheduling failure in that run, not evidence that contact or recovery failed.
6. **Estimation:** PX4 flow/range timing, terrain/range scale and post-impact information freshness remain material unknowns. O5 does not remove those unknowns or prove a general continuation boundary fix. Recorded ULog observations are not inserted into the simulator controller and no Ground Truth state is used for control.

The rejected smooth-seam, fixed normal-release, wider contact-window, four-piece waypoint and terminal-timing candidates remain preserved with their earliest failure. None justifies claiming physical impossibility or relaxing the 0.95 m/s, 6 rad/s, 46° tilt, 5 mm spatial, 8 cm separation or one-second stable-hold gates.

## 7. Implementation delivered

- `docs/notes/nr0_evaluation_contract_audit.md` and ignored run `components/rm27_non_rl/.agents/runs/nr0_evaluation_contract_audit_01/` record the NR-0 contract matrix and receipt. The cases cover qualified complete native coverage, incidental aircraft-part contact under `rm27.contact_outcome.v1`, target-only coverage, missing stream, private outcome timing mapping and malformed/incomplete semantic negatives. Legacy remains the default and historical results retain their identities.

The current uncommitted Non-RL/Sim work contains these relevant changes:

- `components/rm27_non_rl/rm27_non_rl/contact_lease_runtime.py`: receiver-owned private contact lease registry, PX4 WXYZ telemetry → registered state conversion, admitted `EstimatedState`, phase recording, frame/clock/identity checks, and no-authority boundary.
- `components/rm27_sim/rm27_sim/evaluation/contact_adapter.py`: lossless native interval-stream audit, receiver frame registration, canonical-shaped mapping and fail-closed lease witness checks. It never grants authority and never changes the native Q thresholds.
- `components/rm27_sim/rm27_sim/evaluation/__init__.py`: adapter export.
- `components/rm27_sim/rm27_sim/simulation/asm2.py` and `components/rm27_non_rl/rm27_non_rl/asm2_integrated.py`: evaluator-owned per-physics-step contact interval recording.
- `components/rm27_non_rl/rm27_non_rl/green_guidance.py`: initializes the configured strict-clearance role so state-conditioned integration no longer fails at construction.
- `components/rm27_non_rl/rm27_non_rl/continuation.py`: adds the default-off `completed_endpoint_hold` support seam; only a latched completed continuation may cap its finite lookahead at the reference endpoint, while incomplete and post-end paths remain fail-closed.
- `state_conditioned.py`, `terminal_selection.py`, `approach_feedback.py`, `asm2_contact_control.py` and `asm2_recoverability.py`: state-conditioned planning, tracking feedback, parent/reference support and recovery-path integration; defaults remain available and historical sources are preserved.
- `asm2_contact.py` and Sim scoring: opt-in `rm27.contact_outcome.v1`; legacy scoring remains the default and historical results are not relabeled.
- `docs/notes/o6_causal_branch_audit.py` and `o6_causal_branch_audit.md`: zero-physics causal/branch audit for O3/O4/O5; no controller, scorer, authority or budget changes.
- `docs/notes/o7_exact_state_pair.py` and `o7_exact_state_pair.md`: exact-state pair registration, zero-physics prefix smoke, preflight identity audit and final non-isolated native outcome. The candidate-only release-row runner patch is retained only under the ignored O7 run.
- `docs/notes/o8_query_qualification.md`: four-query zero-physics split-worker timing qualification. The implementation remains under the ignored O8 run; it does not change shared controller/scorer/geometry/deadline behavior and is rejected for native promotion until the terminal speed reserve passes.
- `docs/notes/o9_terminal_speed_qualification.md`: ten-query zero-physics screen of terminal duration, acceleration and endpoint-profile variants on the O7 prefix. All cases remain private negative evidence; the next candidate must coordinate parent/entry speed with the terminal.
- `docs/notes/o11_native_alignment_diagnosis.py` and `o11_native_alignment_diagnosis.md`: saved O11/O5/lease-03 reference-to-native alignment, compiled rear-pad geometry transform, command/actuator/contact identity and nearest first-contact snapshots. This is offline diagnostic code only; it does not alter runtime behavior, gates or authority.
- Tests cover lease contracts, adapter identity/frame/stream semantics, state-conditioned planning, contact control and estimator replay.

### O2 contact-window sensitivity map (2026-12-05)

O2 is now complete as an offline diagnostic checkpoint. The reproducible script is [`docs/notes/o2_contact_window_sensitivity.py`](docs/notes/o2_contact_window_sensitivity.py), with method and interpretation in [`docs/notes/o2_contact_window_sensitivity.md`](docs/notes/o2_contact_window_sensitivity.md). It consumes only the saved `contacts.json`, `contact_intervals.jsonl.gz`, `contact_outcome.json` and `summary.json` from two existing native runs:

- `contact_m5_native_adapter_02`: private contact/recovery/continuation PASS;
- `contact_m5_native_lease_03`: private contact/separation/stable recovery PASS, continuation FAIL `TERMINAL_REFERENCE_SUPPORT_EXPIRED`.

The map contains 68 rows across timing, normal-position equivalent, attitude, estimator-delay and tangential-position perturbations. It ran with **0 physics steps and 0 native launches**. The recorded active contact windows are 6.2 ms and 3.9 ms. On the tested grid, the first case retains timing offsets 0/+2/+5 ms; the second retains 0/+2 ms. A ±1 mm normal position offset maps to about 16–21 ms at the recorded normal speeds and leaves the saved window. ±10° attitude bias remains within the original contact limits; ±20° first fails `ATTITUDE`. Estimator-delay rows remain diagnostic because raw information age is unknown. Tangential position is `BLOCKED_MISSING_CONTACT_PATCH_FRAME` because neither registration contains contact-patch frame/half-size data.

The output is under the ignored run directory `components/rm27_non_rl/.agents/runs/o2_contact_window_sensitivity_01/` (`sensitivity_map.json`, `.csv`, `.png`, `receipt.json`). This result does not change thresholds, controller behavior, authority, native budget, or hardware status. It is a local recorded-prefix sensitivity result, not a reachable-set or robustness claim.

### O3 continuation reference-support fixture (2026-12-05)

The saved lease-03 failure was reproduced without physics by directly exercising
the saved private `ReferencePath.check_execution_support()` guard. The tracked
fixture is [`docs/notes/o3_continuation_support_fixture.py`](docs/notes/o3_continuation_support_fixture.py)
and its interpretation is in [`docs/notes/o3_continuation_support_fixture.md`](docs/notes/o3_continuation_support_fixture.md).

Lease-03's reference ended at `26.80799999996038 s`; the final control time was
`26.80399999995087 s`. With the normal `4 ms` lead and `project_mean`'s extra
`16 ms`, the guard requested support through `26.82399999995087 s` and failed
closed as `TERMINAL_REFERENCE_SUPPORT_EXPIRED`. The same time with only `4 ms`
lookahead passed. The saved native interval was finite, contact-free and had
low speed/rate, so this is a terminal support-boundary diagnosis after the
continuation diagnostic's internal completion condition, not evidence against
contact or one-second recovery.

The isolated candidate caps the lookahead at the reference endpoint only when a
registered continuation completion latch is already true and the current time
has not passed that endpoint. It still calls the original support guard;
incomplete continuations still fail closed. The private candidate remains only
in `components/rm27_non_rl/.agents/runs/o3_continuation_support_01/` as
`candidate_tail_support.patch` and a syntax-checked source copy; it is **not
installed** into lease-03, which remains unchanged. The tracked runtime now
has the same behavior behind opt-in `completed_endpoint_hold`, default `false`,
with focused unit coverage. The fixture receipt reports `physics_steps=0`,
`native_launches=0`, `scorer_calls=0`, `truth_for_control=false`, and
`formal_authority=false`.

O3 focused verification: the fixture assertions passed, the candidate copy
compiled, `test_asm2_estimation_replay.py` passed **66 tests**, the focused
state/planning/contact set passed **293 tests**, and `git diff --check` passed.

### O4 opt-in runtime replay (2026-12-05)

The opt-in seam has now been exercised through the actual handmade
`FlightRuntime.update` path by
[`docs/notes/o4_optin_runtime_replay.py`](docs/notes/o4_optin_runtime_replay.py).
The baseline and opt-in runtimes adopted the same continuation at `2.56 s`; the
first command differences were exactly `0.0 rad/s` and `0.0 N`. After the
fixture's delivered estimate was moved to the registered goal, the hold became
complete at `4.56 s`. At the reference endpoint `5.56 s`, the support lead was
clamped to approximately `8.88e-16 s` and the endpoint command was accepted.
At `5.565 s`, the runtime rejected with
`CONTINUATION_REFERENCE_DOMAIN_EXPIRED`, preserving post-end fail-closed
behavior.

The ignored receipt is
`components/rm27_non_rl/.agents/runs/o4_optin_runtime_replay_01/receipt.json`.
It records zero physics steps, native launches, scorer calls and hardware
operations, with `truth_for_control=false` and `formal_authority=false`. The
fixture state update is software test input; this is runtime-seam evidence, not
contact, recovery, continuation-flight or full-task evidence. A native retry
would need a new registration, source snapshot and budget, with lease-03 kept
as FAIL.

### O5 native endpoint-support retry

The latest run was created under a fresh registration and source snapshot:
`components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_m5_native_lease_04/`.
The exact local candidate diff is `candidate_tail_support.patch`. It passed preflight, then one native trial completed the full private action. The raw receipt and all native outputs remain under that directory; lease-03 remains unchanged and failed for continuation.

The candidate is not installed into shared/default behavior. O5 is valid private complete-action evidence, but its command stream is not exact-state paired with lease-03 and it ended before the registered endpoint. Preserve this causal limitation when comparing the two.

The parent checkout and the nested `components/rm27_sim` repository are dirty with accumulated research changes. Do not reset or clean them. There was no commit, push, merge, firmware flash, parameter write, hardware actuation, RL training or paid resource use.

## 8. Verification record

- O5 preflight/native/adapter receipt: **PASS private simulation only**; 0-physics preflight, one native launch, 257,880 physics steps, source/process checks PASS, complete continuation/2 s hold, adapter schema/Q mapping PASS; causal attribution explicitly not isolated.
- Latest focused adapter + estimator set: **72 passed / 2 warnings**; Non-RL component suite after O13: **781 passed / 2 warnings** (the O12 checkpoint was 780); contract semantics/handover: **11 passed / 285 subtests / 3 warnings**.

- NR-0 focused contract audit: **11 passed / 285 semantic subtests passed**, with three existing deprecation warnings. No physics steps, native launches, hardware operations, RL operations or authority changes were performed.
- O2 sensitivity-map receipt: **68 diagnostic rows**, `physics_steps=0`, `native_launches=0`; script compilation and output generation passed. This is recorded-prefix analysis, not a new flight or scorer qualification.
- O3 continuation-support fixture: **PASS**, 0 physics steps, 0 native launches and 0 scorer calls; original lease-03 guard failure reproduced and completed-tail candidate passed only in the diagnostic policy. The candidate is not installed.
- O3 focused Non-RL regression: **66 passed** (`tests/test_asm2_estimation_replay.py`).
- O4 opt-in runtime replay: **PASS runtime seam only**; first command diff `0.0 rad/s` / `0.0 N`, endpoint cap accepted after completion, post-end rejection preserved; 0 physics/native/scorer/hardware operations.
- O6 causal/branch audit: **PASS diagnostic-only**; O3/O4 branch semantics, O5 endpoint arithmetic, shared native identity and retry divergence all verified; 0 physics/native/scorer/hardware operations. O5 endpoint-cap causality remains `NOT_ISOLATED`.
- O7 pre-native gate: **PASS**; both preflight receipts and the two-branch recorded-estimator smoke passed with 0 physics/native/scorer operations. O7 native outcome: **FAIL_NATIVE_PAIR_NOT_ISOLATED**; two launches, 351,680 total physics steps, source/process checks preserved, no qualified contact, and no authority change.
- O11 offline alignment diagnosis: **PASS / diagnostic-only**; O11/O5/lease-03 timelines were regenerated with 0 physics/native/scorer/hardware operations. O11 identity is 202,471 native steps and `WRONG_SURFACE_CONTACT`; the earliest COM residual marker is `17.7600 s`, terminal-adoption COM/pad residuals are `43.637/22.192 mm`, and the nearest first-contact intended pad remains `60.525 mm` from the target plane. The script and note do not change gates or promote the candidate.
- O12 consolidation preflight: **PASS / diagnostic-only**; saved O5/lease-03/O11 JSON, JSONL-gzip and CSV streams were read with `physics_steps=0`, `native_launches=0`, `solver_calls=0`, `scorer_calls=0` and `hardware_operations=0`. The report reconciles profile identities, retention classes and tracking-versus-estimator residuals; roadmap recommendation is **MODIFY** toward closed-loop free-flight tracking/estimation and independent-start alignment. No scorer, controller, gate or authority changed.
- O13 free-flight tracking replay: **PASS / diagnostic-only**; 796 O11 and 780 O7 endpoint-cap saved estimator/reference ticks were replayed through default-off and opt-in `ApproachTracker` instances. O11/O5 reference and command differences stay small, candidate rate/motor reserves remain bounded with zero clipping, and the receipt records `physics_steps=0`, `native_launches=0`, `solver_calls=0`, `scorer_calls=0` and `hardware_operations=0`. The O7 baseline branch remains blocked for missing command-side estimator/reference fields. No actual truth residual improvement is claimed.

Recorded verification includes:

- latest targeted check before this handoff rewrite: **140 passed**, consisting of the Sim contact-adapter tests and Non-RL state-conditioned tests;
- focused lease/runtime tests: **7 passed**;
- focused adapter/contact/lease set: **24 passed / 285 semantic subtests**;
- Non-RL component regression after the O13 opt-in seam: **781 passed** with two existing deprecation warnings (the component-directory invocation without root `PYTHONPATH` had six import-path failures and is not the valid command);
- root contract regression recorded in the active plan: **224 passed / 1,181 subtests**;
- canonical evaluation schema and semantic aggregation: PASS for the explicitly scoped records;
- `git diff --check` after the O12 handoff, roadmap and report updates: PASS.

These are software and evidence checks. They do not convert private simulation into hardware or shared authority.

## 9. Reproduction commands

Run from `/home/shiuhou/Projects/rm27_drones` with the existing MuJoCo environment. The commands below are read-only inspection or regression checks; they do not start a new native flight.

### Non-RL component tests

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONPATH=/home/shiuhou/Projects/rm27_drones \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 \
  /home/shiuhou/venvs/mujoco/bin/python -m pytest components/rm27_non_rl/tests -q
```

Expected current result: **780 passed**, with two existing deprecation
warnings. Running the same command from the component directory without the
root import path is an environment-invalid invocation and is not the reported
regression result.

### Latest focused adapter/state check

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  /home/shiuhou/venvs/mujoco/bin/python -m pytest \
  components/rm27_sim/tests/test_contact_adapter.py \
  components/rm27_non_rl/tests/test_state_conditioned.py -q
```

### Reproduce O2 offline sensitivity map

```bash
cd /home/shiuhou/Projects/rm27_drones
mkdir -p components/rm27_non_rl/.agents/runs/o2_contact_window_sensitivity_01
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  components/rm27_non_rl/docs/notes/o2_contact_window_sensitivity.py \
  --output components/rm27_non_rl/.agents/runs/o2_contact_window_sensitivity_01
```

Expected receipt: `physics_steps=0`, `native_launches=0`, `row_count=68`.

### Reproduce O3 continuation-support fixture

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  components/rm27_non_rl/docs/notes/o3_continuation_support_fixture.py \
  --output components/rm27_non_rl/.agents/runs/o3_continuation_support_01/fixture.json
```

Expected receipt: `physics_steps=0`, `native_launches=0`,
`scorer_calls=0`, with the original projected guard failing and the completed
endpoint-capped diagnostic passing. Read the ignored run's `receipt.json` and
the original lease-03 `summary.json` together; neither is a native retry.

### Reproduce O4 opt-in runtime replay

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONPATH=/home/shiuhou/Projects/rm27_drones \
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  components/rm27_non_rl/docs/notes/o4_optin_runtime_replay.py \
  --output components/rm27_non_rl/.agents/runs/o4_optin_runtime_replay_01/replay.json
```

Expected result: `command_continuity=PASS`, `PASS_ENDPOINT_CAP`,
`PASS_FAIL_CLOSED`, and all physics/native/scorer/hardware counters equal to
zero.

### Reproduce O6 causal/branch audit

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  components/rm27_non_rl/docs/notes/o6_causal_branch_audit.py \
  --output components/rm27_non_rl/.agents/runs/o6_causal_branch_audit_01/audit.json
```

Expected result: `status=PASS_AUDIT`, with zero physics/native/scorer/hardware
counters. The audit does not authorize a native retry.

### Reproduce O11 native alignment diagnosis

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONPATH=/home/shiuhou/Projects/rm27_drones:/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl:/home/shiuhou/Projects/rm27_drones/components/rm27_sim \
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -B \
  components/rm27_non_rl/docs/notes/o11_native_alignment_diagnosis.py \
  --output components/rm27_non_rl/.agents/runs/o11_alignment_diagnosis_01
```

Expected result: `status=PASS_OFFLINE_DIAGNOSTIC`, with zero
physics/native/solver/scorer/hardware operations. This reads the saved O11,
O5 and lease-03 streams; it does not launch a new native trial.

### Reproduce O12 consolidation preflight

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONDONTWRITEBYTECODE=1 python3 \
  components/rm27_non_rl/docs/notes/o12_consolidation_preflight.py \
  --output components/rm27_non_rl/.agents/runs/o12_consolidation_01
```

Expected result: `PASS_OFFLINE_CONSOLIDATION_PREFLIGHT` with zero
physics/native/solver/scorer/hardware operations. The command reads only the
saved O5, lease-03 and O11 streams and rewrites the O12 diagnostic receipt.

### Reproduce O13 free-flight tracking replay

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONPATH=.:components/rm27_non_rl:components/rm27_sim \
  /home/shiuhou/venvs/mujoco/bin/python3 -B \
  components/rm27_non_rl/docs/notes/o13_free_flight_tracking_replay.py \
  --output components/rm27_non_rl/.agents/runs/o13_free_flight_tracking_01
```

Expected result: `PASS_ZERO_PHYSICS_DIAGNOSTIC`, with zero
physics/native/solver/scorer/hardware counters. It reads saved O11/O5/O7
command-side estimator/reference rows and does not start MuJoCo, PX4 or a
native process. The O7 baseline path is intentionally reported as missing
estimator/reference fields rather than reconstructed.

### Reproduce O7 registration smoke and inspect the completed pair audit

```bash
cd /home/shiuhou/Projects/rm27_drones
/home/shiuhou/venvs/mujoco/bin/python -B \
  components/rm27_non_rl/docs/notes/o7_exact_state_pair.py smoke \
  --run-dir components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01
set +e
/home/shiuhou/venvs/mujoco/bin/python -B \
  components/rm27_non_rl/docs/notes/o7_exact_state_pair.py audit \
  --run-dir components/rm27_non_rl/.agents/runs/o7_exact_state_pair_01
```

The smoke is zero-physics and checks both private snapshots. The final audit
intentionally exits non-zero with `FAIL_NATIVE_PAIR_NOT_ISOLATED`; native
budgets for this registration are already exhausted, so do not rerun the native
commands from the handoff.

### Inspect the latest lease mapping

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONPATH=components/rm27_sim:components/rm27_non_rl \
  /home/shiuhou/venvs/mujoco/bin/python - <<'PY'
from pathlib import Path
from rm27_sim.evaluation import adapt_contact_run

run = Path(
    'components/rm27_non_rl/.agents/runs/'
    'n1_long_fc1_px4_response_01/state_path/'
    'contact_m5_native_lease_04/path_inverse'
)
result = adapt_contact_run(run)
print({name: result['record'][name]['verdict'] for name in (
    'Q_contact', 'Q_clearance', 'Q_separation', 'Q_stable', 'Q_complete'
)})
PY
```

Expected scoped mapping: all five terms print `PASS`; read O5 `summary.json` for its separate continuation/2 s hold PASS, and read lease-03 `summary.json` separately to retain its continuation FAIL.

### Inspect the real-flight visualization

The read-only hardware ULog is:

`data/flight_logs/data/2026-11-18_asm2-142g_1115_2/1115_2.ulg`

The derived files are:

- `artifacts/real-flight-visualization-1115_2/real-flight-1115_2.html`;
- `artifacts/real-flight-visualization-1115_2/real-flight-1115_2.png`;
- `artifacts/real-flight-visualization-1115_2/metadata.json`.

Source identity: 130.240225 s, 36,879 samples, SHA-256 `c40f5a0497d5989000c8b7a1f2dc1aff5e2e1a5b4a7ac7a095912486c56c4ff9`, ASM2 142 g, MicoAir H743 V2, PX4 v1.17.0. It contains position, velocity, attitude, motors, range/optical-flow quality and estimator innovation ratios. It contains no contact/recovery scorer events.

## 10. Evidence index and preservation rules

| Evidence | Purpose | Do not infer |
|---|---|---|
| `state_path/m1_left_contact_recovery_01/` | M1 exposed full private witness | normal-navigation or hardware robustness |
| `state_path/m2_state_conditioned_entry_01/` | M2 state-conditioned entry comparisons | broad entry-domain success |
| `state_path/m3_event_recovery_01/` | event-aware recovery research | hard real-time or hardware recovery |
| `state_path/contact_hold_integral_01/` | best private complete contact/continuation action | canonical/shared/hardware qualification |
| `state_path/contact_m5_native_adapter_02/` | complete private native stream and lossless mapping | receiver lease authority; its post-run lease witness is blocked |
| `state_path/contact_m5_native_lease_03/` | admitted private lease plus contact/recovery stream | full continuation success; summary explicitly fails |
| `state_path/contact_m5_native_lease_04/` | O5 private lease, complete native action and lossless mapping | exact-state causal attribution, shared authority, hardware qualification |
| `docs/notes/o5_native_endpoint_retry.md` | O5 method, measured stages and limits | promotion of endpoint-cap candidate into default/shared runtime |
| `docs/notes/o6_causal_branch_audit.md` + ignored `o6_causal_branch_audit_01/` | O3/O4/O5 causal and endpoint branch audit | native causal proof or new experiment authorization |
| `docs/notes/o7_exact_state_pair.md` + ignored `o7_exact_state_pair_01/` | recorded-prefix exact-state gate and two native branch outcomes | exact-state causal claim; endpoint-cap promotion; contact/recovery qualification |
| `docs/notes/o11_native_alignment_diagnosis.md` + ignored `o11_alignment_diagnosis_01/` | O11/O5/lease-03 saved-stream alignment, native identity and first-contact geometry snapshots | causal attribution of `+8.5 mm`, actuator/estimator root cause, or global physical impossibility |
| `docs/notes/o12_non_rl_consolidation.md` + ignored `o12_consolidation_01/` | exact baseline/profile matrix, O1–O11 retention audit and zero-physics tracking/estimator decomposition | native causal proof, new parameter sweep, scorer relaxation or authority |
| `docs/notes/o13_free_flight_tracking_replay.md` + ignored `o13_free_flight_tracking_01/` | O11/O5 reference/command comparison and isolated default-off tracking-bias replay on saved estimator prefixes | actual dynamic improvement, unique actuator/estimator root cause, native/contact/recovery qualification or shared/default promotion |
| `docs/notes/o2_contact_window_sensitivity.md` + ignored `o2_contact_window_sensitivity_01/` | 68-row offline contact-window perturbation map | physical robustness, pad geometry tolerance or estimator-age qualification |
| `artifacts/real-flight-visualization-1115_2/` | read-only hardware telemetry visualization | target contact, separation or recovery evidence |
| `docs/notes/contact_recovery_research_review.md` | reusable physical/control diagnosis and negative results | current requirements or fresh authorization |

Preserve all raw traces, registrations, executed source snapshots, model/config hashes and failure logs. Never overwrite a historical run, change its scorer identity, remove a failed case from a denominator, or use a post-run generated registration as if it had been part of the executed source.

## 11. Remaining work / next review decision

The M19 endpoint patch is a private software candidate. The next continuation question is how to bound the observed estimate-to-actual position discrepancy using independent position information. Replay evidence admits the preview boundary correction. Physical target hold and independent-start performance remain open. M19 has consumed nine of 27 native allocations, with confirmation and perception evaluation still NOT_RUN.

1. Align an independent position observation to the registered plate frame and PX4 sample clock and check the persistent position error before selecting a correction. In parallel, use the three pre-contact failure traces to study entry tracking reserve, terminal feasibility and requested-rate headroom. Refer to active PLAN §0 for the next registration and budget decision.
2. Keep contact, clearance, separation, stable recovery, continuation and two-second hold as separate verdicts. Preserve incidental aircraft-part contacts as diagnostic under `rm27.contact_outcome.v1` and retain legacy scorer identities.
3. Keep `formal_authority=false`, `truth_for_control=false`, no hardware authority, no RL coupling and the default-off production seam until a separately reviewed authority decision exists.
4. Continue N1-B complete-query/independent-source validation, visual reacquisition and calibrated real sensing under their own registrations and budgets.

No remaining step authorizes hardware operation, firmware flashing, real parameter writes, RL training, hidden Ground Truth control, commits, pushes or publication. Preserve every raw trace, registration, executed source snapshot, model/config hash and failure log.


## Latest body visualization

The −45°/0.35 m/s development flight is available as a dual-view recorded-pose
MP4/GIF under `.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/visualization/`.
The 142 g historical simulation model and original scene are rendered at
approximately half speed. Receipt includes source hashes and zero physics
steps. Qualified contact, separation and stable recovery passed, while the
continuation goal hold remained incomplete.


Playback correction for the latest body visualization uses H.264 baseline
MP4 with faststart and a VP8 WebM alternative for VS Code/browser preview.
Both files passed complete FFmpeg decode checks. The encoder now writes these
formats. Direct VS Code preview on the user's two computers awaits confirmation.

## 12. Complete task flow and visual integration note (2026-12-09)

The detailed stage-by-stage implementation map is in
[`docs/notes/non_rl_complete_task_flow.md`](docs/notes/non_rl_complete_task_flow.md).
It follows one complete M19 native case from initialization, 4 s moving-entry
lead-in and yaw schedule, normal approach, state-conditioned terminal query,
terminal adoption, contact, separation, attitude/velocity recovery, position
hold and continuation. It identifies the runtime and runner modules for each
stage and keeps the PX4 SITL low-level boundary explicit.

Current visual integration status remains **PLANNING / NOT_RUN**. The native
controller uses PX4 estimator/telemetry during flight. Truth is retained for
offline scoring and rendering. A future visual path should provide timestamped
plate pose, plate normal, valid contact region, quality/covariance and stale or
lost state through the estimator/target-observation interface. It must first be
validated with replayed delayed/noisy observations, then estimator-closed-loop
SITL, then a separately reviewed hardware sequence. No visual sensor chain,
real-flight contact or hardware authority is claimed by M19.

The current nine-case M19 matrix (`-45/0/+45` degrees × `0.20/0.35/0.50`
m/s) is development coverage only. Six cases passed canonical contact,
separation and stable recovery. Confirmation and perception-stress cases were
NOT_RUN, continuation/hold remained incomplete for the whole development
family, and arbitrary-position or arbitrary-speed generalization is UNKNOWN.
