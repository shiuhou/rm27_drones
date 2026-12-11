# RM27 repository instructions

## Project work entry

Use [engineering.md](.agents/docs/engineering.md) for the shared engineering
method. Before changing behavior, read the relevant
[SPEC](.agents/docs/SPEC.md) requirements and acceptance criteria; use
[DESIGN](.agents/docs/DESIGN.md) for ownership and interfaces, and
[ROADMAP](.agents/docs/ROADMAP.md) for milestones and dependencies.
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

For repository stewardship, use the shared `$repository-steward` skill and the
[root stewardship index](.agents/docs/REPOSITORY_STEWARDSHIP.md).

`rm27/` and `rm27_exchange/` own integration code and compatibility entry points;
shared simulation implementation belongs to `components/rm27_sim/`.
`onboard/src/` and `onboard/python/` own board runtime. Verification stays in
`tests/` (including `tests/onboard/`).
For board runtime work, follow [Onboard AGENTS](onboard/AGENTS.md).

## RK3576-only onboard direction (2026-11-11)

The user retired M3C and ended the parallel M3C/RK3576 research plan.
All new RM27 onboard development, deployment and platform acceptance target
RK3576. VIO belongs to `components/rm27_vio/`, Tracking to
`components/rm27_tracking_rk3576/`, and system runtime to `onboard/`.
M3C worktrees, hardware references, calibration and results are historical.
Preserve their source, data and reproduction paths; do not resume M3C deployment
or treat its measurements as RK3576 evidence.
See [the platform decision](docs/INTEGRATION.md#platform-decision--2026-11-11).

User clarification (2026-11-23): M3C, MaixCAM2/MaixCDK and AXMODEL platform
content is historical reference material, including later upstream updates.
Keep its source, models, commands, measurements and reproduction paths;
do not treat it as current development, deployment or a dependency to wait for.
The current RK3576 Linux detector retains its documented source provenance
and separately verified interfaces. See [historical inventory](docs/LEGACY_COMPONENTS.md).

## RK3576 reference documents

For hardware or deployment work, first read `docs/REAL_HARDWARE.md`, section
"RK3576 vendor references (DDR5 only)". User-supplied manuals are local in
`RK3576/`; use only the LPDDR5 CV00 / MV12 documents, not LPDDR4 variants.
The reference selection does not establish the installed board revision or
qualify its hardware/data chain. Report missing references rather than guessing.

## Research positioning (user clarification, 2026-11-13)

RM27 studies robotics and autonomous systems through UAV visual perception and
autonomous flight simulation. "Target contact plate" (contact surface) is the
project's physical interaction surface; the contact task studies a prescribed
relative attitude, contact, separation and recovery. Use the
[research positioning and terminology](docs/INTEGRATION.md#research-positioning)
when describing project intent, and retain the actual task behavior, experiment
permissions and measured results alongside benchmark-source context.

Use functional names in current research descriptions: contact-test structure
for the scene's `base` key, contact-evaluation module for `hit_module`, and
target contact plate for legacy `armor_plate` identifiers. These describe the
user's research objects; names alone do not establish task intent or measured
capability. Preserve source asset names, quotations, identifiers and historical
evidence. The terminology table in the linked document is authoritative for
current prose.

## PDF-aligned current scope (2026-10-30)

Research source: `RM27 无人机组开发文档 (2).pdf`, SHA-256
`d4526f85248623ada0a7c64e120184c8b6838dae215593ea034ee6e8825c437e`.
The current research goal is for a UAV to identify a fixed target contact plate
through vision, then make controlled contact with a designated underside pad at a
prescribed attitude relative to the plate. The mission includes separation,
recovery of stable flight and state estimation, and visual reacquisition for
repeated contact in one sortie.
The current platform decision is above; complete RK3576 integration remains unqualified.
Return-to-dock and precision landing below belong to historical baselines, not the
new season's mandatory deliverables. Traditional/RL allocation remains a research
choice. Detailed algorithms/hardware tasks are scheduled separately by the user.

Component responsibility: Cross-repository goals, contract ownership, version manifests, interface tests and owned target adapters. Simulation execution belongs to rm27_sim; carrier/power and dock work are coordinated here.

The 2026-10-30 cross-repo interface batch was synthetic/offline only. Its results
do not qualify firmware, hardware or flight. Later Phase 4, G0, N1 and onboard
work have separate scopes and evidence in the [ROADMAP](.agents/docs/ROADMAP.md).
Follow the current user authorization and owning task; historical batch limits
are not a new task authorization. The root coordinates cross-repo plans and the
derived overview; component contracts remain self-contained.

These instructions apply to work from the repository root. A more specific
`AGENTS.md` inside a nested repository takes precedence for files in that tree.

## Task-specific references

For cross-component state, dynamics, geometry, control, evaluation or feasibility
definitions, read the [six shared contract drafts](.agents/docs/contracts/README.md).
The Phase 1.1 documents and Phase 2 schemas remain `0.1.0-draft / PROPOSED`;
[D1–D4](.agents/docs/contracts/PHASE3D_DECISIONS.md) are ACCEPTED. Approved
[Phase 4 offline adapters](.agents/docs/PHASE4_OFFLINE.md) and
[G0](.agents/docs/G0_HANDOVER.md) have scoped conformance evidence. The frozen
Phase 1.1 index records its historical review, not the current implementation
milestone. Do not infer runtime or full-mission compatibility from offline tests.

For onboard runtime and RK3576 deployment, start at [onboard/AGENTS.md](onboard/AGENTS.md).

The user-designated cross-repository progress overview is `report.md`. Keep it
self-contained for sharing with ChatGPT. When a task changes a component
milestone, acceptance result, blocker, ownership, baseline or publication state,
update the relevant overview section, snapshot date and evidence/version
references before handoff. Preserve failures and distinguish documented results,
results checked in the current task, assumptions and unknowns. Do not create
numbered overview copies. Detailed task progress remains in the owning repo's
activity plan §0; requirements and acceptance remain in their existing sources.
This overview is a derived snapshot, not a second task plan or specification.
For standalone component work without access to this root, report that the
overview needs synchronization rather than claiming it was updated.

The user also requires one fixed ChatGPT export at
[`handoff_to_chatgpt.md`](handoff_to_chatgpt.md). At each task completion,
overwrite this file with a self-contained handoff for ChatGPT: the task and
research context, actual changes, evidence and quantitative results, failures,
unverified capabilities, remaining limits, authorization boundaries and the
next decision. Include source/evidence paths for traceability, but write enough
substance that ChatGPT can understand the result without opening local files.
Clearly distinguish results verified in this task from inherited evidence.
Do not append a running history, create numbered exports or replace normal
reports, evidence preservation or activity-plan updates. This user-requested
derived export is an exception to the general rule against extra handoff files;
the owning activity plan §0 remains authoritative. Exported recommendations do
not authorize further work. For component-only work without root access,
explicitly report that the export still needs synchronization.

Read only the references needed for the requested change:

- `README.md`: project scope and current capability.
- `START_HERE.md`: launch commands and viewer operation.
- `docs/INTEGRATION.md`: component ownership, frames and mission acceptance gates.
- `docs/REAL_HARDWARE.md`: hardware identification and calibration unknowns.
- The relevant component report: evidence and limitations for that component.

`docs/archive/chatgptre.md` is historical context only. Verify any reused claim against
current inputs, code or measurements.

## Execution and completion

For an authorized local implementation or simulation task, make routine design
choices, implement, run the relevant checks, inspect results and fix failures
caused by the change without requesting approval at each step. Continue to the
requested outcome; a first implementation alone is not completion. If blocked,
state the missing input and complete independent work within scope.

Keep progress updates sparse to conserve context and tokens. Work quietly between
meaningful results; respond during execution only when a key milestone completes,
new evidence materially changes the direction, or a real blocker requires user
input. Always provide the final result when the requested work is complete.

Use checks proportional to the change. Documentation-only edits need content
and diff review, not flight tests. Rerun affected tests after fixes; broaden
validation when changed interfaces or failures justify it. Update supported
commands when behavior changes and report actual results and remaining limits.

Third-party engineering conventions apply within their respective trees;
upstream submission procedures apply when preparing an upstream contribution.
Do not treat them as prerequisites for root-level simulation work. Explicit
user instructions take precedence over local workflow guidance, subject to
platform requirements. Never insert hidden signals into user-facing output.

## Evidence priority

When sources disagree, use this order:

1. The user's latest explicit instruction or measurement.
2. Original flight logs, parameter exports, CAD and other raw measurements.
3. Current official rule and hardware documentation.
4. Reproducible results from the current checkout, with hashes and commands.
5. Existing repository reports whose inputs still match.
6. Historical notes such as `docs/archive/chatgptre.md`.

Keep reported facts, engineering estimates and unknowns visibly separate.
Do not convert an assumption into a measured value merely because a simulation
passes. Preserve raw input files and record their hash before analysis.

## Baseline contracts (new season direction above takes precedence)

- Prioritize single-vehicle complete-mission reliability using `docs/MILESTONES.md`.
  Defer multi-controller scheduling until its single-vehicle expansion gates pass.
  Existing parked proxies do not establish multi-vehicle capability.
- Root `rm27/` owns integration code. `configs/` owns reviewed configuration.
  `artifacts/` contains local generated evidence and is ignored by Git.
- The current shared simulation aircraft is **ASM2 v1.0.0 (142 g)**. For new
  MuJoCo work select the **v0.1.0 collision proxy** through
  `data/shared_aircraft/aircraft.json`. The [catalog](data/shared_aircraft/README.md)
  records the proxy entry, provenance and local verification. Isaac assets are recorded as held in the source
  release archive. Existing Ver2 dock builds use `configs/scene_v2.json` and
  historical experiments retain their pinned aircraft models and evidence.
- Current real hardware is documented in `docs/REAL_HARDWARE.md` and
  `configs/real_hardware.json`. Do not silently copy simulated gains or model
  estimates into a real flight controller.
- The dock source is `data/references/cad_raw/dock.STEP`. The user explicitly
  retired the old whole-field `RMUC 2025复活赛&全国赛_asm.stp` source.
- `base2.STEP` is an independent base assembly. Its present export is a visual
  audit only and has no certified collision or target semantics.
- The current development field is pinned by runtime hashes in `configs/field.json`;
  `configs/scene_v2.json` is the default Ver2 scene. `configs/scene.json` retains
  the historical 180 g / RMUC2026 setup for explicit legacy builds. Do not edit
  the upstream field model to add RM27 objects; compose them at the root layer.
- Preserve the frozen G1 ArduPilot–MuJoCo baseline and its claims. New vehicle,
  field or controller results require separate evidence.

## Verification and reporting

Use `/home/shiuhou/venvs/mujoco/bin/python` (MuJoCo 3.12.0) for the retained
local checks. Sim's separate 3.17.0 installation profile is not this environment;
preserve each run's version and MJB identity. The routine root test command is:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest tests -q
```

Use a new artifact directory for each build or run. Never infer success from a
directory name; read `summary.json` and require `passed: true`. Report whether
a result is headless, live-view, closed-loop SITL or recorded-input replay.
Exact replay of recorded motor commands establishes deterministic physics for
those inputs; it does not prove that separate asynchronous closed-loop flights
will be identical.

Simulation precision return currently uses MuJoCo truth. Do not describe its
millimetre landing result as camera, optical-flow, GPS or real-aircraft accuracy.
Do not claim that visual-only field or base geometry has physical collision.

## Real-flight data

Treat real `.BIN` logs and parameter files as read-only evidence. Initial log
analysis may identify calibration candidates but must not write parameters to
hardware. Hardware actuation, firmware flashing and real-flight parameter
changes require a separately explicit user instruction.

For each real flight, retain the original `.BIN`, full parameter export, firmware
and board information, takeoff mass, battery, propeller, sensor variant, flight
mode, environment and a short maneuver description. Document which values are
directly observed, inferred or still unidentifiable.

## Workspace hygiene

This is a root repository containing independently versioned components and
local raw assets. Do not reset, clean, relocate or rewrite unrelated changes.
Do not vendor large CAD, logs, generated meshes or virtual environments into
Git unless the user explicitly changes that policy. Check nested repository
status separately before claiming it is clean or unchanged.

## Repository engineering standard

The repository-wide engineering method is maintained in
[`.agents/docs/engineering.md`](.agents/docs/engineering.md). Read and apply it
for every task in this repository, including diagnosis, implementation,
verification, cleanup and delivery. It governs engineering process and evidence
handling; it does not replace product requirements, component contracts,
architecture, safety limits or explicit user instructions. When these sources
address the same point, follow the user's latest explicit instruction, then the
applicable repository/component contract, then this engineering standard.

The independent repositories under `components/` carry a synchronized copy of
the common standard at `.agents/docs/engineering.md`, because each submodule
must remain usable when cloned on its own. Their `AGENTS.md` files are local
adapters: they define ownership, commands, evidence boundaries and safety
limits for that component. Do not duplicate component requirements in the
common file. The parent repository owns cross-component integration and
gitlink pins; it does not override upstream vendor repositories nested below a
component. A change to the common standard must be synchronized across the
independent component repositories before updating their parent gitlinks.

Only `.agents/docs/` is tracked under `.agents/`. Keep plans, run records and
other local state under `.agents/plans/` or `.agents/runs/`; those paths are
ignored and must not be treated as formal project requirements.

## RM27 Non-RL and shared simulation ownership (2026-11-13)

The research line is formally **RM27 Non-RL**. Traditional ASM2 planning,
guidance, state estimation and recovery belong to `components/rm27_non_rl/`.
It is a parent-owned local component; no independent remote, repository or
branch has been assigned. Shared native physics, scenes, synthetic sensing and
replay belong to the existing simulator repository at `components/rm27_sim/`.
RL training and evaluation remain in `components/rm27_RL/`.

Aircraft models, fields, props, collision geometry, mass/inertia metadata and
scene asset selection are maintained through `components/rm27_sim/`. Non-RL
and RL consume shared Sim interfaces and asset configuration; do not maintain
independent current-model or field copies in those consumers. Registered external
MJCF repositories remain asset dependencies; preserve frozen evidence and baselines.

Follow each component's local AGENTS.md and README. Shared simulation must not
depend on Non-RL or RL algorithms. Preserve existing root compatibility callers.
`components/rm_uav_mujoco` is a legacy symlink to `rm27_sim`, retained for frozen
RL/evidence/source-lock paths; it is not another implementation or research line.
Historical evidence and interface source locks keep their original contents.
The layout migration does not qualify a new contact/recovery trajectory or
authorize simulations, hardware, training, commits or pushes beyond the task.


## Shared real-camera test videos

Read `data/shared_vision/README.md` and its linked manifest before using the
shared real-camera MP4 fixtures. This local relative link points to the RM27
integration workspace's `data/vision/` catalog; raw videos are not bundled in
Git clones. Keep inputs unchanged and derived results in this repo's ignored
artifacts. Encoded video alone is not synchronized Camera+IMU VIO or verified
sensor/exposure timing evidence. If the link/data is absent, obtain or relink
the shared dataset instead of inventing missing provenance.

## Shared M3C and MaixCAM2 board references

For M3C/MaixCAM2 carrier, wiring or mechanical reference work, read
`data/shared_m3c_board/README.md` and `data/shared_m3c_board/manifest.json`;
source files are under `data/shared_m3c_board/raw/`. This relative local link
resolves to the integration repo's single hardware reference collection. Match
378C/379C/3.0 documents to the actual board; filenames do not verify installed
revision, IMU wiring or camera synchronization. Keep sources unchanged and
derivatives in this repo's artifacts. Standalone clones need the payloads and a
new local link; report missing data.
