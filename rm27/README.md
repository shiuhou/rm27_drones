# RM27 integration and compatibility package

[Tracking 0.4 與 ASM2 工作站重建](../deploy/vision_lab/README.md) · [T28 和 T29 的共用感測與離線驗收](../rm27/experiments/vision_lab/README.md)

Shared simulation, scene composition, SITL adapters and viewers live in
[`components/rm27_sim/rm27_sim/`](../components/rm27_sim/rm27_sim/).
Start simulation work in that repo with `python -m rm27_sim --help`;
its README documents external asset setup. `components/rm_uav_mujoco` is a
compatibility symlink to that same repository, retained for source-locked callers.

Existing `python -m rm27` and migrated submodule imports delegate to one
implementation; do not add simulation code to the wrappers. Non-RL algorithms
belong to `components/rm27_non_rl/`, RL to `components/rm27_RL/`, cross-component
exchange to `rm27_exchange/`, and board runtime to `onboard/`.
Remaining root research and non-simulation integrations retain their own scope.

Root config symlinks preserve existing paths while the simulator owns the
corresponding files. Raw measurements and historical artifacts retain their
locations. No migration changes the meaning of existing flight evidence.
