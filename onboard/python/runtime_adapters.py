"""Producer adapters preserving clock and provenance, without running an estimator.

Unavailable source timestamps return None. Callers then retain an unavailable
channel, instead of manufacturing timestamp zero or relabelling receipt time.
"""
import hashlib
import json
import math
from dataclasses import replace

from runtime_contracts import (ClockMapping, SynchronizedTimestamp, PerceptionMeasurement, SourceIdentity, Status,
                               TelemetryState, Timestamp, VehicleState, VIOState)


def _host_time(value, boot_epoch, semantic):
    return None if value is None else Timestamp(value, "linux_monotonic", boot_epoch, semantic)


def _mavlink_identity(row, kind):
    peer = row["peer"]
    identifier = f"mavlink:{peer[0]}:{peer[1]}:sys={row['system']}:comp={row['component']}"
    return SourceIdentity(identifier, row["epoch"], row["received"], row.get("source_kind", kind))


def _field_time(field, source, *, semantic=None):
    microseconds = "fc_boot_us" in field
    value = field.get("fc_boot_us" if microseconds else "fc_boot_ms")
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError("MAVLink boot time requires a nonnegative integer")
    epoch = field.get("epoch")
    if type(epoch) is not int or epoch < 0:
        raise ValueError("MAVLink field requires its original source epoch")
    return Timestamp(value * (1000 if microseconds else 1_000_000), "px4_boot", f"{source.id}:boot={epoch}",
                     semantic or ("time_usec" if microseconds else "time_boot_ms"))


def perception_from_monitor(vision_row, boot_epoch):
    """Adapt only direct measured pixels from the existing passive monitor."""
    if not vision_row or vision_row.get("source_time") is None:
        return None
    row, timing = vision_row, vision_row["source_time"]
    stamp = Timestamp(timing["timestamp_ns"], timing["clock_domain"], timing["clock_epoch"], timing["semantic"])
    host_epoch = row.get("host_clock_epoch", boot_epoch)
    result = row.get("result") or {}
    measured = result.get("kind") == "measured" and result.get("center_px") is not None
    sequence = row.get("source_sequence")
    source_id = row["source_id"]
    if sequence is None:
        sequence = row.get("sequence")
        if sequence is None:
            return None
        source_id += ":local-frame-sequence"
    source = SourceIdentity(source_id, row["stream_epoch"], sequence, row.get("source_kind", "sensor"))
    measured = measured and source.kind != "ground_truth"
    return PerceptionMeasurement(source, stamp,
        _host_time(row.get("last_received_ns"), host_epoch, "frame_receipt"),
        _host_time(row.get("processing_completed_monotonic_ns"), host_epoch, "processing_complete"),
        row["width"], row["height"], pixel=tuple(result["center_px"]) if measured else None,
        tracking_status=result.get("state", "UNKNOWN"),
        validity=Status.VALID if measured else Status.INVALID,
        reason=None if measured else "evaluation_ground_truth" if source.kind == "ground_truth" else
        "direct_pixel_measurement_unavailable")


def telemetry_from_monitor(telemetry_row, boot_epoch):
    """Heartbeat freshness is host receipt time. Field boot times stay separate."""
    if not telemetry_row or telemetry_row.get("heartbeat_received_monotonic_ns") is None:
        return None
    row = telemetry_row
    source = _mavlink_identity(row, "sensor")
    heartbeat = _host_time(row["heartbeat_received_monotonic_ns"], boot_epoch, "heartbeat_receipt")
    fields = row.get("fields", {})
    attitude = _field_time(fields.get("ATTITUDE_QUATERNION", fields.get("ATTITUDE", {})), source)
    position = _field_time(fields.get("LOCAL_POSITION_NED", {}), source)
    if fields.get("ODOMETRY", {}).get("fc_boot_us") is not None:
        attitude = position = _field_time(fields["ODOMETRY"], source, semantic="px4_odometry_timestamp_sample_us")
    connection = "LIVE" if row.get("link") == "LIVE" else "STALE"
    validity = Status.VALID if connection == "LIVE" else Status.STALE
    if source.kind == "ground_truth":
        validity = Status.INVALID
    return TelemetryState(source, heartbeat, heartbeat, attitude, position, connection,
                          validity, None if validity is Status.VALID else
                          "evaluation_ground_truth" if source.kind == "ground_truth" else "heartbeat_stale")


def vehicle_from_monitor(telemetry_row, *, host_clock_epoch=None):
    """Use native PX4 odometry, or the existing exactly paired legacy fields.

    Once odometry has been observed, stale/invalid odometry cannot fall back to
    legacy fields. Its distinct source identity requires an explicit builder
    reset when switching an already admitted legacy stream. Optional TIMESYNC
    proof adds host freshness bounds without changing the original native time.
    """
    if (not telemetry_row or telemetry_row.get("link") == "NOT_CONFIGURED" or
            any(telemetry_row.get(key) is None for key in ("peer", "system", "component", "received", "epoch"))):
        return None
    row = telemetry_row
    source = _mavlink_identity(row, "estimator")
    fields = row.get("fields", {})
    if fields.get("ODOMETRY", {}).get("fc_boot_us") is not None:
        vehicle = _vehicle_from_odometry(row, source)
        if host_clock_epoch is not None:
            sync = row.get("clock_sync") or {}
            mapping = None
            if sync.get("state") == "VALID" and sync.get("source_epoch") == source.epoch:
                mapping = ClockMapping(vehicle.stamp.clock_epoch, host_clock_epoch,
                    **{key: sync[key] for key in ("h0_ns", "fc_ns", "h2_ns", "source_quantum_ns",
                       "max_rate_error_ppm", "expires_host_ns", "revision", "accepted_samples")})
            stamp = vehicle.stamp
            vehicle = replace(vehicle, stamp=SynchronizedTimestamp(stamp.timestamp_ns, stamp.clock_domain,
                stamp.clock_epoch, stamp.semantic, mapping))
        return vehicle
    position = fields.get("LOCAL_POSITION_NED", {})
    attitude = fields.get("ATTITUDE_QUATERNION", {})
    position_time, attitude_time = _field_time(position, source), _field_time(attitude, source)
    stamp = position_time or attitude_time
    if stamp is None:
        return None
    point, quaternion = position.get("values"), attitude.get("values")
    position_m = tuple(point[key] for key in ("x", "y", "z")) if point is not None else None
    velocity = tuple(point[key] for key in ("vx", "vy", "vz")) if point is not None else None
    orientation = tuple(quaternion[key] for key in ("q1", "q2", "q3", "q4")) if quaternion is not None else None
    reason = None
    if source.kind == "ground_truth":
        reason = "evaluation_ground_truth"
    elif row.get("link") != "LIVE":
        reason = "telemetry_not_live"
    elif not position.get("valid") or not attitude.get("valid"):
        reason = "position_or_native_quaternion_unavailable"
    elif position.get("epoch") != source.epoch or attitude.get("epoch") != source.epoch:
        reason = "telemetry_field_epoch_mismatch"
    elif position_time != attitude_time:
        reason = "position_attitude_timestamps_unpaired"
    return VehicleState(source, stamp, "local_ned", position_m, orientation, velocity, None,
                        "px4_telemetry", validity=Status.VALID if reason is None else Status.INVALID,
                        reason=reason)


def _vehicle_from_odometry(row, source):
    """Pinned PX4 ODOMETRY: pose-parent velocity plus body-FRD angular rate.

    PX4's child_frame_id describes linear velocity; body rates remain FRD even
    for child_frame_id=LOCAL_NED. EKF2 sets quality=0 (unknown), so only explicit
    fresh ESTIMATOR_STATUS solution flags can establish navigation health.
    Its partial covariance diagonals do not define a full covariance matrix.
    """
    from telemetry import mav

    fields = row["fields"]
    odometry = fields["ODOMETRY"]
    stamp = _field_time(odometry, source, semantic="px4_odometry_timestamp_sample_us")
    health = fields.get("ESTIMATOR_STATUS", {})
    health_stamp = _field_time(health, source)
    pose_frame = odometry.get("frame_id")
    frame = {mav.MAV_FRAME_LOCAL_NED: "local_ned", mav.MAV_FRAME_LOCAL_FRD: "local_frd"}.get(
        pose_frame, f"mav_frame_{pose_frame}")
    values = odometry.get("values")
    position = orientation = velocity = rates = None
    if values is not None:
        position = tuple(values[key] for key in ("x", "y", "z"))
        quaternion = tuple(values["q"])
        if len(quaternion) == 4 and abs(sum(value * value for value in quaternion) - 1) <= 2e-6:
            orientation = _unit_quaternion(quaternion)
        linear = tuple(values[key] for key in ("vx", "vy", "vz"))
        child_frame = odometry.get("child_frame_id")
        if child_frame == pose_frame and pose_frame in (mav.MAV_FRAME_LOCAL_NED, mav.MAV_FRAME_LOCAL_FRD):
            velocity = linear
        elif child_frame == mav.MAV_FRAME_BODY_FRD and orientation is not None:
            velocity = _rotate(orientation, linear)
        body_rates = tuple(values[key] for key in ("rollspeed", "pitchspeed", "yawspeed"))
        if all(value is not None and math.isfinite(value) for value in body_rates):
            rates = body_rates
    navigation_flags = (mav.ESTIMATOR_ATTITUDE | mav.ESTIMATOR_VELOCITY_HORIZ |
                        mav.ESTIMATOR_VELOCITY_VERT | mav.ESTIMATOR_POS_HORIZ_REL |
                        mav.ESTIMATOR_POS_VERT_ABS | mav.ESTIMATOR_PRED_POS_HORIZ_REL)
    flags = (health.get("values") or {}).get("flags")
    ttl_s = row.get("ttl_s")
    reason = None
    if source.kind == "ground_truth":
        reason = "evaluation_ground_truth"
    elif row.get("link") != "LIVE":
        reason = "telemetry_not_live"
    elif odometry.get("epoch") != source.epoch:
        reason = "telemetry_field_epoch_mismatch"
    elif odometry.get("estimator_type") != mav.MAV_ESTIMATOR_TYPE_AUTOPILOT:
        reason = "odometry_estimator_not_px4_native"
    elif pose_frame != mav.MAV_FRAME_LOCAL_NED:
        reason = "odometry_pose_frame_unregistered"
    elif not odometry.get("valid") or values is None:
        reason = "odometry_unavailable"
    elif orientation is None:
        reason = "odometry_quaternion_invalid"
    elif velocity is None:
        reason = "odometry_velocity_frame_unregistered"
    elif odometry.get("quality", 0) < 0:
        reason = "odometry_quality_failed"
    elif (not health.get("valid") or health.get("epoch") != source.epoch or
          health_stamp is None or type(flags) is not int):
        reason = "estimator_health_unavailable"
    elif health_stamp.timestamp_ns < odometry["epoch_start_us"] * 1000:
        reason = "estimator_health_precedes_odometry_epoch"
    elif (not stamp.compatible(health_stamp) or type(ttl_s) not in (int, float) or
          not math.isfinite(ttl_s) or ttl_s <= 0 or
          abs(stamp.timestamp_ns - health_stamp.timestamp_ns) > ttl_s * 1e9):
        reason = "estimator_health_time_unpaired"
    elif (flags & navigation_flags != navigation_flags or
          flags & (mav.ESTIMATOR_GPS_GLITCH | mav.ESTIMATOR_ACCEL_ERROR)):
        reason = "estimator_navigation_invalid"
    native_source = SourceIdentity(source.id + ":odometry", source.epoch, source.sequence, source.kind)
    return VehicleState(native_source, stamp, frame, position, orientation, velocity, rates,
                        f"px4_odometry:estimator={odometry.get('estimator_type')}:reset={odometry.get('reset_counter')}",
                        covariance=None, validity=Status.VALID if reason is None else Status.INVALID,
                        reason=reason, angular_velocity_frame="body_frd" if rates is not None else None)


def perception_from_nav(row, simulation_epoch, host_epoch):
    """Read NAV-01 pixels and source identity. Camera pose/GT telemetry are ignored."""
    metadata, estimate = row["metadata"], row["estimate"]
    if (metadata["clock_domain"] != "mujoco_simulation" or
            metadata["timestamp_semantic"] != "simulation_state" or metadata["source_kind"] != "simulation"):
        raise ValueError("NAV adapter requires declared simulation camera timestamps")
    stamp = Timestamp(metadata["timestamp_ns"], metadata["clock_domain"], simulation_epoch, metadata["timestamp_semantic"])
    source = SourceIdentity("mujoco-camera", metadata["stream_id"], metadata["source_sequence"], "simulation_sensor")
    image = metadata["format"]
    if image["fourcc"] != "RGB3":
        raise ValueError("NAV adapter requires original RGB3 source frames")
    measurement, stream = estimate.get("pixel_measurement", {}), estimate.get("rgb_stream", {})
    identity_valid = (row.get("stream_epoch") == source.epoch and row.get("source_sequence") == source.sequence
        and row.get("simulation_timestamp_us") == stamp.timestamp_ns // 1000
        and stream.get("stream_epoch") == source.epoch and stream.get("source_sequence") == source.sequence
        and stream.get("simulation_timestamp_us") == stamp.timestamp_ns // 1000)
    measured = (all(measurement.get(key) is True for key in
                    ("valid", "new_measurement", "tracker_confirmed", "source_metadata_valid"))
                and measurement.get("selected_count") == 1 and measurement.get("center", {}).get("valid") is True)
    reason = None
    if not identity_valid:
        reason = "source_identity_mismatch"
    elif not measured:
        reason = "direct_pixel_measurement_unavailable"
    elif (measurement.get("source_sequence") != source.sequence or
          measurement.get("timestamp_us") != stamp.timestamp_ns // 1000 or
          measurement.get("timestamp_source") != "simulation_time_us" or
          measurement.get("source_width") != image["width"] or measurement.get("source_height") != image["height"]):
        reason = "measurement_identity_mismatch"
    pixel = (measurement["center"]["x"], measurement["center"]["y"]) if reason is None else None
    covariance = measurement.get("position_covariance_px2") if measurement.get("position_covariance_valid") is True else None
    return PerceptionMeasurement(source, stamp,
        _host_time(metadata.get("received_monotonic_ns"), host_epoch, "render_complete_receipt"),
        _host_time(row.get("host_processing_completed_monotonic_ns"), host_epoch, "processing_complete"),
        image["width"], image["height"], pixel, estimate.get("state", "UNKNOWN"),
        Status.VALID if reason is None else Status.INVALID, reason, covariance)


def _pose_vector(value, size):
    if (not isinstance(value, (list, tuple)) or len(value) != size or
            any(type(component) not in (int, float) or not math.isfinite(component) for component in value)):
        raise ValueError(f"Frame registration requires {size} finite numeric components")
    return tuple(value)


def _unit_quaternion(value):
    value = _pose_vector(value, 4)
    norm_squared = sum(component * component for component in value)
    if abs(norm_squared - 1) > 2e-6:
        raise ValueError("Frame rotation requires a unit Hamilton WXYZ quaternion")
    return tuple(component / math.sqrt(norm_squared) for component in value)


def _quaternion_product(left, right):
    w, x, y, z = left
    a, b, c, d = right
    return (w*a-x*b-y*c-z*d, w*b+x*a+y*d-z*c,
            w*c-x*d+y*a+z*b, w*d+x*c-y*b+z*a)


def _rotate(quaternion, vector):
    conjugate = (quaternion[0], *(-component for component in quaternion[1:]))
    return _quaternion_product(_quaternion_product(quaternion, (0., *vector)), conjugate)[1:]


def vio_from_native_pose(row, summary, source_id, sequence, *, registration=None,
                         source_epoch=0, clock_epoch=None):
    """Adapt the pinned headless OpenVINS pose, optionally with explicit frames.

    Registration has exactly these keys: id, source_id, source_epoch, clock_epoch,
    parent_frame, q_parent_from_G_wxyz, p_G_in_parent_m,
    q_imu_from_body_wxyz, p_body_in_imu_m. The body is FRD; both rotations are
    Hamilton WXYZ, with the child-to-parent direction stated in their names.
    Registration must match the caller's recording/session identity and epoch.
    Its hash becomes part of the output source identity, so a changed mount or
    global alignment cannot silently continue the same StateBuilder stream.

    Upstream 69488123 ov_core/utils/quat_ops.h uses a minus cross-product term
    for native JPL R_I_from_G. Reordered (w,x,y,z) therefore directly represents
    Hamilton R_G_from_I, with NO conjugation. Compose
    R_parent_from_body = R_parent_from_G R_G_from_I R_I_from_body and
    p_body_in_parent = p_G_in_parent + R_parent_from_G
        (p_I_in_G + R_G_from_I p_body_in_I).

    The original camera integer timestamp is never mapped to host/IMU time.
    source_epoch is a caller-established session epoch, not a native reset
    count. Native CSV has no angular rate: a nonzero body lever arm leaves body
    velocity unknown. Geometry does not qualify tracking; health stays UNKNOWN,
    validity INVALID and covariance None, including for recorded board output.
    """
    raw_stamp = row["timestamp_ns"]
    if not (type(raw_stamp) is int or isinstance(raw_stamp, str) and raw_stamp.isascii() and raw_stamp.isdecimal()):
        raise ValueError("Native camera timestamp must retain original integer nanoseconds")
    stamp = Timestamp(int(raw_stamp), "dataset_camera", source_id if clock_epoch is None else clock_epoch,
                      "original_camera_integer_ns")
    source = SourceIdentity(source_id, source_epoch, sequence, "estimator")
    initialized_at = summary.get("first_initialized_timestamp_ns")
    initialized = type(initialized_at) is int and 0 < initialized_at <= stamp.timestamp_ns
    position = _pose_vector(tuple(float(row[key]) for key in ("tx", "ty", "tz")), 3)
    velocity = _pose_vector(tuple(float(row[key]) for key in ("vx", "vy", "vz")), 3)
    frame, orientation, estimator = "openvins_G", None, "OpenVINS"
    reason = "native_quaternion_and_frame_mapping_unqualified"
    if (summary.get("quaternion_convention") != "native_OpenVINS_JPL_q_GtoI_reordered_wxyz" or
            summary.get("position_convention") != "p_IinG_m" or
            not summary.get("timestamp_contract", "").startswith("original_camera_integer_ns")):
        reason = "native_openvins_convention_unknown"
    elif registration is not None:
        if (summary.get("backend") != "OpenVINS" or
                summary.get("upstream_commit") != "69488123ed9362dd44b6f28e7f4680abbff1442b"):
            raise ValueError("Frame conversion requires the pinned native OpenVINS producer")
        required = {"id", "source_id", "source_epoch", "clock_epoch", "parent_frame",
                    "q_parent_from_G_wxyz", "p_G_in_parent_m", "q_imu_from_body_wxyz", "p_body_in_imu_m"}
        if not isinstance(registration, dict) or set(registration) != required:
            raise ValueError("Explicit complete OpenVINS frame registration required")
        if (registration["source_id"] != source.id or type(registration["source_epoch"]) is not int or
                registration["source_epoch"] != source.epoch or registration["clock_epoch"] != stamp.clock_epoch):
            raise ValueError("OpenVINS registration source or epoch mismatch")
        if (not isinstance(registration["id"], str) or not registration["id"].strip() or
                len(registration["id"]) > 128):
            raise ValueError("Frame registration requires a bounded nonempty identity")
        q_parent_from_G = _unit_quaternion(registration["q_parent_from_G_wxyz"])
        q_imu_from_body = _unit_quaternion(registration["q_imu_from_body_wxyz"])
        q_G_from_imu = _unit_quaternion(tuple(float(row[key]) for key in ("qw", "qx", "qy", "qz")))
        p_G_in_parent = _pose_vector(registration["p_G_in_parent_m"], 3)
        p_body_in_imu = _pose_vector(registration["p_body_in_imu_m"], 3)
        lever_in_G = _rotate(q_G_from_imu, p_body_in_imu)
        p_body_in_G = tuple(p + lever for p, lever in zip(position, lever_in_G))
        position = tuple(p + shift for p, shift in zip(_rotate(q_parent_from_G, p_body_in_G), p_G_in_parent))
        orientation = _quaternion_product(_quaternion_product(q_parent_from_G, q_G_from_imu), q_imu_from_body)
        # v_body = v_imu + R_G_from_imu (omega_imu x p_body_in_imu).
        # The rotating lever-arm term cannot be manufactured from a pose row.
        velocity = _rotate(q_parent_from_G, velocity) if not any(p_body_in_imu) else None
        frame = registration["parent_frame"]
        identity = hashlib.sha256(json.dumps(registration, sort_keys=True, separators=(",", ":"),
                                            allow_nan=False).encode()).hexdigest()
        source = SourceIdentity(f"{source_id}:frames:{identity}", source_epoch, sequence, "estimator")
        estimator = "OpenVINS:" + registration["id"]
        reason = "native_tracking_health_unqualified" if velocity is not None else "body_velocity_requires_synchronized_imu_rate"
    return VIOState(source, stamp, frame, position, orientation, velocity, None,
        estimator, validity=Status.INVALID, reason=reason,
        initialized=initialized, tracking_health="UNKNOWN")
