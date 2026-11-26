"""Real producer schema admission plus finite deterministic standalone fixtures."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "onboard/python"))
from runtime_adapters import (perception_from_monitor, perception_from_nav,
                              telemetry_from_monitor, vehicle_from_monitor,
                              vio_from_native_pose)
from runtime_contracts import Status, contract_from_dict, contract_to_dict
from runtime_state import StateBuilder


def monitor_vision():
    return dict(source_id="usb-camera-serial", source_sequence=7, stream_epoch=2,
        source_time=dict(timestamp_ns=1000, clock_domain="v4l2_monotonic", clock_epoch="camera-clock-2",
                         semantic="driver_reported_start_of_exposure_unverified"),
        last_received_ns=1200, processing_completed_monotonic_ns=1500,
        width=1280, height=720, result=dict(kind="measured", state="TRACKING", center_px=[600., 350.]))


def monitor_telemetry():
    return dict(peer=["127.0.0.1", 14560], system=1, component=1, epoch=2, received=10, link="LIVE",
        heartbeat_received_monotonic_ns=5_000_000_000,
        fields={"LOCAL_POSITION_NED": dict(valid=True, epoch=2, fc_boot_ms=1234,
                    values=dict(x=1., y=2., z=-3., vx=.1, vy=.2, vz=.3)),
                "ATTITUDE_QUATERNION": dict(valid=True, epoch=2, fc_boot_ms=1234,
                    values=dict(q1=1., q2=0., q3=0., q4=0., rollspeed=.01, pitchspeed=.02, yawspeed=.03))})


def nav_row():
    return dict(stream_epoch=2, source_sequence=7, simulation_timestamp_us=1000,
        metadata=dict(stream_id=2, source_sequence=7, timestamp_ns=1_000_000,
            clock_domain="mujoco_simulation", timestamp_semantic="simulation_state", source_kind="simulation",
            received_monotonic_ns=2_000_000, format=dict(width=640, height=480, fourcc="RGB3")),
        host_processing_completed_monotonic_ns=3_000_000,
        estimate=dict(state="TRACKING", rgb_stream=dict(stream_epoch=2, source_sequence=7, simulation_timestamp_us=1000),
            pixel_measurement=dict(valid=True, new_measurement=True, tracker_confirmed=True, source_metadata_valid=True,
                selected_count=1, center=dict(valid=True, x=320., y=240.), source_sequence=7,
                timestamp_us=1000, timestamp_source="simulation_time_us", source_width=640, source_height=480,
                position_covariance_valid=False, position_covariance_px2=None)))


def test_monitor_keeps_source_receipt_and_processing_clocks_separate():
    row = monitor_vision()
    measured = perception_from_monitor(row, "host-boot")
    assert measured.stamp.timestamp_ns == 1000
    assert measured.stamp.clock_domain == "v4l2_monotonic"
    assert measured.stamp.clock_epoch == "camera-clock-2"
    assert measured.receipt_stamp.timestamp_ns == 1200 and measured.processing_stamp.timestamp_ns == 1500
    assert measured.receipt_stamp.clock_domain == "linux_monotonic"
    assert measured.source.sequence == 7 and measured.source.epoch == 2
    assert measured.pixel == (600., 350.) and measured.validity is Status.VALID
    assert contract_from_dict(contract_to_dict(measured)) == measured


@pytest.mark.parametrize("kind", ["predicted", "none"])
def test_monitor_predictions_never_become_direct_pixel_measurements(kind):
    row = monitor_vision()
    row["result"]["kind"] = kind
    result = perception_from_monitor(row, "boot")
    assert result.pixel is None and result.validity is Status.INVALID



def test_monitor_preserves_producer_host_epoch_and_local_sequence_identity():
    row = monitor_vision()
    row.update(host_clock_epoch="producer-boot", source_sequence=None, sequence=12,
               original_received_ns=900)
    result = perception_from_monitor(row, "consumer-boot")
    assert result.receipt_stamp.clock_epoch == "producer-boot"
    assert result.processing_stamp.clock_epoch == "producer-boot"
    assert result.receipt_stamp.timestamp_ns == 1200
    assert result.source.id == "usb-camera-serial:local-frame-sequence"
    assert result.source.sequence == 12
    row.pop("sequence")
    assert perception_from_monitor(row, "consumer-boot") is None


def test_monitor_null_result_remains_invalid():
    row = monitor_vision()
    row["result"] = None
    result = perception_from_monitor(row, "host")
    assert result.validity is Status.INVALID and result.pixel is None


def test_missing_source_times_remain_unavailable():
    assert perception_from_monitor({}, "boot") is None
    assert telemetry_from_monitor({}, "boot") is None
    assert vehicle_from_monitor(None) is None
    row = monitor_vision()
    row.pop("source_time")
    assert perception_from_monitor(row, "boot") is None


def test_telemetry_preserves_original_field_boot_stamps_and_host_heartbeat():
    result = telemetry_from_monitor(monitor_telemetry(), "host-boot")
    assert result.stamp == result.heartbeat_stamp
    assert result.stamp.timestamp_ns == 5_000_000_000
    assert result.stamp.clock_domain == "linux_monotonic"
    assert result.attitude_stamp.timestamp_ns == 1_234_000_000
    assert result.attitude_stamp.clock_domain == "px4_boot"
    assert result.source.sequence == 10 and result.source.epoch == 2
    assert result.validity is Status.VALID


def test_telemetry_old_field_epoch_is_not_relabelled():
    row = monitor_telemetry()
    row["fields"]["ATTITUDE_QUATERNION"]["epoch"] = 1
    state = telemetry_from_monitor(row, "host")
    assert state.attitude_stamp.clock_epoch.endswith("boot=1")
    vehicle = vehicle_from_monitor(row)
    assert vehicle.validity is Status.INVALID and vehicle.reason == "telemetry_field_epoch_mismatch"


def test_vehicle_requires_exact_native_quaternion_pairing():
    row = monitor_telemetry()
    result = vehicle_from_monitor(row)
    assert result.validity is Status.VALID and result.frame == "local_ned"
    assert result.position_m == (1., 2., -3.) and result.orientation_wxyz == (1., 0., 0., 0.)
    assert result.angular_velocity_rad_s is None
    row["fields"]["ATTITUDE_QUATERNION"]["fc_boot_ms"] += 1
    result = vehicle_from_monitor(row)
    assert result.validity is Status.INVALID and result.reason == "position_attitude_timestamps_unpaired"


def test_vehicle_does_not_convert_euler_or_fill_unknown_orientation():
    row = monitor_telemetry()
    row["fields"].pop("ATTITUDE_QUATERNION")
    row["fields"]["ATTITUDE"] = dict(valid=True, epoch=2, fc_boot_ms=1234, values=dict(roll=0., pitch=0., yaw=0.))
    result = vehicle_from_monitor(row)
    assert result.orientation_wxyz is None and result.position_m == (1., 2., -3.)
    assert result.validity is Status.INVALID


def test_ground_truth_telemetry_is_never_a_valid_vehicle_or_state_input():
    row = monitor_telemetry()
    row["source_kind"] = "ground_truth"
    vehicle = vehicle_from_monitor(row)
    assert vehicle.validity is Status.INVALID
    assert telemetry_from_monitor(row, "boot").validity is Status.INVALID
    assert not StateBuilder().update("vehicle", vehicle).accepted


def test_nav_admits_pixels_without_reading_ground_truth_camera_pose_or_attitude():
    row = nav_row()
    original = deepcopy(row)
    row["metadata"]["camera"] = {"position_world_m": [1e20, -1e20, 0.], "R_world_from_camera": None}
    row["telemetry"] = {"source_kind": "ground_truth", "quaternion": [float("nan")] * 4}
    observed = perception_from_nav(row, "sim-episode", "host-boot")
    assert observed == perception_from_nav(original, "sim-episode", "host-boot")
    assert observed.validity is Status.VALID and observed.source.kind == "simulation_sensor"
    assert observed.pixel == (320., 240.) and observed.stamp.timestamp_ns == 1_000_000
    assert observed.receipt_stamp.clock_epoch == "host-boot"


@pytest.mark.parametrize("path", ["wrapper", "stream", "measurement"])
def test_nav_identity_mismatch_is_invalid(path):
    row = nav_row()
    if path == "wrapper":
        row["source_sequence"] += 1
    elif path == "stream":
        row["estimate"]["rgb_stream"]["stream_epoch"] += 1
    else:
        row["estimate"]["pixel_measurement"]["source_sequence"] += 1
    result = perception_from_nav(row, "sim", "host")
    assert result.validity is Status.INVALID and result.pixel is None


def test_nav_missing_measurement_cannot_use_simulation_truth():
    row = nav_row()
    row["estimate"]["pixel_measurement"]["valid"] = False
    row["truth_pixel"] = [320., 240.]
    result = perception_from_nav(row, "sim", "host")
    assert result.pixel is None and result.reason == "direct_pixel_measurement_unavailable"
    row["metadata"]["source_kind"] = "ground_truth"
    with pytest.raises(ValueError):
        perception_from_nav(row, "sim", "host")


def test_actual_existing_recording_source_timestamps_survive_adapter():
    path = ROOT / "onboard/.agents/runs/onb-perception-02/native-720p/recording/frames.jsonl"
    if not path.is_file():
        pytest.skip("Existing native camera recording is not installed in this checkout")
    with path.open() as source:
        frame = json.loads(source.readline())
    row = monitor_vision()
    row.update(source_sequence=frame["source_sequence"], stream_epoch=frame["stream_id"],
               last_received_ns=frame["received_monotonic_ns"], processing_completed_monotonic_ns=None,
               width=frame["format"]["width"], height=frame["format"]["height"],
               source_time=dict(timestamp_ns=frame["timestamp_ns"], clock_domain=frame["clock_domain"],
                                clock_epoch="recorded-camera-epoch", semantic=frame["timestamp_semantic"]))
    row["result"] = dict(kind="none", state="UNKNOWN", center_px=None)
    observed = perception_from_monitor(row, "recorded-host-boot")
    assert observed.stamp.timestamp_ns == frame["timestamp_ns"]
    assert observed.receipt_stamp.timestamp_ns == frame["received_monotonic_ns"]
    assert observed.validity is Status.INVALID


def test_actual_nav_record_has_matching_pixel_and_identity():
    path = ROOT / "onboard/.agents/runs/onb-nav-01/nominal/vision/results.jsonl"
    if not path.is_file():
        pytest.skip("Existing NAV recording is not installed in this checkout")
    with path.open() as source:
        for line in source:
            row = json.loads(line)
            if row["estimate"]["pixel_measurement"]["valid"]:
                break
        else:
            pytest.fail("NAV recording has no direct pixels")
    observed = perception_from_nav(row, "recorded-sim", "recorded-host")
    assert observed.validity is Status.VALID
    assert observed.source.sequence == row["source_sequence"]
    assert observed.stamp.timestamp_ns == row["metadata"]["timestamp_ns"]


def test_actual_openvins_native_pose_keeps_unqualified_jpl_orientation_missing():
    directory = ROOT / "onboard/.agents/runs/onb-vio-02/board/v103-candidate-viz-off-r1-vio"
    if not (directory / "poses.csv").is_file():
        pytest.skip("Existing VIO board pose recording is not installed in this checkout")
    with (directory / "poses.csv").open() as source:
        row = next(csv.DictReader(source))
    summary = json.loads((directory / "summary.json").read_text())
    observed = vio_from_native_pose(row, summary, "euroc-v103-candidate", 0)
    assert observed.stamp.timestamp_ns == int(row["timestamp_ns"])
    assert observed.frame == "openvins_G" and observed.orientation_wxyz is None
    assert observed.position_m == tuple(float(row[key]) for key in ("tx", "ty", "tz"))
    assert observed.initialized and observed.tracking_health == "UNKNOWN"
    assert observed.validity is Status.INVALID


@pytest.mark.parametrize("row", [
    {"link": "NOT_CONFIGURED"}, {"link": "STALE"},
    {"link": "LIVE", "fields": {"LOCAL_POSITION_NED": {"fc_boot_ms": 123}}},
])
def test_unconfigured_monitor_telemetry_has_no_vehicle_provenance(row):
    assert vehicle_from_monitor(row) is None
    assert telemetry_from_monitor(row, "boot") is None
