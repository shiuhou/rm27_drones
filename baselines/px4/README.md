# PX4 baseline handoff

## Purpose

This line owns firmware-facing simulation, PX4 migration and closed-loop SITL
integration. It does not turn SITL or MuJoCo results into real-aircraft
calibration or flight qualification.

## Current implementation

- Primary repository: `components/rm27_drone_px4/`. The published migration
  branch is historical; inspect the actual checkout branch before work.
- Current shared simulator and simulation execution: `components/rm27_sim/`.
  `rm27/autopilot/`, `rm27/integration/` and root launchers retain historical
  integration/compatibility entry points. The independent FF1 mission is in
  `onboard/`; it is separate from the P0/P1 receive-only monitor.
- PX4's nested `rm27/perception/vision/maixcam2_dart_vision` source and AXMODEL
  replay are [historical material](../../docs/LEGACY_COMPONENTS.md).
  Current Linux vision belongs to `components/rm27_tracking_rk3576/` and Onboard.

## Configuration, checks and evidence

- Configurations: `components/rm27_drone_px4/configs/`, root `configs/`, and
  the reviewed `configs/contact_phase4/` and `configs/contact_phase5/` studies.
- Component checks: `components/rm27_drone_px4/tests/`.
- Root checks: `tests/` for scene, flight-interface, contact and deployment
  contracts.
- Evidence: component `artifacts/` and the PX4 migration, SITL, image and
  contact reports under `components/rm27_drone_px4/docs/` and root `docs/`.

## Verified and unresolved

- Verified: selected PX4/SITL and headless simulation paths have reproducible
  reports with explicit limits. Historical parent/PX4 Tracking pins may differ;
  those source identities are not a current RK3576 integration claim.
  The named ASM2 142 g optical-flow/range FF1 PC result is recorded in the
  [Onboard ROADMAP](../../onboard/.agents/docs/ROADMAP.md); the earlier generic
  1 kg SIH failures retain their original result.
- Unresolved: SITL does not prove board calibration, sensor timing, hardware
  imaging, real motor response or flight safety. Report headless, live-view,
  closed-loop SITL and hardware results separately.
- Firmware, parameters, ULogs and board identity must remain provenance-bearing
  inputs. Do not write hardware parameters or arm a vehicle as part of a
  software task.

## Start here

Read `components/rm27_drone_px4/AGENTS.md`, then its `README.md`,
`docs/INTEGRATION.md` and the relevant migration report. For root integration,
read `docs/INTEGRATION.md` and `docs/REAL_HARDWARE.md` before changing a
cross-component interface.
