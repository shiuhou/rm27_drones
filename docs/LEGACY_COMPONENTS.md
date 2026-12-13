# Legacy and source-only components

## Historical experiments and retained compatibility paths

| ID | Disposition | Scope and reason |
|---|---|---|
| H01 | Archived in place | [RMUC2026 archive](archive/rmuc2026/README.md) covers the 180 g experiments, settings, SHA-256 inventory and verification. Source snapshots and the onboard transport test rely on original paths. |
| H02 | Historical entry points | S0 and staging-route instructions are in the [historical guide](archive/rmuc2026/guide.md). Keep `batch_micro_flight.py` for `tests/test_batch_micro_flight.py` and `analyze_route.py` for recorded routes including compressed logs. Sim owns the shared implementations. |
| H03 | Historical visualization | [Concept mission](CONCEPT_MISSION.md) uses `rm27/experiments/concept_mission.py` and the local `artifacts/dart-interception-aligned-20261009-v1/model.mjb`. Its kinematic animation provides no flight evidence. Keep the script and its source asset together by reference. |
| H04 | Existing archives | [M600 SITL scripts](../rm27/experiments/legacy_sitl/README.md) and [M0–M4](../rm27/simulation/legacy/README.md) have separate origins. The latter is an independent Git checkout. Neither belongs in the RMUC2026 source snapshot. |
| H05 | Keep available | The [Gazebo truth adapter](../rm27/perception/gazebo/README.md) is imported by `tests/test_visual_guidance.py` and included by `deploy/prepare_vision_review.py`. The [contact probe](CALIBRATION_WORKFLOW.md) still has a calibration workflow and `tests/test_contact_metrics.py` coverage. |

## Historical M3C / MaixCAM2 / AXMODEL material — 2026-11-23

The user classifies this platform material as historical. Retain source,
models, raw data, calibration, commands, failures and reproduction paths in
place. Later MaixCAM2 upstream changes are also reference material, not a
current RM27 development, deployment or waiting dependency.

| Historical material | Preserved location |
|---|---|
| M3C / MaixCAM2 / MaixCDK vision source, SDK tools, configuration and board results | `rm27/perception/vision/rm27_tracking_m3c/` |
| PX4's separately pinned MaixCAM2 source copy | `components/rm27_drone_px4/rm27/perception/vision/maixcam2_dart_vision/` |
| Compiled AXMODEL offline replay, input diagnosis and original results | `components/rm27_drone_px4/docs/PX4_GREEN_REPLAY.md`; original tools/models/artifacts retain their recorded locations |
| M3C / OS04A10 localization starter and VSL platform procedures / reports | `rm27/perception/vision/M3C_OS04A10_SLAM_实验起步包_v1/`, platform documents under `rm27/perception/vision/docs/` and corresponding component archives |
| M3C VIO branch and evidence | `../rm27_vio-m3c/`, branch `research/m3c-vio` |
| M3C / MaixCAM2 schematic and mechanical references | `data/hardware/maixcam2_m3cboard/`; shared alias `data/shared_m3c_board/` |

Current vision work starts at [RK3576 Tracking](../components/rm27_tracking_rk3576/README.md)
and [Onboard](../onboard/README.md), with [PX4](../components/rm27_drone_px4/README.md)
owning firmware interfaces. The portable Linux detector already owned by
RK3576 retains its historical provenance and current verification; its ancestry
does not retire it. Shared real-camera clips with unknown platform provenance
remain general fixtures under `data/shared_vision/`, not relabeled as M3C data.
Frozen contracts and source locks keep their original identities.

## Other legacy and source-only components

The following directories share the RM27 research goal but are not current
root runtime code:

- `/home/shiuhou/Projects/archive/nested_legacy_workspaces_20261016/rm27_drones_legacy/rm_uav_lab/` contains the former PX4 and older RM27
  scenes: earlier simulator and controller experiments with different vehicle
  and frame assumptions.
- `rm27/simulation/legacy/mujoco_uav`: M0–M4 standalone MuJoCo experiments and
  their own tests.
- The former `rm_uav_lab_m600/visual_guidance` checkout supplied the migrated
  Python guidance interface. Its source commit is recorded in
  `docs/MIGRATION_PROVENANCE.md`; the old checkout has been removed and is not a
  runtime entry.
- `rm27/perception/vision/rm27_tracking_m3c`: historical C++/MaixCDK vision
  source and reproduction checkout. Its source identities and `TargetEstimate`
  schema provenance remain available; active Linux detector ownership is in
  `components/rm27_tracking_rk3576/detector/`.
- The former `rm_uav_lab_m600/maixcam2_dart` checkout is superseded by the
  canonical nested checkout under `rm27/perception/vision/`; its source commit
  is retained in the provenance table. Do not recreate it as a second vision
  entry point.
- `rm27/experiments/legacy_sitl/` and the old Gazebo visual benchmarks:
  standalone SITL/Gazebo mission runners with their own world and vehicle
  assumptions; current root missions use `rm27.autopilot` and
  `rm27.experiments`.

The M3C/MaixCAM2/AXMODEL material above is retained in place; this classification
does not authorize deleting, moving or resuming it. Other legacy directories
may be removed from the working tree only after the root
implementation has a reproducible comparison run and the source commit is
recorded in `docs/MIGRATION_PROVENANCE.md`. Their historical reports do not
become current RM27 evidence through migration.
