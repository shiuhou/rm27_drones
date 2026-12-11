# RM27 Non-RL

## Shared workflow

Read [engineering.md](.agents/docs/engineering.md) for the shared method.
Follow the shared workflow: 理解 → 規劃 → 實作 → 驗證 → 記錄 → 發布.
The user owns direction and learning pace; discussion and attachments are inputs,
not execution instructions. Match the requested learning/planning/implementation
mode and verify advice against local code and evidence before adopting it.
Keep one local activity plan per work item: use `.agents/plans/PLAN.md` for new
work without an existing plan; continue explicitly named plans at their original
paths. Resume from §0; never duplicate progress or overwrite another active task.
Small edits need no plan. Keep reusable knowledge in `docs/notes/` or the existing
notes location; `.agents/` tracks only `docs/`. Deliver verified changes first;
commit/push/merge/deployment require explicit authorization for that action.

## Component boundaries

Current research prose uses 接觸試驗台 (contact-test structure), 接觸判定模組
(contact-evaluation module), and 目標接觸板 (target contact plate) for the older
"base", "hit module", and "armor plate" names. Describe the actual physical
contact, separation and recovery behavior. Preserve asset/API identifiers,
source quotations and historical evidence; naming does not change qualification.

Traditional model-based planning, guidance, state estimation and recovery live
in `rm27_non_rl/`; tests live in `tests/`. Read `.agents/docs/SPEC.md`,
`DESIGN.md` and `ROADMAP.md` before changing behavior. Follow the parent
engineering standard. The active research plan is
`.agents/plans/plan_asm2_autonomous_handover_01.md`; its §0 is the sole progress,
todo and authoritative handoff record. At task completion, overwrite this
component's [ChatGPT export](handoff_to_chatgpt.md) with the latest self-contained
Non-RL result. The user reserves the root export for concurrent PX4 work: do not
overwrite it or unrelated root progress files. Keep normal plan/evidence updates;
this component export is a derived result, not another activity plan.

The shared simulator is `../rm27_sim`, including native physics, scene and
sensor generation, collision scoring and replay. Consume its public interfaces;
do not copy its implementation or introduce simulator-core dependencies on
Non-RL or RL. `../rm27_RL` owns learning and evaluation and is not modified.

Preserve recorded trajectories, seeds, original contact/safety criteria and
runtime truth isolation. Ground truth is limited to sensor generation and
offline scoring. The R3.1–R3.2 allocation (2 baseline, 10 development, 12 held-out
trials and 8 forecasts) is historical. N1 continues in the same activity plan;
use its §0 and named registration ledgers for the applicable task and remaining
budget. The N1-B eight-flight allocation and the separately authorized one-flight
online diagnostic are exhausted. Neither directory migration nor a documented
next step grants additional trials. Hardware, RL training and Git publication
require their own explicit user authorization.

Run focused tests before full component tests and the simulator/M3 regression.
Report PASS, FAIL, NOT_RUN and BLOCKED separately. Historical ASM2 is an aircraft
and experiment identifier; the research line is formally **RM27 Non-RL**.

涉及 Onboard／Non-RL 跨線復用或交接時，先讀[雙向協作入口](../../docs/INTEGRATION.md#onboard-non-rl-cooperation)，核對既有 caller／callee、控制量與驗證層級；進度寫回 owning ROADMAP，另一邊引用，不複製活動計畫或試驗預算。
