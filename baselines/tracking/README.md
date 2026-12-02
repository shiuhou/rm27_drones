# Tracking baseline handoff

## Purpose

This line owns image acquisition/replay, green-marker detection/tracking and
target observations for RK3576. Plate-relative geometry remains a separately
qualified capability. It produces observations; PX4 or the mission decides how
those observations may be used for control. Root dart-interception studies are
independent historical experiments, not the current season's required task.

## Current implementation

- RK3576 is the only active onboard platform since 2026-11-11. Work in
  `components/rm27_tracking_rk3576/` (`shiuhou/rm27_tracking_rk3576`).
  Its Python import remains `rm27_tracking`.
- Historical M3C Tracking repository: `rm27/perception/vision/rm27_tracking_m3c`,
  with upstream `blademaster679/maixcam2_dart_vision`. It preserves original
  reproduction and the existing Onboard P1 Linux detector source provenance.
- PX4 retains a separately pinned historical MaixCAM2 source copy under
  `components/rm27_drone_px4/`; it is not the current RK3576 Tracking entry.
  M3C, MaixCAM2/MaixCDK and AXMODEL platform work, including later author
  updates, is [historical material](../../docs/LEGACY_COMPONENTS.md).
- Root guidance and experiment code: `rm27/experiments/dart_interception/`
  and `research/Darts/`.
- Root perception adapters: `rm27/perception/vision/`.

## Historical M3C and root experiment configuration, checks and evidence

- Tracking configurations: `rm27/perception/vision/rm27_tracking_m3c/config/`
  and root `configs/dart_interception.json`,
  `configs/isolated_red_dart.json`.
- Tracking checks: `rm27/perception/vision/rm27_tracking_m3c/tests/` and
  root `tests/test_dart_interception.py`, `tests/test_isolated_red_dart.py`.
- Evidence: the Tracking repo's local `reports/`, `recordings/` and
  `artifacts/` inputs when available, plus root `docs/DART_INTERCEPTION.md`,
  `docs/ISOLATED_RED_DART.md` and matching root artifacts.

## Verified and unresolved

- Verified: host-side detector, tracker, JSON contract and selected replay or
  simulation paths have code-level checks; the repository preserves explicit
  fail-closed output states.
- Unresolved: target geometry, camera calibration, exposure/clock semantics,
  model artifacts, real-camera timing and the final 15–25 m field campaign are
  not established by code or unlabelled frame rate.
- Keep `npu.enabled=false`, `target_geometry.pose_enabled=false` and
  `safe_for_control=false` until the required calibration and model evidence
  exists. Do not call visual or recorded tracking a complete mission result.

## Start here

For active work, read the [RK3576 Tracking README](../../components/rm27_tracking_rk3576/README.md).
For historical reproduction, read the M3C repo's `AGENTS.md`, `README.md`,
`docs/GREEN_DETECTION_PLAN_FULL180.md` and
`docs/IMPLEMENTATION_STATUS_V0.2.md`. For root mission behavior, also read
`docs/INTEGRATION.md` and the relevant dart-interception report.
