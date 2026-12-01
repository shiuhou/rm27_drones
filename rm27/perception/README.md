# Perception layer

This root namespace preserves target/guidance interfaces, synthetic producers
and historical vision integrations. Current algorithms and runtime are owned by
[RK3576 Tracking](../../components/rm27_tracking_rk3576/README.md),
[VIO](../../components/rm27_vio/README.md), [SLAM](../../components/rm27_slam/README.md)
and [Onboard](../../onboard/README.md); do not duplicate them here.
The interfaces and retained studies cover:

- historical M3C/OS04A10 monocular localization and SLAM references;
- camera and lens calibration, timing and frame-convention checks;
- green guidance-light, red/blue armor and target recognition;
- visual tracking, pose/target estimation and the handoff to ExternalNav or
  flight guidance.

The subdirectories separate responsibilities inside that one sensing chain:

| Directory | Responsibility |
|---|---|
| `vision/` | Integration / compatibility interfaces and historical MaixCAM2/OS04A10 source and experiments |
| `camera/` | The camera producer contract and calibration/transport boundary |
| `guidance/` | Converts a versioned visual target estimate into flight guidance commands |
| `sitl/` and `gazebo/` | Synthetic or truth-backed producers used to test the same perception contract |

The root runtime currently consumes the versioned `TargetEstimate` interface
for target-relative guidance.

Current vision implementation belongs to [RK3576 Tracking](../../components/rm27_tracking_rk3576/README.md)
and [Onboard](../../onboard/README.md). M3C, MaixCAM2/MaixCDK and AXMODEL
platform content is [historical material](../../docs/LEGACY_COMPONENTS.md).

Self-localization is a separate perception product. SLAM/VIO experiments must
publish through the existing versioned localization contracts
(`PoseEstimate` / `LocalizationEstimate`). Offline adapters in `rm27_exchange/`
and the PX4 component do not by themselves qualify ExternalNav or live control.

A detector, tracker, SLAM run or replay is evidence for the perception stage
only; it does not become a flight-control input until timing, calibration,
frame semantics, estimator reset behavior and failure handling are verified.
