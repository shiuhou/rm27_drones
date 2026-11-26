"""Producer adapters preserving clock and provenance, without estimator math.

Unavailable source timestamps return None. Callers then retain an unavailable
channel, instead of manufacturing timestamp zero or relabelling receipt time.
"""
from runtime_contracts import (PerceptionMeasurement, SourceIdentity, Status,
                               TelemetryState, Timestamp, VehicleState, VIOState)


def _host_time(value, boot_epoch, semantic):
    return None if value is None else Timestamp(value, "linux_monotonic", boot_epoch, semantic)


def _mavlink_identity(row, kind):
    peer = row["peer"]
    identifier = f"mavlink:{peer[0]}:{peer[1]}:sys={row['system']}:comp={row['component']}"
    return SourceIdentity(identifier, row["epoch"], row["received"], row.get("source_kind", kind))


def _field_time(field, source):
    value = field.get("fc_boot_ms")
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError("MAVLink boot milliseconds require a nonnegative integer")
    epoch = field.get("epoch")
    if type(epoch) is not int or epoch < 0:
        raise ValueError("MAVLink field requires its original source epoch")
    return Timestamp(value * 1_000_000, "px4_boot", f"{source.id}:boot={epoch}", "time_boot_ms")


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
    connection = "LIVE" if row.get("link") == "LIVE" else "STALE"
    validity = Status.VALID if connection == "LIVE" else Status.STALE
    if source.kind == "ground_truth":
        validity = Status.INVALID
    return TelemetryState(source, heartbeat, heartbeat, attitude, position, connection,
                          validity, None if validity is Status.VALID else
                          "evaluation_ground_truth" if source.kind == "ground_truth" else "heartbeat_stale")


def vehicle_from_monitor(telemetry_row):
    """Admit exactly paired native quaternion/position boot stamps, with no fusion."""
    if (not telemetry_row or telemetry_row.get("link") == "NOT_CONFIGURED" or
            any(telemetry_row.get(key) is None for key in ("peer", "system", "component", "received", "epoch"))):
        return None
    row = telemetry_row
    source = _mavlink_identity(row, "estimator")
    fields = row.get("fields", {})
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


def vio_from_native_pose(row, summary, source_id, sequence):
    """Preserve native OpenVINS position/time without pretending JPL is Hamilton.

    Original native quaternion and estimated camera-to-IMU offset remain in the
    source pose record. Neither is silently transformed into the common state.
    """
    stamp = Timestamp(int(row["timestamp_ns"]), "dataset_camera", source_id, "original_camera_integer_ns")
    initialized_at = summary.get("first_initialized_timestamp_ns")
    initialized = type(initialized_at) is int and stamp.timestamp_ns >= initialized_at
    reason = "native_quaternion_and_frame_mapping_unqualified"
    if (summary.get("quaternion_convention") != "native_OpenVINS_JPL_q_GtoI_reordered_wxyz" or
            summary.get("position_convention") != "p_IinG_m" or
            not summary.get("timestamp_contract", "").startswith("original_camera_integer_ns")):
        reason = "native_openvins_convention_unknown"
    return VIOState(SourceIdentity(source_id, 0, sequence, "estimator"), stamp, "openvins_G",
        tuple(float(row[key]) for key in ("tx", "ty", "tz")), None,
        tuple(float(row[key]) for key in ("vx", "vy", "vz")), None,
        "OpenVINS", validity=Status.INVALID, reason=reason,
        initialized=initialized, tracking_health="UNKNOWN")
