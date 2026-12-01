# VIO baseline handoff

## Purpose

This line owns Camera + IMU visual-inertial odometry, localization contracts,
calibration evidence and estimator-facing interfaces. Monocular SLAM research
is kept in its separate component; neither line owns PX4 control.

## Current implementation

- The active VIO path is `components/rm27_vio/`, targeting RK3576 only
  since 2026-11-11. The sibling worktree `/home/shiuhou/Projects/rm27_vio-m3c/`
  (`research/m3c-vio`) is retained for historical source and evidence.
- `components/rm27_slam/` owns map/relocalization research; its MaixCAM2
  monocular baseline is historical.
- Current estimator baseline: single-camera + IMU OpenVINS; SchurVINS is
  `USER_PAUSED` since 2026-11-24. Camera/IMU intake and native wrappers belong
  to VIO; system consumers are in `onboard/` and `rm27_exchange/`. Root
  `rm27/perception/` retains compatibility and historical interfaces.

## Configuration, checks and evidence

- Configurations and contracts: component `config/` or experiment inputs,
  `components/rm27_vio/rm27/perception/vision/docs/`, and root `configs/`.
- Component checks: `components/rm27_vio/tests/` and
  `components/rm27_slam/tests/`.
- Root checks: `tests/test_localization_contract.py` and related estimator and
  deployment checks.
- Evidence: VIO/SLAM component reports and root `artifacts/slam-*` or
  estimator-related run directories when their metadata is present.

## Verified and unresolved

- Verified: software contracts, synthetic/replay paths and selected estimator
  interfaces have explicit tests and reports.
- Historical VIO-P/S0 outcomes retain their original input-quality gates.
  Current PC Camera/IMU and RK3576 EuRoC recorded-input runs have separate
  evidence in the component ROADMAP. Real sensor synchronization, matching
  calibration and live VIO are not qualified; the native OpenVINS-to-common-body
  adapter remains `INVALID`. Replay or synthetic pose does not prove flight.
- Preserve timestamps, frames, calibration provenance, scale semantics and
  backend state. Never silently restore the archived SLAM fallback to VIO main.

## Start here

Read [VIO AGENTS](../../components/rm27_vio/AGENTS.md), its current
SPEC/DESIGN/ROADMAP and Camera/IMU contract. For map/relocalization work, start
at [SLAM README](../../components/rm27_slam/README.md) and its current status.
The components' older HANDOFF files preserve historical platform evidence;
they do not select the active task or authorize a new experiment.
