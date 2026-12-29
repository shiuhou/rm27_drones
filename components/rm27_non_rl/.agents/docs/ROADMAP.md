# RM27 Non-RL — ROADMAP

## 已發布工作站 · 6edecde

套件含 sensor_mission 子套件。T28 分析見[實驗筆記](../../../../docs/notes/perception_lab.md)。本機研究分支的 M29、M30 不包含在這份發布基準。

## 與 Onboard 文件對照（2026-12-10；非新實驗）

[協作入口](../../../../docs/INTEGRATION.md#onboard-non-rl-cooperation) 已列出雙向閱讀、現有 reference_tracking／PX4 state／G0 接線與依賴。Onboard 四種位置任務已共用 Hold／MoveTo，上一輪記錄 81 項本地測試通過；不構成 Non-RL 接觸控制接入或硬體資格。

本工作樹現存 [O13 筆記](../../docs/notes/o13_free_flight_tracking_replay.md) 與 [component export](../../handoff_to_chatgpt.md) 記錄：預設關閉的 free_flight_tracking_feedback 完成 zero-physics 記錄回放，native 改善尚未驗證；O11 wrong-surface FAIL 仍保留。此次只核對文件／符號，沒有重跑證據或更動活動任務與試驗預算。本工作樹缺少 ignored 活動計畫，因此不將此同步日期當作最新研究執行狀態。

2026-11-30 user priority: prepare the first physical trial's terminal handover,
final approach and qualified first contact from Onboard-provided actual state.
Upstream navigation belongs to the concurrent Onboard task. This is a staged
deliverable, not relaxation of the complete-task scorer. Current local synthetic
contact witnesses do not qualify a safe entry region, contact authority, PX4
lower-loop equivalence, manual RC takeover on hardware or physical execution.
The next engineering step is passive state/reference/control integration and
then a comparable simulation of the actual control chain. Personnel/tool
post-contact handling is user-arranged and remains unspecified/unverified;
autonomous recovery is not a prerequisite for this first-trial stage.

2026-11-30 長程研究 checkpoint：direct tracker＋normal3的同recorded-input來源族nominal／seed側移／latency三對照原scorer full3/3，原executor normal3為0/3，見研究筆記§11及`n1_long_recovery_01/metrics.json`。只建立局部恢復機制，N1-B／正常入口／正式contact authority尚未完成；Goal ACTIVE，完整online capture與actuator-lag對照正在推進。原所有門檻和歷史失敗保持。

2026-12-06 exact-state-pair checkpoint：O7 的兩個 branch 均通過 0-physics
preflight 與 recorded-estimator prefix smoke，但 native baseline 在
release-to-first-row source transition 停止，endpoint-cap branch 在既有
recovery-scene／30 ms query gates 拒收。兩趟均為 private、無接觸，因而
`FAIL_NATIVE_PAIR_NOT_ISOLATED`；不改 N1 acceptance、authority 或 shared
runtime。完整 goal 仍 ACTIVE，任何重試需新 registration／budget。

2026-12-06 O11 alignment checkpoint：O11 的獨立 `+8.5 mm` native branch
在 `20.2471 s` 以 `WRONG_SURFACE_CONTACT` 停止；離線對齊保存的 reference、
native pose、command、actuator 與 contact geometry 顯示，terminal adoption
時 COM residual `43.637 mm`、pad-plane residual `22.192 mm`，最早 5 mm
diagnostic COM marker 在 `17.7600 s`。O11/O5/lease-03 不是 exact-state pair，
因此只保留為 negative branch/alignment evidence，不把 offset 歸因或
physical impossibility 升格；下一步先做 zero-physics source/epoch 與
release-to-first-row alignment preflight，完整 goal 仍 ACTIVE。

2026-12-06 O12 consolidation checkpoint：新增只讀
`docs/notes/o12_consolidation_preflight.py` 與
`docs/notes/o12_non_rl_consolidation.md`，重用保存的 O5、lease-03、O11
JSON/JSONL-gzip/CSV；receipt 為 `PASS_OFFLINE_CONSOLIDATION_PREFLIGHT`，
`physics_steps=0`、`native_launches=0`、`solver_calls=0`、`scorer_calls=0`、
`hardware_operations=0`。O5 是 scoped receiver-owned complete-action baseline，
`contact_hold_integral_01` 是 legacy numeric endpoint witness，lease-03 的
continuation FAIL 與 O11 的 wrong-surface FAIL 原樣保留；O10 offset 不升格。
雖然三趟 source ID/epoch 與 release-to-first-row gap 一致，O11 初始 source row
為 `16.016 s`／sequence `16933`，O5/lease-03 為 `16.008 s`／`16930`，且
O11 的 COM residual 在 `17.0→19.204 s` 從 `2.958` 增到 `43.637 mm`，而
estimator error 與兩個比較趟同量級；因此 roadmap **MODIFY**：新 native 或
local offset/timing tuning 前先做 closed-loop free-flight tracking/estimation
與 independent-start alignment。完整 goal 仍 ACTIVE，所有歷史 run/gates 保持。


## N1 — Autonomous handover and agile contact

Aligned on 2026-11-18 (America/New_York). N1 continues the existing R3 work;
it is not a new implementation or a reset of historical outcomes/budgets.
The [SPEC](SPEC.md#n1-research-scope-and-acceptance) owns acceptance;
[DESIGN](DESIGN.md#n1-integration-boundary) owns responsibilities and reuse.
Progress and executable next actions stay only in the existing activity plan §0.

| Milestone | Required evidence / dependency | Evidence / remaining scope |
|---|---|---|
| G0 Scenario Admission | Registered source-backed estimates, exact model/frame/clock/epoch, raw command provenance and GT isolation; separate per-record admission from dataset readiness | Three adjacent `moving_handover_02` snapshots admitted under `RECORDED_SIM_ESTIMATED`; local replay/consumer tests documented PASS. One family/dev only: Dataset Readiness BLOCKED; no independent held-out distribution. See [G0](../../../../.agents/docs/G0_HANDOVER.md). |
| N1-A Continuous Non-contact Handover | G0 input readiness for a bounded development slice; continuously moving guidance → Snapshot/authority/reference transfer → real contact-free braking/hold, without reset, GT input or command discontinuity | PASS for the named non-contact development profile: accepted transfer and explicit rejection/predecessor exit both physically completed ≥1 s hold. Earlier three failed attempts retained. Single matched start/family, uncalibrated estimates and historical 3.47° heading FAIL remain; native timeout/expiry fault exits NOT_RUN. See the unique activity plan §0 and `n1_a_continuous` evidence. |
| N1-B State-conditioned Planning | N1-A passes; bounded timing/duration search and checked guidance adjustments; distinguish generated/screened/adopted and complete query latency | MODIFY; full acceptance FAIL. Distant moving guidance and current-state MINCO terminal generation now achieve actual terminal adoption with complete queries inside30ms in registered development flights. Command-model initial alignment and declared gyro-filter delay correction improve sensor-only estimation; nominal contact-capture and recovery margins remain inadequate. No physical contact or full recovery in the completed eight-attempt allocation (six development plus two frozen independent cases). The two independent starts had no terminal adoption or qualified safe exit. A subsequent offline scheduling repair produced eligible pending terminals in8/8 exposed saved-prefix queries. One separately authorized online development diagnostic then physically adopted a replacement at5.600s; its planning branch was22.203ms/fullRuntime25.324ms, but initial fullRuntime reached31.453ms. The new flight still had zero contact and failed the original speed envelope; safe exit and complete recovery remain unqualified. Capture and recovery remain limiting. See unique PLAN §0 and `n1_b_continuous_goal_01` evidence. |
| N1-C Conditional Native Validation | N1-A/B evidence, declared model/evaluator identity and coverage, then explicit native budget authorization | The original eight local native attempts and a separately authorized one-flight online diagnostic are consumed; complete missions remain FAIL, with no physical first contact in either allocation. Two independent cases used the same frozen sources, with no tuning between their trials. They are now exposed regression data for the offline scheduling repair; independent status is not reused for its validation. Canonical evaluator conformance/continuous coverage remain BLOCKED for those claims. Local sensor-driven contact execution does not extend G0 noncontact authority or qualify deployment. |
| Fixed-handover capability comparison | Identical scenarios/history/model/evaluator, frozen controllers and source-family splits | Future comparison with R9; no 4090 connection or RL work is required to prepare N1. No pooled rates across differing assets/profiles. |
| Full-navigation and robustness | All legal navigation attempts in denominator; independent starts, estimation/model stress and repeated cycles after nominal evidence | The two frozen independent flights both failed before terminal adoption; no complete success or general robustness qualification. The original eight Native slots and separate one-slot online diagnostic are consumed. Later offline work treats those recordings as exposed regression; repeated queries are not new independent starts. |
| Real sensing / deployment | Separate calibrated vision/VIO, actual motor/allocator identification, timing and flight qualification | Outside N1's current synthetic-sensor stage; requires separate authorization. |

The local online terminal path now reuses that family before commitment rather
than silently invoking the legacy generator. The first four saved dev06 queries
exposed that a qualified replacement could extend the reference end. Subsequent
remaining-time generation preserves a nonincreasing end and rejects disjointly
later sampled contact intervals at selection/application. One separately
registered corrective saved-runtime query produces a qualified 1.02 s replacement
inside 29.762 ms, preserving end 6.620 s. That saved replay remains PENDING;
a separate live online diagnostic now confirms one actual replacement adoption,
without closing the capture gap (release-entry pad gap1.876→2.106mm versus archiveddev06).
Sampled interval overlap does not prove exact contact-time invariance. Initial
two-query failures and the sampling-comparator correction remain preserved.
Two simple causal residual forecasts fail to support depth compensation. Static
pad-to-hull seam diagnosis also shows that free-flight stopping cannot simply
replace an unknown contact reaction. Capture, contact-aware outgoing and full
recovery remain unqualified; detailed results belong to PLAN §0 and the receipt.
The isolated local force-bridge candidate lowers the model's peak reference speed
but remains NO_GO under original family policy and full-tail scene diagnosis;
it is not installed. These offline results do not extend the exhausted Native
allocation or qualify N1-B/N1-C.

Saved genuine-contact A/B replay confirms that the unchanged detector can miss
qualified contact, leaving pre-contact external observations age-valid without
an epoch transition. A single isolated acquisition-aware recovery-reference
comparison fixes its anchor ordering but leaves the release-command jump,
leveling onset and rate-limit exposure effectively unchanged. It is not installed
and provides no physical recovery qualification. The scheduled late-event
anchor-masking defect now has a limited CPU-verified repair before leveling:
strict raw post-event reacquisition retains the configured scheduled executor,
with continuous first adoption and independent initialization/target clocks.
Already-leveling or nonincremental seams remain explicitly unsupported; no
physical recovery benefit is claimed. A separately authorized one-flight
online development diagnostic has now executed and adopted a replacement, but
still produced no contact or recovery. Its separate1/1 extension and the
original eight-slot ledger are both exhausted.

The current optional contact-feedback implementation constructs from dynamic
parent boundaries and can turn diagnosed constraints into bounded guidance
requests. Its original recorded-state batch remains NO_GO. Subsequent scheduling/policy
work demonstrates moving-adjustment adoption and timely observed queries, while
this earlier batch did not establish qualified terminal adoption or physical safe exit. The active continuous-goal development now demonstrates terminal adoption, while contact capture and recovery remain unresolved. Earlier
diagnostic algebra alone did not establish full-query timing; the subsequent
native recording supplies timing for the observed moving path only. The
adjustment → reduced deficit → qualified adoption chain and N1-C remain open;
see the unique PLAN §0 and `n1_b_query_allocation_01/RESULTS.md`.

The state-conditioned experiment advances from early terminal refusal to actual
finite candidate generation on newly flown estimates. It does not close the
adjustment-to-qualified-adoption chain. The subsequent three-reference offline
audit separates the historical monotonic-speed rule from physical constraints:
none overspeeds; one passes the original nominal motor model, while all three
fail contact geometry and the other two fail its angular-acceleration check.
One independent rate discretization disagrees on the middle case; original
FAIL remains. Early reference plane crossings and incompatible surface windows
motivated the isolated unified-Septic comparison, rather than another entry
restriction based only on +0.010 m/s². That bounded comparison is now complete:
three contact previews improve, but all references reverse before the near
window, two overspeed/exceed angular demand, and the first exceeds observed
tracking reserve. Two archived-start regressions still produce no eligible
terminal. The replacement is not adopted; full N1-B remains FAIL / MODIFY.
The result supports coordinating the complete motion and contact window, but
does not justify removing the shape rule or immediately flying these curves.
The reference
plane is infinite; these checks do not demonstrate finite native collisions.
Legacy rules retain their defaults; the explicit MINCO-only shape-policy scope
change above does not requalify these earlier candidates. Do not replace
this work with cosmetic lateral-error optimization, a larger blind grid or an
old fixed path. No new candidate execution or contact/recovery qualification
follows from that diagnostic; see the unique activity plan §0.
The subsequent six-case constrained-knot offline experiment removes the early
reversal in those saved-state comparisons but retains speed dip/regain. No
candidate qualifies: all exceed original nominal angular acceleration near the
aligned-segment transition; five fail independent contact-point speed. This is
not a net validated improvement over the original family and is not adopted.
N1-B remains FAIL / MODIFY, with native validation NOT_RUN. Evidence and bounded
costs are in the unique PLAN §0 and `n1_b_constrained_motion_01/RESULTS.md`.

The user subsequently accepts purposeful staged motion. Limit-scope review now
separates global monotonic-profile policy, controller reference slew limits and
native mission acceptance. In particular, 96.9 rad/s² is not an identified
physical maximum. Existing six-reference near-speed violations were reproduced
before contact, while their nominal first-crossing speeds are below the scorer
threshold. This semantic review does not requalify candidates or change limits;
N1-B remains MODIFY. See DESIGN and the limit-scope note before the next change.

The following paragraphs retain the earlier experiment context and budgets.

The registered entry/timing, cost and archival-applicability batches are complete
and stopped. Repeated local reference feasibility does not establish timely
actual-state readiness, adjusted-state reachability or contact recovery.
Timing micro-optimization is paused. Next work needs a separately bounded
proposal addressing candidate-dependent navigation residual requirements and
parent lifetime, plus untouched source-backed histories; do not enlarge the grid.
Finite-parent/ancestor guards, earlier residual checking and renewal scheduling
are now implemented. Source-backed offline moving-correction references can
pass existing checks, while all corrected terminal queries remain unqualified.
The separately authorized two-arm noncontact navigation diagnostic is complete:
earlier renewal worsened physical lateral error on the common saved interval,
and the new path stopped when no fully supported successor remained. Both arms
were contact-free; neither completed a qualified exit within its registered
horizon. Parent rejection integrity improved but navigation capability did not.
See the unique PLAN §0 and `n1_b_navigation_physical_pair_01/receipt.json`.
A subsequent bounded noncontact trial demonstrates reduced lateral/height
excursions with shorter transverse settling and unchanged longitudinal arrival.
The archived clock-validation trial confirmed due queries but failed exit because
a short moving reference consumed the next successor window; checked braking
was never adopted. Its evidence remains unchanged. The subsequent separately
authorized successor-support implementation checks the actual next legal query,
all registered leads, solve compatibility and full blend/active ancestors before
moving adoption. It retains terminal opportunities and same-query checked braking.
One bounded native noncontact flight actually adopts BRAKE at4.405s and completes
the original≥1s hold by6.415s, without contact or motor rails. This closes that
specific navigation/exit failure; it does not qualify contact/recovery or all
configurations. Six terminal searches now expose tracking and candidate-family
rejections rather than hiding them behind moving renewals. N1-B remains MODIFY.
The matched offline replay is incomplete after a resource stop; final native and
CPU evidence have separate exact source identities. See PLAN §0 and
`n1_b_successor_support_01/receipt.json`. Its sole native trial is exhausted;
the archived control was not rerun. Next engineering work returns to existing
terminal-generation/arrival-feedback limitations, without additional cosmetic
navigation or zero-error requirements. Contact trials still require a qualified
candidate, explicit bounded authorization and their original gates.
Missing held-out families blocks distribution claims; the matched N1-A pair is
not an independent dataset. N1-A's native budget is exhausted. Further physical
tests need their own bounded authorization; the two-arm diagnostic budget is
also exhausted and no contact runs follow automatically.
Native proposals must name the exact acceptance/coverage scope and retain any
BLOCKED Q terms. A lower-scope diagnostic result cannot be called canonical
`NATIVE_VALIDATION` or `Q_complete=PASS`.

A subsequent v3 research batch reproduces the genuine-contact A failure using
its t0 recorded motor/reference prefix with the current sensor estimator and
recovery. A matched isolated force-transition candidate preserves first contact
and lowers the release motor step (.661468→.017266N), but fails speed earlier
(2.0399s versus2.0564s), without separation or hold; it is rejected and not
installed. This recorded-input recovery diagnostic does not qualify new
continuous navigation or event-aware recovery. Its four launch slots (including
two fixture failures) are exhausted. Full replay of an older complete-success
witness timed out at120s; historical success is retained without claiming a new
reproduction. See the unique PLAN §0 and research review §10 for scope/evidence.

## Historical R3 milestones and retained engineering basis

| Stage | Deliverable | Gate |
|---|---|---|
| R3.1 Witness characterization | Matched success/failure divergence, frozen engineering witnesses | Preserve native physics/scorer and separate estimator/timing/control limitations |
| R3.2 Autonomous handover | State-dependent candidate adoption, bounded adjustment and real safe exits | Different physical starts, continuous commands, independent contact/recovery evaluation |
| R3.3 Recovery-aware planning | Native short forecasts and recoverable terminal selection | Match executed separation branch and measure forecast cost; no assumed 30 ms qualification |
| R3.4 State-conditioned handover | Guidance-conditioned future states, bounded adaptive terminal timing and recovery screening | Separate prediction validity, original feasibility, timely adoption and continuous native qualification |
| R3.4 nominal integration | Mapped green-marker moving guidance, terminal feedback, physical exit and continuous contact/recovery | Positive moving transfer, original contact/recovery gates, then frozen nominal repeat before new starts |
| Later continuous mission validation | Broader starts, delay/model stress, later visual input and native takeoff | Independent evidence and separate authorization for each added capability |
| Deployment | Separate real sensing, VIO/PX4/RK3576 integration | Explicit authorization and separate flight qualification |

Existing ASM2 contact witnesses establish feasibility at particular development
conditions, not general robustness or detected-impact recovery. Migration of
ownership establishes neither new contact success nor additional budget.

Advancement from R3.2 requires estimator/finite-boundary assumptions to cover
observed error and a physically executed safe rejection path. Candidate-map
acceptance alone cannot unlock broader starts or recovery-aware acceptance.
Forecasts must be checked against both successful and failed witnesses before
they can become a qualification gate. New independent evaluation requires fresh
registered cases after development is frozen; exposed failures remain regression
data. Current results and remaining actions belong only in the active plan §0.

Develop state-conditioned handover and nominal contact-to-recovery feasibility
as coordinated workstreams. Preserve the straight-flight contact baseline for
causal comparisons without making its fixed entry state the system architecture
or requiring its full-cycle success before investigating other reachable entries.
Broader robustness claims still require independent continuous physical evidence.
Coordinate terminal height, attitude and braking together; treat fixed-COM
rotation checks, moving-body clearance and finite target boundaries as distinct
claims. Earlier rotation or larger normal thrust alone does not establish
recoverability. Retain actual motion and qualification outcomes when a trajectory
ends at a safety limit. Neither workstream grants additional native trial budget.


2026-11-30 Non-RL long-goal checkpoint: continuous t0 sensor-driven contact,
separation and original stable hold now pass from nominal and height development
starts with the opt-in production tracker recovery and reduced retreat target.
The old height failure at the flight-box boundary remains preserved; this is
2/2 exposed starts, not held-out or canonical four-Q qualification. Frozen new
physical-start validation is in progress. Full N1-B prefix/brake authority and
continuation acceptance remain open. Evidence: `n1_long_capture_01`,
`n1_long_braking_01`, and research review §12; unique PLAN §0 owns live progress.

2026-11-30 alignment-selection checkpoint: one unchanged production policy with
normal gains 64/16 and state-qualified .06/.04 s alignment completed exposed
nominal/left/near/far starts 4/4 under the legacy contact/separation/hold scorer.
The original fixed .06 nominal failures and timing rejections remain preserved.
Evidence: `n1_long_selection_01/receipt.json`, raw telemetry and research review
§15. Held-out starts, whole-query timing robustness, N1-B authority, canonical
four-Q mapping and post-hold commanded continuation remain open.


2026-11-30 continuation milestone: `n1_long_continuation_clock_01` frozen paired
nominal stationary/4 cm commands2/2 extendedPASS,510.371827parentwall/720.
Both preserve original recovery7.400–8.405 and subsequently hold9.890–10.895;
no forbidden/secondary contacts, all10050 new hold native endpoints finite and
held-valid. This adds an actual commanded continuation witness to local contact
capability; canonical four-Q/G0contact/independent-source/vision acceptance stays
open. Initial timeout and float-clock extensionFAIL remain. Next implementation
compares a terminal-only40 ms first lead against near-left adoption failure;
minimum timing and all original physical gates remain effective.

2026-11-30 paired translation development milestone: a fixed gain derived from
declared synthetic noise completed4 cm plus2 s hold from exposed nominal and
near-left starts (11.895/12.875 s), preserving original qualified contact,
separation and legacy hold. Maintained opt-in estimator implementation exactly
reconstructed both full sensor histories and a disabled baseline (2379/2575/2578
estimates), without state/history reset or new trust claims. This extends local
continuation evidence; N1-B whole-query/physical-prefix, canonical four-Q,
independent source families and visual reacquisition remain unqualified. See
research review §19 and `n1_long_paired_translation_integration_01` checkpoint.
