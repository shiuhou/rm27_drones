# Repository map

This repository is one RM27 research project. The root coordinates component
interfaces and evidence; simulation executes in Sim and board runtime in Onboard.
The directories retain separate algorithm, source and result identities. This map is an orientation
guide, not a statement that the working tree is clean.

## Current Non-RL / Sim / RL ownership — 2026-11-13

**RM27 Non-RL** is the formal traditional research-line name.
`components/rm27_non_rl/` owns planning, guidance, estimation and recovery;
it is currently parent-owned, with no independent remote or branch assigned.
`components/rm27_sim/` is the existing shared simulator repository and owns native
physics/scoring, scenes, synthetic sensing and replay. `components/rm27_RL/`
continues to own training and evaluation without migration changes.
The old `components/rm_uav_mujoco` is a compatibility symlink to `rm27_sim`,
retained for immutable evidence, RL references and frozen interface source locks.
Historical names below remain valid reproduction paths.

M3C, MaixCAM2/MaixCDK and AXMODEL platform content is classified as
[historical material](LEGACY_COMPONENTS.md) (user clarification, 2026-11-23).
Preserve its paths and source locks; active RK3576 work does not wait for that
upstream or use its board measurements as current qualification.

| Path | Responsibility | Owner | Independent Git repository | Movable? |
|---|---|---|---|---|
| `rm27/` | Root integrations and retained experiments; migrated scene/simulation modules delegate to Sim | RM27 root | No | Yes, only with package/import updates |
| `rm27_exchange/` | Shared Contract adapters, offline conformance, handover and Non-RL integration orchestration | RM27 root | No | Preserve frozen contracts, registrations and source locks |
| `onboard/` | C++ and Python board runtime, fail-closed data/control gates and PC first-flight preparation | RM27 root | No | Follow Onboard AGENTS; hardware qualifications remain separate |
| `baselines/` | Four development entry points: RL, PX4, VIO and Tracking | RM27 root | No | Documentation boundary; migrate code only with verified import/config updates |
| `components/` | Project components, including independent repositories and parent-owned Non-RL | RM27 root | Most children; Non-RL is currently parent-owned | Preserve gitlinks, source identities and compatibility paths during migration |
| `components/rm27_non_rl/` | RM27 Non-RL traditional planning, guidance, estimation and recovery | RM27 root | No independent repository or remote assigned | Follow component contracts and preserve experiment provenance |
| `components/rm27_sim/` | Shared native physics/scorer, scenes, synthetic sensors and replay | `shiuhou/rm27_sim` | Yes; existing simulator relocated locally | Old `rm_uav_mujoco` alias retained for frozen callers |
| `components/rm27_tracking_rk3576/` | Acquisition, preprocessing, recording/replay and the Linux green-marker detector/tracker in `detector/` | `shiuhou/rm27_tracking_rk3576` | Yes; rename and selected source published in the 2026-11-26 main delivery | Keep separate from third-party MaixCAM2 and the frozen six-worker interface profile |
| `rm27/perception/vision/rm27_tracking_m3c/` | Historical M3C vision source and reproduction, including provenance of the existing P1 Linux detector | `blademaster679/maixcam2_dart_vision` | Yes; third-party upstream retained | Preserve original P1 provenance, M3C reproduction and historical evidence |
| `../rm27_vio-m3c/` | Historical M3C VIO worktree, branch `research/m3c-vio` | `shiuhou/rm27_vio` | Linked worktree, not a separate repo | Keep for evidence; active VIO is `components/rm27_vio/` |
| `configs/` | Reviewed scene, vehicle, target, hardware and experiment configuration | RM27 root | No | Yes, with config path updates |
| `components/rm_mjcf/` | Versioned MuJoCo aircraft/field assets, including ASM2 and historical Ver2; conversion and model checks belong to Sim | `CosmosMount/rm_mjcf` submodule | Yes | Keep the pinned parent revision and update root config references when assets move |
| `tests/` | Root unit and integration tests | RM27 root | No | Yes, with test/config path updates |
| `docs/` | Current contracts, reports, milestones and historical archive | RM27 root | No | Yes |
| `rm27/perception/` | Root target/guidance interfaces, synthetic producers and historical integrations; current VIO/SLAM/Tracking algorithms stay in components | RM27 root | No | Yes, with import updates |
| `data/references/cad_raw/` | Raw STEP/SLDASM inputs used by reviewed integration configs | RM27 root | No | Yes, preserve hashes and update config paths |
| `data/flight_logs/data/` | Read-only historical and real-flight logs, grouped by source | RM27 root | No | Yes, preserve original files and hashes |
| `data/hardware/maixcam2_m3cboard/` | Shared M3C/MaixCAM2 schematic and mechanical references, SHA-256 catalog; ten local checkouts expose `data/shared_m3c_board/` | RM27 root shared-data owner | Metadata only; raw PDF/CAD are local inputs | Preserve original bytes and board-revision distinctions; source alias remains available |
| `data/hardware/rk3576_carrier_v0/` | RK3576 V0 schematic and two PCB CAD screenshots; original-source and SHA-256 catalog | RM27 root shared-data owner | Metadata only; raw PDF/JPEG are local inputs | Preserve original bytes; known drawing discrepancies deferred by user, hardware remains unqualified |
| `data/vision/` | Shared real-camera MP4 catalog and SHA-256 manifest; raw payloads ignored; each active RM27 research checkout exposes `data/shared_vision/` | RM27 root shared-data owner | Metadata only; videos are local external inputs | Preserve original bytes, provenance and aliases; keep derived results in consumer artifacts |
| `/home/shiuhou/Projects/archive/nested_legacy_workspaces_20261016/rm27_drones_legacy/` | Archived PX4, old RM27 and standalone ArduPilot reference workspace | Historical/reference owner | Contains independent repositories | Archive only; not a current runtime path |
| `/home/shiuhou/Projects/archive/nested_legacy_workspaces_20261016/rm27_drones_slam*/` | Archived SLAM worktree snapshots | Historical/reference owner | Independent snapshots | Archive only; use `components/rm27_slam` or `components/rm27_vio` |
| `research/astra/` | Observation-only terminal-guidance research | Astra research | No | Yes, as a whole research package |
| `research/se3_radio_starter/` | SE3 controller, MuJoCo and radio-input reproduction package | SE3 research | No | Yes, as a whole research package |
| `rm27/perception/vision/` | Integration / compatibility interfaces and historical M3C/OS04A10 / MaixCAM2 material; current Linux detector is in RK3576 Tracking | RM27 perception | Contains historical `rm27_tracking_m3c` Git checkout | Preserve original source and reproduction paths |
| `rm27/autopilot/vendor/` | External ArduPilot and Gazebo plugin checkouts used by the root launchers | RM27 autopilot | Yes, Git submodules | Move only with `.gitmodules` and launcher path updates |
| `rm27/autopilot/baselines/` | Frozen G1 ArduPilot–MuJoCo baseline and its historical evidence | RM27 autopilot | Yes, Git submodule | Keep pinned; do not mix with the current vehicle model |
| `rm27/simulation/field/` | Pinned upstream battlefield model used by `configs/scene.json` | RM27 simulation | Yes, Git submodule | Move only with scene and asset path updates |
| `rm27/simulation/legacy/` | Source-only M0–M4 simulator and older controller experiments | Historical/reference owner | Yes, Git submodule | Keep isolated from current simulation interfaces |
| [RMUC2026 archive](archive/rmuc2026/README.md) | Frozen 180 g experiments, settings, historical commands and regression references | RM27 root | Uses Sim and the 2026 field | Keep `rm27/experiments/aggressive_contact/` in place for imports and evidence |
| `rm27/experiments/legacy_sitl/` | Historical direct pymavlink mission scripts moved from the M600 lab | RM27 experiments | No | Yes, as an archive; do not use as current mission entry |
| `data/` | Local references, read-only flight logs and patches grouped by type | RM27 root | No | Keep grouped by type; preserve originals and hashes |
| `artifacts/` | Ignored generated models, renders, trajectories and reports; currently contains many experiment output directories | RM27 root | No | Do not delete or bulk-move; classify outputs first |

## Ownership rule

Change behavior in its owning component: shared physics/scene/scorer in Sim,
planning/control in Non-RL, policies in RL, and VIO/SLAM/Tracking/PX4 in their
components. Root exchange belongs in `rm27_exchange/`, board runtime in
`onboard/`, with root configurations, tests and documentation in their existing locations.
Research packages remain separate when they are independent studies. [RK3576 is the sole active onboard platform](INTEGRATION.md#platform-decision--2026-11-11).
Historical M3C/OS04A10 calibration, SLAM and recognition references remain in
`rm27/perception/vision/`.
`rm27/perception/camera/` documents the producer boundary; it is not a separate
research project. Third-party source and
historical results keep their original version boundaries.

## Safe reorganization order

1. Update this map and the directory READMEs.
2. Make output paths configurable and index existing artifacts.
3. Change code only in its owning module with tests and provenance; do not migrate component algorithms back into `rm27/`.
4. Move or archive old workspaces only after commands and submodule paths pass.

Current migration boundaries and retained compatibility obligations are maintained in
[`MIGRATION_PLAN.md`](MIGRATION_PLAN.md).

## Current navigation (reconciled 2026-11-26)

- **Work here first:** the owning component or `onboard/`; use `rm27_exchange/`
  for cross-component exchange, root `configs/`, `tests/` and `docs/` for integration.
  Model identity comes from `data/shared_aircraft/aircraft.json`, not a directory name.
- **Project-level submodules:** `components/rm27_slam`,
  `components/rm27_vio`, `components/rm27_RL`, `components/rm27_drone_px4`,
  `components/rm27_sim` and `components/rm_mjcf` mirror the independent
  GitHub repositories used by the integration layer. Their pinned commits are
  recorded by the parent repository.
- **Published vision delivery (2026-11-26):** root `40ebadf` main pins Tracking
  `8ac514f` and VIO `d78e3ab`; the Tracking rename is included. These are saved
  publication identities, not a claim that dirty local checkouts were switched.
  Review snapshots remain historical; Python imports remain `rm27_tracking`.
  Entry: [VISION_REVIEW](VISION_REVIEW.md); receipt: `.agents/runs/vision_delivery/main-publication.json`.
- **Generated evidence:** `artifacts/` is ignored by Git. The artifact index is a
  dated inventory, not a live directory count. Names alone do not establish which
  runs are disposable; read each run's metadata before removal. See the
  [read-only artifact index](ARTIFACT_INDEX.md).
- **Historical or independent workspaces:** `rm27_drones_legacy/` is preserved
  under `/home/shiuhou/Projects/archive/nested_legacy_workspaces_20261016/`. Retired worktrees and mixed VIO experiments are now
  under `/home/shiuhou/Projects/archive/` and are outside this repository.
- **Working-tree state:** there are existing root modifications and untracked
  files. Any future cleanup must distinguish those from changes made by the
  cleanup task.

### Root-level files

- `README.md`, `START_HERE.md` and `AGENTS.md` are navigation and operating
  rules.
- `requirements-integration.txt` and `requirements-contact-research.txt` are
  environment inputs; keep them at the root because commands reference them.
- `artifacts/_local/MUJOCO_LOG.TXT` is a local GLFW diagnostic log, not a project
  specification or test result.
- `artifacts/_local/pelican_bicycle.html` is a standalone local visual artifact
  and is not part of the RM27 runtime or documentation path.

Do not infer a clean repository from this map. Check root and nested Git status
separately before moving or deleting anything.

## Onboard / Non-RL 雙向入口

跨線閱讀、可復用符號、實際調用與驗證邊界統一見 [協作索引](INTEGRATION.md#onboard-non-rl-cooperation)。本地活動計畫／raw artifacts 可能未隨工作樹提供，不能把文件引用當成已取得原始證據。
