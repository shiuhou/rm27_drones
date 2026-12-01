# Camera producer boundary

The active onboard platform is RK3576. Use [Onboard](../../../onboard/README.md)
and [RK3576 Tracking](../../../components/rm27_tracking_rk3576/README.md) for
current camera inputs. The MaixCAM2/OS04A10 checkout in
`rm27/perception/vision/rm27_tracking_m3c/` is historical. The versioned
`TargetEstimate` JSON v2 contract remains in
`rm27.perception.guidance.schema.TargetEstimate`.

This directory describes the camera boundary, not a second vision package.
Lens calibration, exposure/frame timing, image transport and camera-frame
conventions are perception inputs. Current detector/tracker implementations
belong to RK3576 Tracking, VIO and map/relocalization to their own components,
and runtime composition to Onboard. `vision/` retains compatibility and
historical material; it is not the sole current implementation location.

Compilation or replay rate alone does not establish flight readiness.
Calibration, timestamp meaning, frame age, failure states and
`safe_for_control` must be measured before camera output feeds ExternalNav or
closed-loop flight.
