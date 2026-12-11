# RM27 Non-RL

## 與 Onboard 協作

先看 [Onboard ↔ Non-RL 協作入口](../../docs/INTEGRATION.md#onboard-non-rl-cooperation)，包含雙向閱讀路徑、現有 adapter／tracker 調用、測試入口與證據界線。
Onboard 已統一 hover／forward／roundtrip／green_standoff 的位置動作；這不等於接入 Non-RL 控制器。O13 等接觸前追蹤候選仍按本元件的驗證與預設啟用狀態判定。

Traditional model-based planning, guidance, state estimation and recovery for
RM27. ASM2 names identify the aircraft and existing experiments; the research
line is **RM27 Non-RL**.

Current milestone: continuous sensor-driven navigation now completes contact,
separation, the original stable hold, then a4 cm commanded move and another
one-second hold from the exposed near-left and nominal starts. The near-left
stationary/moving pair and nominal moving protection pass the extended development evaluation. Full N1 acceptance remains
**IN_PROGRESS**: canonical four-Q coverage, complete30 ms N1-B noncontact
prefix/brake authority, held-out sources and visual reacquisition have separate
requirements. Preserve earlier no-contact, forbidden-contact, secondary-contact,
envelope and extended-hold failures.
The current [ROADMAP](.agents/docs/ROADMAP.md#n1--autonomous-handover-and-agile-contact)
records scoped milestones; the unique activity PLAN §0 owns current progress.

The named [development configuration](configs/asm2_continuous_contact_development.json)
uses incoming tangent gains 18/8 and terminal-only normal gains 36/12,
normal/slope terminal speeds .065/.08 m/s, the same
ApproachTracker for scheduled recovery, normal release 3 m/s² and a .15 m/s
retreat target with a .010 s scheduled release offset. Original defaults and scoring gates remain available. This is
synthetic-sensor development evidence, not hardware, G0 contact authority or
canonical complete-mission qualification. The registered launcher and raw
results are under `.agents/runs/n1_long_capture_01/` and
`.agents/runs/n1_long_braking_01/`, `n1_long_terminal_01/` and
`n1_long_tracking_01/`; it retains strict logging and independent
scene/runtime instrumentation. Frozen historical launch budgets remain consumed;
the new long-goal commission uses separately registered batches.

The [alignment-selection development configuration](configs/asm2_alignment_selection_development.json)
uses terminal normal gains64/16 and selects .06/.04 s alignment. Its normal-coast
heuristic couples40 ms initial application with zero interior position offsets
only when the original60 ms departure predicts extra inward bias; all original
qualification gates remain. Frozen near-left/nominal/left protection passed3/3
in `n1_long_dense_schedule_01`. The earlier selection4/4 campaign and all
failures remain distinct evidence. This does not qualify timing robustness or
held-out reliability. The36/12 fixed-alignment profile remains a comparison.

The [commanded-continuation configuration](configs/asm2_commanded_continuation_development.json)
is the14 s near-left/nominal development profile: after estimate-qualified recovery, feedback
ramps from6/4 to18/8 over .5 s and adds a bounded causal position integral
(ki12, acceleration cap .15 m/s²). The stationary and4 cm pair completed the
original8.370–9.375 s recovery and10.870–11.875 s extension hold, with8.432/8.482 mm
final goal errors and no forbidden/secondary contacts. Evidence and raw data:
`.agents/runs/n1_long_continuation_integral_01/receipt.json`. Nominal protection
also passed10.895 s with a9.890–10.895 s extension hold and7.538 mm final error;
see `.agents/runs/n1_long_integral_nominal_01/receipt.json`. This is local
estimate-driven development, not a contact-authority or continuous-geometry
certificate. Initial6/4, stronger18/8 and36/8 extended failures are preserved.

The current `hold2_v2` profile retains that feedback and adds a declared-model
joint p/v correction only after actual continuation adoption. The same fixed
configuration completed4 cm plus2 s hold from both exposed starts: nominal
11.895 s and near-left12.875 s. Matched actual goal-error peaks fell
9.779→8.146 mm and10.371→7.107 mm; estimated peaks fell13.162→8.383 mm and
12.278→7.599 mm. Original legacy/contact/separation results remain separate.
Raw evidence is in `n1_long_paired_translation_native_01` and
`n1_long_paired_translation_near_01` under `.agents/runs/`. The fixed noise
approximation is not calibrated covariance; source/frame/epoch/freshness gates
remain. This development evidence does not qualify held-out reliability,
canonical four-Q acceptance, visual reacquisition or the full30 ms G0 path.

```text
components/
├── rm27_non_rl/   # Planning, guidance, estimation, recovery and experiments
├── rm27_sim/      # Native physics, scenes, sensor simulation, scoring and replay
└── rm27_RL/       # RL training and evaluation; unchanged
```

`rm27_sim` never imports Non-RL for its shared native/sensor/replay APIs. The
Non-RL runtime consumes synthetic measurements; MuJoCo truth stays in sensor
generation and independent scoring. Existing M3 benchmark imports and historical
`rm27_sim.experiments.asm2_*` entries forward to the single canonical Non-RL
implementation. The old component path `../rm_uav_mujoco` is a compatibility
symlink for frozen evidence and RL consumers, not another implementation.

## Setup and entry points

Use the existing environment appropriate for the recorded aircraft/model. The
ASM2 research baseline uses MuJoCo 3.12.0; newer field experiments have separate
requirements. Do not upgrade a historical environment merely to install this
source layout. Install the three local packages without resolving new versions:

```bash
cd /home/shiuhou/Projects/rm27_drones
/home/shiuhou/venvs/mujoco/bin/python -m pip install --no-deps --no-build-isolation \
  -e components/rm27_sim/packages/physics \
  -e components/rm27_sim \
  -e components/rm27_non_rl
cd components/rm27_non_rl
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27_non_rl --help
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27_non_rl.asm2_estimation_replay --help
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest -q
```

The integrated entry takes explicit `--config`, `--case` and a new `--output`.
Task configs live here. Shared aircraft/target/field assets are resolved by
`rm27_sim.paths.ROOT`; sensor-generation configs stay with the simulator.
`data/` and `artifacts/` are links to shared inputs and preserved evidence, not
copies. New research outputs must use a new named directory; existing results
remain immutable. This component has not been assigned a new Git remote.
Installation is qualified for editable source checkouts. Portable wheels,
packaged model/config assets and deployment have not been qualified.

Read [SPEC](.agents/docs/SPEC.md), [DESIGN](.agents/docs/DESIGN.md) and
[ROADMAP](.agents/docs/ROADMAP.md) for the current contracts. Progress and the
remaining trial budget live only in the active plan's §0, as linked in AGENTS.

## N1-B saved non-contact navigation pair

The later N1-B two-arm navigation diagnostic is saved under
`.agents/runs/n1_b_navigation_physical_pair_01/`. Its two native trials are
exhausted; do not rerun its producer. Check its saved numerical results without
new planning or physics from the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -B \
  components/rm27_non_rl/.agents/runs/n1_b_navigation_physical_pair_01/analyze.py --check
```

`receipt.json` separates physical deviation, estimator error, parent support,
runtime cost, rejection and incomplete safe exits. Fixed-camera before/after
GIFs and the offline physical-comparison plot accompany the saved raw states.
The diagnostic did not pass the improvement or safe-exit hypothesis; it does
not authorize terminal contact or establish a G0 multi-transfer success.

## N1-A non-contact handover

The parent integration entry `rm27_exchange.non_rl_navigation` connects G0 to
the existing continuous runtime. It uses synthetic IMU/external p/v, a registered
static map and command-derived motor state; `trusted=false` and missing
calibrated uncertainty remain explicit. This entry does not run contact planning.

From the repository root, use the existing local environment. These commands
perform read-only preflight or tests, without new native integration:

```bash
env -u PYTHONHOME -u PYTHONPATH PYTHONDONTWRITEBYTECODE=1 \
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MUJOCO_GL=egl \
  /home/shiuhou/venvs/mujoco/bin/python -m rm27_exchange.non_rl_navigation \
  /tmp/n1-a-preflight.json --preflight
env -u PYTHONHOME -u PYTHONPATH PYTHONDONTWRITEBYTECODE=1 \
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MUJOCO_GL=egl \
  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python \
  -m pytest tests/contracts components/rm27_non_rl/tests -q
```

Use a new preflight filename; outputs are exclusive. Native commands used for
the registered pair were the same entry with the new output directories
`accepted_transfer --mode accept` and
`rejected_transfer_predecessor_exit --mode abort` under
`.agents/runs/n1_a_continuous/`. Their budget is exhausted; the runner rejects
additional trials. Do not edit registration to obtain extra runs.

Each saved trial contains `summary.json`, `evaluation.json`, `input_replay.json`,
raw sensor/command/exchange records, `trajectory.npz`, and fixed-camera
`replay.gif`. The offline entries below add no physics. To reproduce derived
outputs, copy the complete trial directory to
`.agents/runs/n1_a_offline_copy/accepted_transfer/` under the repository root
(outside the registered native trial directory). Remove only its copied
`evaluation.json`, `input_replay.json`, `replay.gif` and `replay_frame.png`;
retain the original evidence unchanged. The evaluator records repository-relative
provenance, so keep the scratch copy inside this checkout:

```bash
MUJOCO_GL=egl /home/shiuhou/venvs/mujoco/bin/python \
  -m rm27_exchange.non_rl_navigation_results .agents/runs/n1_a_offline_copy/accepted_transfer --render
/home/shiuhou/venvs/mujoco/bin/python \
  -m rm27_exchange.non_rl_navigation_replay .agents/runs/n1_a_offline_copy/accepted_transfer
```

Input replay checks runtime/source hashes, uses only saved synthetic sensor
packets, forbids `mj_step`, and compares every issued command. Its frozen
scheduling verifies deterministic behavior, not the online deadline. Native
logs retain the measured whole-query cost. Clearance at stored poses is sampled
evidence, not a continuous swept-body certificate. See the active plan §0 for
the scoped acceptance and unresolved capabilities; no N1-B/contact run follows
automatically.

## N1-B bounded offline planning

The follow-up entry/timing comparison is in `.agents/runs/n1_b_entry_timing/`.
It reuses the original planner with one opt-in analytical duration seed; six
registered development prefixes, fixed versus seeded timing, and three modes
consume all 36 queries. `receipt.json` is the result entry, `queries.jsonl` and
`ledger.jsonl` preserve every attempt, and `analysis.json` separates reference
eligibility, observed tracking reserve and timing. No physical adoption occurred.

From the repository root, re-read completed evidence without generating candidates:

```bash
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  -m rm27_exchange.non_rl_entry_feedback --analyze
```

The original campaign command was the same module without `--analyze`. It refuses
to overwrite or restart a registration directory. Any repeat needs a new bounded
registration; do not delete the existing evidence to rerun it. Exact producer
sources and hashes are in `experiment_sources/`. Two review corrections preserve
default zero/reverse-speed semantics and include final query bookkeeping in
timing. They have CPU regression evidence, but no new timing campaign: saved
31.185/31.209 ms observations are pre-correction lower bounds, already over 30 ms.
One diagnostic reference passes original source-profile checks; observed tracking
reserve still fails and no runtime terminal/recovery authority is established.
The existing guarded regression command below includes the focused entry tests.

`rm27_exchange.non_rl_planning` reuses the current GreenGuidance finite search
and validators against registered recorded prefixes. The shared runtime entry
is `GreenGuidance.evaluate_terminal`; the input loader reconstructs the original
parent and motor/controller history without truth or post-query measurements.
It forbids MuJoCo integrators and dispatches no terminal or recovery commands.

The local registration, single result receipt, complete ledger, failed queries
and G0 release candidate are under `.agents/runs/n1_b_offline/` in this component.
The batch stopped after two causal interventions; its unused query slot is not
an instruction to extend the experiment. Original commands, from repository root,
were as follows (historical reproduction recipe, not a request to consume more
queries or overwrite existing outputs):

```bash
env -u PYTHONHOME -u PYTHONPATH PYTHONDONTWRITEBYTECODE=1 \
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MUJOCO_GL=egl \
  /home/shiuhou/venvs/mujoco/bin/python -m rm27_exchange.non_rl_planning \
  --case n1a_first_query --output components/rm27_non_rl/.agents/runs/n1_b_offline/query_n1a.json
```

Other registered cases were `inverse_entry_query` and
`tracking_rejection_query`. `--moving-boundary` selects only the preregistered
N1-A diagnostic intervention; `--variation` names the recorded sensitivity
checks. These are new planning decisions on past inputs, not physical replays
of their resulting trajectories. Output filenames are exclusive and constrained
to the registration directory. A new reproduction campaign needs a fresh,
explicitly bounded registration; do not edit historical evidence or enlarge the
existing cap.

The affected CPU regression deliberately excludes the one native scorer test:

```bash
env -u PYTHONHOME -u PYTHONPATH PYTHONDONTWRITEBYTECODE=1 \
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MUJOCO_GL=egl \
  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python - <<'PY'
import pytest
from rm27_exchange.non_rl_planning import no_integration
with no_integration():
    raise SystemExit(pytest.main([
        'tests/contracts', 'components/rm27_non_rl/tests/test_asm2_contact.py',
        '-k', 'not test_scorer_reads_real_contact_and_rejects_unregistered_surface', '-q']))
PY
```

Parent integrator guards do not propagate into exec children. Their parse,
projection and dataclass-construction paths were separately reviewed; see the
exact scope and hashes in `affected_regression.log`. The complete Sim suite is
not part of this zero-integration test recipe.

The G0 review package is
`.agents/runs/n1_b_offline/g0_release_candidate/`. Its `README.md`, `manifest.json`,
`base_to_candidate.patch` and `test_receipt.json` provide the exact published-base
delta, provisioned raw inputs, missing fields, dependency scope and isolated
verification instructions. It is a local release candidate, not a commit or
4090 deployment; full flight dependencies are intentionally outside its scope.

### N1-B complete-query performance evidence

The current finite search reuses polynomial powers, candidate-local top-level
settings, duration-independent boundaries within each handover opportunity,
and a parent digest computed once inside the query timer. It retains
all candidates, independent checks, sample grids and original gates.
`OPENBLAS_NUM_THREADS=1` is an explicitly measured process-launch option; its
results must be reported separately from the inherited unset-thread environment.
It is not enabled globally or evidence of runtime contact authority.

Local cost/profile/reference-equivalence evidence and rollback are in
`.agents/runs/n1_b_query_cost_optimization_01/RESULTS.md`. The registered26-query
campaign is exhausted and one-shot; its `cost.py --phase` commands are recorded
reproduction history, not permission to rerun. Original30ms qualification and
Native NO-GO are retained. Current progress belongs only to the active PLAN §0.

The subsequent bounded cost-convergence experiment is recorded in
`.agents/runs/n1_b_query_cost_convergence_01/RESULTS.md`. It retains boundary
reuse but withdraws the numerical kernel that gave no consistent complete-query
benefit. All26queries are consumed; the best observed retained positive bounded
return,30.099ms, still fails30ms. Negative-case acceleration does not establish
positive-path qualification. Read-only evidence/equivalence/preservation checks
can be repeated without generating candidates or integrating physics:

```bash
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -B components/rm27_non_rl/.agents/runs/n1_b_query_cost_convergence_01/analyze.py
```

Relevant CPU checks (physical scorer test excluded; do not run native tests under
this task's zero integration allowance):

```bash
OPENBLAS_NUM_THREADS=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/contracts/test_non_rl_entry_feedback.py tests/contracts/test_non_rl_navigation.py components/rm27_non_rl/tests/test_asm2_contact.py -k 'not test_scorer_reads_real_contact_and_rejects_unregistered_surface' -q
```

Run that command from the parent workspace. This task also checked the remaining
Non-RL CPU tests with explicit integration guards, excluding the separate native
fixture-contact test; see the receipt for its exact scope and results.

### Frozen archival local-applicability replay

Read-only analysis of the registered navigation crossings is available without
calling the planner, reloading a physics model or integrating a plant:

```bash
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -B components/rm27_non_rl/.agents/runs/n1_b_local_applicability_01/analyze.py
```

The saved `RESULTS.md`, `receipt.json`, `source_exposure_audit.json` and complete
candidate ledger distinguish source-profile reference feasibility, post-query
predicted tracking margins, parent-domain coverage and original complete30ms
timing. These are exposed development recordings, not independent held-out
validation. The24-query producer is exhausted and refuses to restart; use the
analysis entry above. Runtime authority, physical adoption and recovery remain
separate qualifications. Current progress stays in the unique PLAN §0.

Navigation-support before/after evidence is separately registered under
`.agents/runs/n1_b_navigation_support_01/`. Its exhausted28-attempt budget
includes seven preserved import failures; corrected bounded calls and post-query
moving-correction diagnostics are separate. Reanalyse saved JSON only:

```bash
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -B components/rm27_non_rl/.agents/runs/n1_b_navigation_support_01/analyze.py
```

This entry makes no planner calls or physics steps. New navigation decisions
invalidate the old recorded suffix; no physical error reduction or safe exit is
inferred from reference checks. Current Non-RL exports are written to this
component's `handoff_to_chatgpt.md`; the root export belongs to concurrent work.


Earlier 2026-11-30 nominal commanded-continuation milestone: the same frozen
sensor-driven nominal controller completed contact, separation, the original
7.400–8.405 s recovery window, then a 4 cm horizontal plate-tangent command and
a second hold at9.890–10.895 s. Stationary control and4 cm variant both passed;
only displacement differed. Final target errors were7.814/7.816 mm, with no
forbidden/secondary contacts. Use
the frozen run config in that evidence directory for the original12 s
research profile; the named development configuration above now includes the
near-left conditional terminal policy and bounded integral. Evidence, raw runs, plot and diff:
`.agents/runs/n1_long_continuation_clock_01/receipt.json`. This single exposed
nominal/synthetic-source witness does not establish canonical four-Q, G0 contact
authority, robust initialization or visual reacquisition. Earlier240 s timeout
and pre-fix12 s extension FAIL remain preserved.
