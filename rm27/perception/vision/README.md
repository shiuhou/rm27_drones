# Vision perception unit

This directory owns the camera-based part of RM27 perception. It is the home
for both localization and recognition; `vision` is not an independent layer
beside `perception`.

RK3576 is the only active onboard platform (2026-11-11). See
[Onboard](../../../onboard/README.md) and the root
[platform decision](../../../docs/INTEGRATION.md#platform-decision--2026-11-11).

- `M3C_OS04A10_SLAM_实验起步包_v1/` records the historical M3C + OS04A10
  calibration and monocular localization/SLAM baseline.
- [RK3576 Tracking](../../../components/rm27_tracking_rk3576/README.md) owns the
  active camera and recording pipeline and Linux green-marker detector/tracker.
- `rm27_tracking_m3c/` retains the MaixCAM2 source, replay, configuration and
  reports as historical material, including source provenance of the existing
  RK3576 P1 Linux detector.

M3C, MaixCAM2/MaixCDK and AXMODEL platform content, including later upstream
updates, is [historical reference material](../../../docs/LEGACY_COMPONENTS.md)
(2026-11-23). Platform-specific commands and results under this directory are
preserved for reproduction; they do not define current development or deployment.
The RK3576-owned portable detector and generic compatibility contracts retain
their existing interfaces and evidence.

The two tracks answer different perception questions and must keep their
evidence separate: camera recognition answers *what target is visible and where
is it in the image*, while SLAM/localization answers *how the camera is moving
and where it is in the scene*. Neither result is automatically metric or
control-safe. Both must pass calibration, timing, frame-convention and
failure-state checks before feeding ExternalNav or flight control.
