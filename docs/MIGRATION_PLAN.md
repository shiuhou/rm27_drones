# RM27 migration boundaries

This document records the repository organization after the local Sim/Non-RL
separation. The earlier root-only migration plan is historical; it does not
require moving component algorithms or board runtime back into `rm27/`.
Current ownership is maintained in [REPOSITORY_MAP](REPOSITORY_MAP.md) and
[DESIGN](../.agents/docs/DESIGN.md).

- `components/rm27_sim/`: shared physics, scene/asset composition, sensors and replay.
- `components/rm27_non_rl/` and `components/rm27_RL/`: their own planning/control and policy algorithms.
- `rm27_exchange/`: shared contract adaptation, offline conformance and handover integration.
- `onboard/` and the VIO/SLAM/Tracking/PX4 components: board runtime and their respective interfaces.
- `rm27/`: root integrations, retained experiments and compatibility entry points.

The old `components/rm_uav_mujoco` symlink and delegated root imports remain
for actual callers, historical evidence and frozen source locks. They are not
second implementations. Remove a compatibility path only after its callers
and reproduction dependencies have been explicitly retired and verified.

Any future migration must preserve source identity, imports, configuration
paths, external asset provisioning and relevant regression behavior. Raw CAD
stays under `data/references/cad_raw/`, logs under `data/flight_logs/data/`, and
retired workspaces under `/home/shiuhou/Projects/archive/`. No move or new
migration task is authorized by this document.

Source commits are recorded in [MIGRATION_PROVENANCE](MIGRATION_PROVENANCE.md).
A code move cannot transfer a G1, PX4, camera or old-scene result to another model.
