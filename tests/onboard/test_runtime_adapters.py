"""Real producer schema admission plus finite deterministic standalone fixtures."""
from copy import deepcopy
import csv
import json
import math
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
from telemetry import Telemetry, mav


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


def native_odometry(**changes):
    covariance = [float("nan")] * 21
    for index in (0, 6, 11, 15, 18, 20):
        covariance[index] = .01
    values = dict(time_usec=1_234_567, frame_id=mav.MAV_FRAME_LOCAL_NED,
        child_frame_id=mav.MAV_FRAME_LOCAL_NED, x=1., y=2., z=-3.,
        q=[math.sqrt(.5), 0., 0., math.sqrt(.5)], vx=1., vy=0., vz=0.,
        rollspeed=.1, pitchspeed=.2, yawspeed=.3, pose_covariance=covariance,
        velocity_covariance=covariance, reset_counter=3, estimator_type=mav.MAV_ESTIMATOR_TYPE_AUTOPILOT,
        quality=0)
    return mav.MAVLink_odometry_message(**{**values, **changes})


def native_health(time_usec=1_234_600, flags=None):
    if flags is None:
        flags = (mav.ESTIMATOR_ATTITUDE | mav.ESTIMATOR_VELOCITY_HORIZ | mav.ESTIMATOR_VELOCITY_VERT |
                 mav.ESTIMATOR_POS_HORIZ_REL | mav.ESTIMATOR_POS_VERT_ABS | mav.ESTIMATOR_PRED_POS_HORIZ_REL)
    return mav.MAVLink_estimator_status_message(time_usec, flags, 0., 0., 0., 0., 0., 0., .1, .1)


@pytest.fixture(scope="module")
def saved_reference_candidate():
    sys.path[:0] = [str(ROOT / "components/rm27_non_rl"),
                    str(ROOT / "components/rm27_sim/packages/physics/src")]
    from reference_tracking import DEFAULT_CANDIDATE, load_candidate
    if not (DEFAULT_CANDIDATE / "trace.jsonl.gz").is_file():
        pytest.skip("The original local Non-RL candidate recording is unavailable")
    return load_candidate()


@pytest.fixture(scope="module")
def prepared_rate_adapter(saved_reference_candidate):
    from reference_tracking import RATE_ADAPTER_PROFILE, _digest, prepare_rate_adapter, rate_adapter_model_identity
    return prepare_rate_adapter(saved_reference_candidate, profile=RATE_ADAPTER_PROFILE,
        expected_model_sha256=_digest(rate_adapter_model_identity(saved_reference_candidate)))


def reference_stamp(native_ns=2_000_000_000, mapped_host_ns=99_960_000_000):
    from runtime_contracts import ClockMapping, SynchronizedTimestamp
    proof = ClockMapping("fixture:boot=0", "fixture-host", mapped_host_ns - 1_000_000,
        native_ns, mapped_host_ns + 1_000_000, 0, 0., mapped_host_ns + 1_000_000_000, 1, 3)
    return SynchronizedTimestamp(native_ns, "px4_boot", "fixture:boot=0", "px4_odometry_timestamp_sample_us", proof)


def reference_decision(native, when):
    from runtime_contracts import Timestamp, timestamp_age
    decision = Timestamp(round(when * 1e9), "linux_monotonic", "fixture-host", "reference_control_decision")
    _, minimum, maximum, _ = timestamp_age(native.stamp, decision)
    return dict(decision_stamp=decision, native_age_bounds_s=(minimum, maximum))


def test_saved_reference_loads_original_ancestry_model_and_observed_hold(saved_reference_candidate):
    candidate = saved_reference_candidate
    assert candidate.reference.previous is not None and candidate.record["previous"] is not None
    assert (candidate.start_s, candidate.end_s, candidate.duration_s) == (8.89, 12.89, 3.)
    assert candidate.metadata["mass_kg"] == .142
    assert candidate.maximum_collective_N == pytest.approx(4.4145)
    assert candidate.receipt["displacement_saved_m"] == pytest.approx([0., -.04, 0.])
    assert candidate.receipt["observed_end_s"] == pytest.approx(11.89)
    json.dumps(candidate.receipt, allow_nan=False)


@pytest.mark.parametrize("changed", ["reference_codec.py", "asm2_contact_control.py"])
def test_saved_reference_checks_both_frozen_modules_before_import(tmp_path, saved_reference_candidate, changed):
    from reference_tracking import DEFAULT_CANDIDATE, load_candidate

    for name in ("trace.jsonl.gz", "config.json", "experiment_identity.json"):
        (tmp_path / name).symlink_to(DEFAULT_CANDIDATE / name)
    archive = tmp_path / "runtime_sources"
    archive.mkdir()
    for name in ("reference_codec.py", "asm2_contact_control.py"):
        entry = saved_reference_candidate.receipt["sources"]["components/rm27_non_rl/rm27_non_rl/" + name]
        (archive / name).write_bytes(Path(entry["path"]).read_bytes())
    with (archive / changed).open("ab") as stream:
        stream.write(b"\nraise AssertionError('unverified module loaded')\n")
    with pytest.raises(ValueError, match="SHA256 mismatch.*" + changed):
        load_candidate(tmp_path)


def test_saved_reference_keeps_current_non_rl_imports_isolated(saved_reference_candidate):
    from rm27_non_rl import asm2_contact_control, reference_codec
    from reference_tracking import load_candidate

    original_path = sys.path.copy()
    candidate = load_candidate()
    assert candidate.controller is not asm2_contact_control
    assert isinstance(candidate.reference, candidate.controller.Reference)
    assert not isinstance(candidate.reference, reference_codec.Reference)
    assert sys.modules["rm27_non_rl.asm2_contact_control"] is asm2_contact_control
    assert sys.modules["rm27_non_rl.reference_codec"] is reference_codec
    assert sys.path == original_path
    assert candidate.receipt["sources"] == saved_reference_candidate.receipt["sources"]


def test_saved_reference_rejects_modified_source_before_decoding(tmp_path, saved_reference_candidate):
    from reference_tracking import load_candidate
    (tmp_path / "trace.jsonl.gz").write_bytes(b"altered trajectory")
    with pytest.raises(ValueError, match="SHA256 mismatch"):
        load_candidate(tmp_path)


def test_saved_reference_rotates_nonzero_origin_and_keeps_native_acquisition(saved_reference_candidate, prepared_rate_adapter):
    import numpy as np
    from runtime_contracts import SourceIdentity, Timestamp, VehicleState
    from reference_tracking import SavedReferenceTracker

    origin = [3., 4., -1.]
    tracker = SavedReferenceTracker(saved_reference_candidate, hover_goal_ned_m=origin,
        initial_yaw_rad=math.pi / 2, start_host_s=100., rate_hz=50., prepared_adapter=prepared_rate_adapter)
    origin[0] = 99.
    native = VehicleState(SourceIdentity("mavlink:fixture:odometry", 0, 1, "estimator"),
        Timestamp(2_000_000_000, "px4_boot", "fixture:boot=0", "px4_odometry_timestamp_sample_us"),
        position_m=(3.2, 4.3, -.9), linear_velocity_m_s=(.4, .5, .6),
        orientation_wxyz=(math.sqrt(.5), 0., 0., math.sqrt(.5)),
        angular_velocity_rad_s=(.1, .2, .3), angular_velocity_frame="body_frd", validity=Status.VALID)
    converted = tracker.estimate(native)
    assert converted.position == pytest.approx(np.asarray(saved_reference_candidate.start_position_saved_m) + [.3, .2, -.1])
    assert converted.velocity == pytest.approx([.5, .4, -.6])
    assert converted.rotation == pytest.approx(np.eye(3), abs=1e-12)
    assert converted.omega_body == pytest.approx([.1, -.2, -.3])
    assert converted.timestamp == 2. and native.stamp.clock_domain == "px4_boot"
    assert tracker.reference_time(100.2) == pytest.approx(9.09)
    assert tracker.reference_ned(100.)[0] == pytest.approx([3., 4., -1.])
    assert tracker.reference_ned(101.)[0] == pytest.approx([2.96, 4., -1.])
    assert tracker.reference_ned(103.)[0] == pytest.approx([2.96, 4., -1.])


def test_saved_reference_calls_existing_tracker_and_rejects_epoch_change(saved_reference_candidate, prepared_rate_adapter):
    from dataclasses import replace
    from runtime_contracts import SourceIdentity, Timestamp, VehicleState
    from reference_tracking import SavedReferenceTracker

    tracker = SavedReferenceTracker(saved_reference_candidate, hover_goal_ned_m=[3., 4., -1.],
        initial_yaw_rad=math.pi / 2, start_host_s=100., rate_hz=50., prepared_adapter=prepared_rate_adapter)
    native = VehicleState(SourceIdentity("mavlink:fixture:odometry", 0, 1, "estimator"),
        reference_stamp(),
        position_m=(3., 4., -1.), linear_velocity_m_s=(0., 0., 0.),
        orientation_wxyz=(math.sqrt(.5), 0., 0., math.sqrt(.5)),
        angular_velocity_rad_s=(0., 0., 0.), angular_velocity_frame="body_frd", validity=Status.VALID)
    action = tracker.command(native, 100., **reference_decision(native, 100.))
    assert action.collective_force_N == pytest.approx(.142 * 9.81)
    assert action.body_rates_flu_rad_s == pytest.approx([0., 0., 0.], abs=1e-12)
    assert tracker.tracker.dt == .02 and saved_reference_candidate.config["control_dt_s"] == .005
    diagnostic = tracker.last_diagnostic
    assert diagnostic["acquisition_stamp"] == contract_to_dict(native.stamp)
    assert diagnostic["reference_time_s"] == 8.89 and diagnostic["motor_command_applied"] is False
    json.dumps(diagnostic, allow_nan=False)
    reset = replace(native, source=replace(native.source, epoch=1),
                    stamp=replace(native.stamp, clock_epoch="fixture:boot=1", timestamp_ns=1000, mapping=None))
    with pytest.raises(ValueError, match="epoch changed"):
        tracker.command(reset, 100.02, **reference_decision(reset, 100.02))
    with pytest.raises(ValueError, match="valid native PX4"):
        tracker.command(replace(native, source=replace(native.source, kind="ground_truth")), 100.02,
                        **reference_decision(native, 100.02))


def test_saved_reference_prediction_and_roll_feedforward_preserve_native_proof_and_collective(
        saved_reference_candidate, prepared_rate_adapter, monkeypatch):
    import numpy as np
    from scipy.spatial.transform import Rotation
    from runtime_contracts import SourceIdentity, VehicleState
    from reference_tracking import SavedReferenceTracker

    tracker = SavedReferenceTracker(saved_reference_candidate, hover_goal_ned_m=[3., 4., -1.],
        initial_yaw_rad=math.pi / 2, start_host_s=100., rate_hz=50., prepared_adapter=prepared_rate_adapter)
    native = VehicleState(SourceIdentity("mavlink:fixture:odometry", 0, 1, "estimator"),
        reference_stamp(2_300_000_000, 100_260_000_000), position_m=(3.02, 4.01, -.99),
        linear_velocity_m_s=(.04, .05, .06), orientation_wxyz=(math.sqrt(.5), 0., 0., math.sqrt(.5)),
        angular_velocity_rad_s=(.1, .2, .3), angular_velocity_frame="body_frd", validity=Status.VALID)
    before, acquisition = contract_to_dict(native), tracker.estimate(native)
    owner, captured = tracker.tracker.command, {}
    def command(state, reference, now, **kwargs):
        captured.update(state=state, gains=kwargs["translation_gains"])
        result = owner(state, reference, now, **kwargs)
        captured["action"] = result[0]
        return result
    monkeypatch.setattr(tracker.tracker, "command", command)
    action = tracker.command(native, 100.3, **reference_decision(native, 100.3))
    derived = captured["state"]
    assert captured["gains"] == (2., 2.)
    assert derived.position == pytest.approx(acquisition.position + .04 * acquisition.velocity)
    assert derived.rotation == pytest.approx(acquisition.rotation @ Rotation.from_rotvec(.04 * acquisition.omega_body).as_matrix())
    assert derived.timestamp == pytest.approx(2.34)
    world_change = derived.rotation @ (action.body_rates_flu_rad_s - captured["action"].body_rates_flu_rad_s)
    assert abs(world_change[0]) > .01 and world_change[1:] == pytest.approx([0., 0.], abs=1e-12)
    assert action.collective_force_N == captured["action"].collective_force_N
    assert contract_to_dict(native) == before
    diagnostic = tracker.last_diagnostic
    assert diagnostic["acquisition_stamp"] == before["stamp"]
    assert diagnostic["prediction"]["horizon_s"] == pytest.approx(.04)
    assert diagnostic["prediction"]["age_bounds_s"] == pytest.approx([.039, .041])
    assert diagnostic["prediction"]["decision_in_px4_clock_nominal_ns"] == 2_340_000_000
    assert not diagnostic["prediction"]["source_acquisition_rewritten"]
    # Passing revised bounds cannot silently retime this immutable sample.
    kwargs = reference_decision(native, 100.32)
    kwargs["native_age_bounds_s"] = (0., .02)
    with pytest.raises(ValueError, match="unchanged valid native time"):
        tracker.command(native, 100.32, **kwargs)


@pytest.mark.parametrize("defect", ["rate", "identity", "nonroll", "unbounded"])
def test_saved_reference_preparation_rejects_unsupported_model_and_reference(saved_reference_candidate, defect):
    from dataclasses import replace
    import numpy as np
    from reference_tracking import RATE_ADAPTER_PROFILE, _digest, prepare_rate_adapter, rate_adapter_model_identity

    candidate = saved_reference_candidate
    expected = _digest(rate_adapter_model_identity(candidate))
    if defect in ("nonroll", "unbounded"):
        class ChangedReference:
            def at(self, now):
                values = np.array(saved_reference_candidate.reference.at(now), copy=True)
                values[3, 0 if defect == "nonroll" else 1] = 100.
                return values
        candidate = replace(candidate, reference=ChangedReference())
    with pytest.raises(ValueError):
        prepare_rate_adapter(candidate, profile=RATE_ADAPTER_PROFILE,
            expected_model_sha256="0" * 64 if defect == "identity" else expected,
            rate_hz=40. if defect == "rate" else 50.)


def test_saved_reference_final_rate_limit_is_rejected_without_clipping(saved_reference_candidate, prepared_rate_adapter, monkeypatch):
    from dataclasses import replace
    from runtime_contracts import SourceIdentity, VehicleState
    from reference_tracking import SavedReferenceTracker
    unsafe = replace(prepared_rate_adapter, world_roll_rate_rad_s=(100.,) * len(prepared_rate_adapter.time_s))
    tracker = SavedReferenceTracker(saved_reference_candidate, hover_goal_ned_m=[0., 0., -1.],
        initial_yaw_rad=0., start_host_s=100., rate_hz=50., prepared_adapter=unsafe)
    native = VehicleState(SourceIdentity("mavlink:fixture:odometry", 0, 1, "estimator"), reference_stamp(),
        position_m=(0., 0., -1.), linear_velocity_m_s=(0., 0., 0.), orientation_wxyz=(1., 0., 0., 0.),
        angular_velocity_rad_s=(0., 0., 0.), angular_velocity_frame="body_frd", validity=Status.VALID)
    with pytest.raises(ValueError, match="original packet envelope"):
        tracker.command(native, 100., **reference_decision(native, 100.))


def native_monitor(monkeypatch):
    monkeypatch.setattr("telemetry.time.monotonic_ns", lambda: 5_000_000_000)
    receiver = Telemetry(bind=("127.0.0.1", 12000), peer=("127.0.0.1", 12001), system=1, ttl_s=.5)
    encoder = mav.MAVLink(None, srcSystem=1, srcComponent=1)

    def receive(message):
        decoded = mav.MAVLink(None).parse_buffer(message.pack(encoder))[0]
        receiver.observe(decoded, 5_000_000_000)

    receive(mav.MAVLink_heartbeat_message(2, mav.MAV_AUTOPILOT_PX4, 0, 0, 0, 3))
    return receiver, receive


@pytest.mark.parametrize("child_frame,expected", [(mav.MAV_FRAME_LOCAL_NED, (1., 0., 0.)),
                                                 (mav.MAV_FRAME_BODY_FRD, (0., 1., 0.))])
def test_native_odometry_packet_preserves_rates_sample_clock_and_replay(monkeypatch, tmp_path, child_frame, expected):
    from runtime_coordinator import RuntimeCoordinator, replay_runtime
    from runtime_contracts import Timestamp
    from runtime_events import RuntimeEventWriter

    receiver, receive = native_monitor(monkeypatch)
    receive(native_odometry(child_frame_id=child_frame))
    receive(native_health())
    status = receiver.status()
    json.dumps(status, allow_nan=False)
    state = vehicle_from_monitor(status)
    assert state.validity is Status.VALID and state.frame == "local_ned"
    assert state.position_m == (1., 2., -3.)
    assert state.linear_velocity_m_s == pytest.approx(expected, abs=1e-7)
    assert state.angular_velocity_rad_s == pytest.approx((.1, .2, .3))
    assert state.angular_velocity_frame == "body_frd"
    assert state.covariance is None and status["fields"]["ODOMETRY"]["pose_covariance"][1] is None
    assert status["fields"]["ODOMETRY"]["quality"] == 0  # Health came from explicit estimator flags.
    assert state.stamp.timestamp_ns == 1_234_567_000 and state.stamp.clock_domain == "px4_boot"
    assert state.stamp.semantic == "px4_odometry_timestamp_sample_us" and state.source.id.endswith(":odometry")
    assert telemetry_from_monitor(status, "host").position_stamp == state.stamp
    writer = RuntimeEventWriter(tmp_path, max_events=32, max_bytes=262144)
    runtime = RuntimeCoordinator(writer=writer)
    assert runtime.ingest("vehicle", state).accepted
    assert runtime.evaluate(state.stamp)["combined_state"]["vehicle"]["validity"] == "VALID"
    snapshot = runtime.evaluate(Timestamp(5_000_000_000, "linux_monotonic", "host", "evaluation"))
    assert snapshot["combined_state"]["vehicle"]["validity"] == "TIME_INCOMPATIBLE"
    writer.finish()
    assert replay_runtime(tmp_path)["derived_recomputed"]
    assert not receiver.send(native_odometry()) and receiver.sent == 0


def test_native_odometry_requires_health_and_registered_velocity_frame(monkeypatch):
    receiver, receive = native_monitor(monkeypatch)
    receive(native_odometry())
    assert vehicle_from_monitor(receiver.status()).reason == "estimator_health_unavailable"
    receive(native_health(flags=mav.ESTIMATOR_ATTITUDE))
    assert vehicle_from_monitor(receiver.status()).reason == "estimator_navigation_invalid"
    receive(native_health(time_usec=1_234_601))
    receive(native_odometry(time_usec=1_234_568, child_frame_id=mav.MAV_FRAME_LOCAL_ENU))
    assert vehicle_from_monitor(receiver.status()).reason == "odometry_velocity_frame_unregistered"
    receive(native_odometry(time_usec=1_234_569, frame_id=mav.MAV_FRAME_LOCAL_FRD,
                            child_frame_id=mav.MAV_FRAME_LOCAL_FRD))
    state = vehicle_from_monitor(receiver.status())
    assert state.frame == "local_frd" and state.reason == "odometry_pose_frame_unregistered"
    receive(native_odometry(time_usec=1_234_570, quality=-1))
    assert vehicle_from_monitor(receiver.status()).reason == "odometry_quality_failed"
    status = receiver.status()
    status["fields"]["ODOMETRY"]["valid"] = False
    status["fields"].update(monitor_telemetry()["fields"])
    assert vehicle_from_monitor(status).reason == "odometry_unavailable"  # Never fall back from observed odometry.


def test_native_odometry_reset_revokes_old_health_and_state_epoch(monkeypatch):
    receiver, receive = native_monitor(monkeypatch)
    receive(native_odometry())
    receive(native_health())
    before = vehicle_from_monitor(receiver.status())
    builder = StateBuilder()
    assert builder.update("vehicle", before).accepted
    receive(native_odometry(time_usec=1_234_568, reset_counter=4))
    invalid = vehicle_from_monitor(receiver.status())
    assert receiver.epoch == before.source.epoch + 1
    assert invalid.source.epoch == receiver.epoch and invalid.reason == "estimator_health_unavailable"
    assert invalid.stamp.clock_epoch != before.stamp.clock_epoch
    assert builder.update("vehicle", invalid).accepted
    assert builder.snapshot(invalid.stamp).vehicle.validity is Status.INVALID
    receive(native_health(time_usec=1_234_567))
    assert vehicle_from_monitor(receiver.status()).reason == "estimator_health_precedes_odometry_epoch"
    receive(native_health(time_usec=1_234_602))
    current = vehicle_from_monitor(receiver.status())
    assert current.validity is Status.VALID and builder.update("vehicle", current).accepted
    assert builder.update("vehicle", before).reason == "old_source_epoch"
    receive(native_odometry(time_usec=100, reset_counter=4))
    assert receiver.epoch == before.source.epoch + 2
    assert vehicle_from_monitor(receiver.status()).reason == "estimator_health_unavailable"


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


def native_pose():
    half = math.sqrt(.5)
    return dict(timestamp_ns="1403715893784058112", tx=1., ty=2., tz=3.,
                qw=half, qx=half, qy=0., qz=0., vx=1., vy=2., vz=3.,
                camera_to_imu_offset_s=.0123, timestamp_imu_seconds=1403715893.796358,
                visual_update=1)


def native_summary():
    return dict(backend="OpenVINS", upstream_commit="69488123ed9362dd44b6f28e7f4680abbff1442b",
        first_initialized_timestamp_ns=1403715893784058112,
        quaternion_convention="native_OpenVINS_JPL_q_GtoI_reordered_wxyz",
        position_convention="p_IinG_m", timestamp_contract="original_camera_integer_ns; IMU_clock=CAM_clock+estimated_offset")


def pose_registration(source_id="analytic-native", source_epoch=2, clock_epoch="camera-session"):
    return dict(id="analytic-only", source_id=source_id, source_epoch=source_epoch, clock_epoch=clock_epoch,
        parent_frame="local_ned", q_parent_from_G_wxyz=[1., 0., 0., 0.], p_G_in_parent_m=[0., 0., 0.],
        q_imu_from_body_wxyz=[1., 0., 0., 0.], p_body_in_imu_m=[0., 0., 0.])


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


def test_actual_openvins_native_pose_requires_explicit_frame_registration():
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
    # Identity transforms are an analytic conversion check, not this dataset's
    # measured FRD mounting or a registration to a real flight-controller map.
    registration = pose_registration("euroc-v103-candidate", 0, "euroc-v103-candidate")
    registered = vio_from_native_pose(row, summary, "euroc-v103-candidate", 0, registration=registration)
    assert registered.orientation_wxyz == pytest.approx(tuple(float(row[key]) for key in ("qw", "qx", "qy", "qz")))
    assert registered.position_m == observed.position_m
    assert registered.linear_velocity_m_s == observed.linear_velocity_m_s
    assert registered.stamp == observed.stamp
    assert registered.validity is Status.INVALID and registered.tracking_health == "UNKNOWN"
    assert registered.covariance is None and registered.angular_velocity_rad_s is None


@pytest.mark.parametrize("lever,position,velocity", [
    ([0., 0., 0.], (8., 21., 33.), (-2., 1., 3.)),
    ([0., 1., 0.], (8., 21., 34.), None),
])
def test_native_pose_registration_composes_noncommuting_frames_and_preserves_clock(lever, position, velocity):
    row, summary, registration = native_pose(), native_summary(), pose_registration()
    before = deepcopy(row)
    half = math.sqrt(.5)
    # R_parent_from_G = Rz(90), R_G_from_I = Rx(90), R_I_from_body = Ry(90).
    # Their product maps body X to -parent X, Y to Z, and Z to Y.
    registration.update(q_parent_from_G_wxyz=[half, 0., 0., half], p_G_in_parent_m=[10., 20., 30.],
                        q_imu_from_body_wxyz=[half, 0., half, 0.], p_body_in_imu_m=lever)
    summary["operational_validity"] = "PASS"  # Not a qualified per-state tracking signal.
    result = vio_from_native_pose(row, summary, "analytic-native", 7, registration=registration,
                                  source_epoch=2, clock_epoch="camera-session")
    assert result.orientation_wxyz == pytest.approx((0., 0., half, half))
    assert result.position_m == pytest.approx(position)
    assert result.linear_velocity_m_s == (None if velocity is None else pytest.approx(velocity))
    assert result.frame == "local_ned" and result.source.epoch == 2 and result.source.sequence == 7
    assert result.stamp.timestamp_ns == 1403715893784058112
    assert result.stamp.clock_domain == "dataset_camera" and result.stamp.clock_epoch == "camera-session"
    assert result.stamp.semantic == "original_camera_integer_ns"
    assert result.validity is Status.INVALID and result.tracking_health == "UNKNOWN"
    assert result.covariance is None and result.angular_velocity_rad_s is None
    assert result.reason == ("body_velocity_requires_synchronized_imu_rate" if velocity is None else
                             "native_tracking_health_unqualified")
    assert row == before and contract_from_dict(contract_to_dict(result)) == result
    registration["p_G_in_parent_m"][0] += 1
    changed = vio_from_native_pose(row, summary, "analytic-native", 8, registration=registration,
                                  source_epoch=2, clock_epoch="camera-session")
    assert changed.source.id != result.source.id


@pytest.mark.parametrize("defect", ["missing_mount", "nonunit_rotation", "native_rotation", "nonfinite_shift",
                                     "source_id", "source_epoch", "clock_epoch", "unpinned_producer", "float_timestamp"])
def test_native_pose_rejects_incomplete_or_mismatched_registration(defect):
    row, summary, registration = native_pose(), native_summary(), pose_registration()
    if defect == "missing_mount":
        registration.pop("q_imu_from_body_wxyz")
    elif defect == "nonunit_rotation":
        registration["q_parent_from_G_wxyz"] = [2., 0., 0., 0.]
    elif defect == "native_rotation":
        row.update(qw=2., qx=0.)
    elif defect == "nonfinite_shift":
        registration["p_G_in_parent_m"][1] = float("nan")
    elif defect in ("source_id", "source_epoch", "clock_epoch"):
        registration[defect] = 3 if defect == "source_epoch" else "other-session"
    elif defect == "unpinned_producer":
        summary["upstream_commit"] = "unknown"
    else:
        row["timestamp_ns"] = float(row["timestamp_ns"])
    with pytest.raises(ValueError):
        vio_from_native_pose(row, summary, "analytic-native", 7, registration=registration,
                             source_epoch=2, clock_epoch="camera-session")


def test_unknown_native_convention_cannot_be_fixed_by_supplying_registration():
    summary = native_summary()
    summary["quaternion_convention"] = "unknown"
    result = vio_from_native_pose(native_pose(), summary, "analytic-native", 7,
                                  registration=pose_registration(), source_epoch=2, clock_epoch="camera-session")
    assert result.orientation_wxyz is None and result.frame == "openvins_G"
    assert result.validity is Status.INVALID and result.reason == "native_openvins_convention_unknown"


@pytest.mark.parametrize("row", [
    {"link": "NOT_CONFIGURED"}, {"link": "STALE"},
    {"link": "LIVE", "fields": {"LOCAL_POSITION_NED": {"fc_boot_ms": 123}}},
])
def test_unconfigured_monitor_telemetry_has_no_vehicle_provenance(row):
    assert vehicle_from_monitor(row) is None
    assert telemetry_from_monitor(row, "boot") is None
