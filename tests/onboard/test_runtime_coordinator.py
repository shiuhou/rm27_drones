"""Runtime entry composition, fail-closed admission and deterministic replay."""
from dataclasses import replace
from pathlib import Path
import json
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "onboard/python"),
                str(ROOT / "components/rm27_tracking_rk3576/src")]
from runtime_coordinator import RuntimeCoordinator, refresh_cached_snapshot, replay_runtime
from runtime_contracts import (SourceIdentity, Status, Timestamp, VehicleState,
                               ClockMapping, SynchronizedTimestamp)
from runtime_events import RecordingLimit, RuntimeEventWriter, read_events
from runtime_interfaces import NavigationCommand


def stamp(t=100, epoch="scene-0"):
    return Timestamp(t, "simulation", epoch, "simulation_state")


def vehicle(sequence=1, t=100, epoch=0):
    return VehicleState(SourceIdentity("vio", epoch, sequence, "estimator"), stamp(t),
        position_m=(1., 2., 3.), orientation_wxyz=(1., 0., 0., 0.),
        linear_velocity_m_s=(0., 0., 0.), estimator_id="test-vio", validity=Status.VALID)


def test_empty_runtime_and_json_serialization():
    snapshot = RuntimeCoordinator().evaluate(stamp())
    assert snapshot["queue_depth"] == 0
    assert not any(snapshot["observation"]["validity_mask"].values())
    assert snapshot["arbitration"]["fallback_state"] == "NO_AUTHORITY"
    json.dumps(snapshot, allow_nan=False)


def test_dedup_and_independent_masks(tmp_path):
    writer = RuntimeEventWriter(tmp_path)
    runtime = RuntimeCoordinator(writer=writer)
    assert runtime.ingest("vehicle", vehicle()).accepted
    assert runtime.ingest("vehicle", vehicle()).accepted
    snapshot = runtime.evaluate(stamp(110))
    assert writer.stats["event_count"] == 5
    assert snapshot["queue_depth"] == 1
    assert snapshot["observation"]["validity_mask"] == {
        "vehicle": True, "visual": False, "estimator": False, "telemetry": False}
    writer.finish()
    assert replay_runtime(tmp_path)["derived_recomputed"]


def test_changed_validity_same_identity_fails_closed_and_recovers():
    runtime = RuntimeCoordinator()
    runtime.ingest("vehicle", vehicle())
    invalid = replace(vehicle(), validity=Status.INVALID, reason="lost_source")
    assert not runtime.ingest("vehicle", invalid).accepted
    snapshot = runtime.evaluate(stamp(110))
    assert snapshot["combined_state"]["vehicle"]["validity"] == "INVALID"
    assert not snapshot["observation"]["validity_mask"]["vehicle"]
    assert runtime.ingest("vehicle", vehicle(sequence=2, t=120)).accepted
    assert runtime.evaluate(stamp(130))["observation"]["validity_mask"]["vehicle"]


@pytest.mark.parametrize("bad,reason", [
    (vehicle(sequence=0), "out_of_order_sequence"),
    (vehicle(sequence=2, t=99), "out_of_order_timestamp"),
    (replace(vehicle(sequence=2), stamp=stamp(epoch="other")), "clock_changed_without_source_epoch"),
])
def test_rejection_record_replay(tmp_path, bad, reason):
    writer = RuntimeEventWriter(tmp_path)
    runtime = RuntimeCoordinator(writer=writer)
    runtime.ingest("vehicle", vehicle())
    assert runtime.ingest("vehicle", bad).reason == reason
    runtime.evaluate(stamp(110))
    writer.finish()
    assert replay_runtime(tmp_path)["passed"]


def test_ttl_epoch_and_unknown_clock():
    runtime = RuntimeCoordinator()
    runtime.ingest("vehicle", vehicle())
    assert runtime.evaluate(stamp(2_000_000_100))["combined_state"]["vehicle"]["validity"] == "STALE"
    assert runtime.evaluate(stamp(110, "other"))["combined_state"]["vehicle"]["validity"] == "TIME_INCOMPATIBLE"
    assert runtime.ingest("vehicle", vehicle(sequence=0, t=120, epoch=1)).accepted
    assert not runtime.ingest("vehicle", vehicle(sequence=3, t=130)).accepted


@pytest.mark.parametrize("mapped", [False, True])
def test_cross_clock_replay_preserves_native_time_and_mapping_evidence(tmp_path, mapped):
    proof = ClockMapping("fc:boot=0", "host-0", 10_000_000_000, 2_000_000_000,
                         10_020_000_000, 1_000_000, 1000, 11_020_000_000, 3, 3)
    native = SynchronizedTimestamp(2_100_000_000, "px4_boot", "fc:boot=0", "sample",
                                   proof if mapped else None)
    value = replace(vehicle(), stamp=native)
    writer = RuntimeEventWriter(tmp_path)
    runtime = RuntimeCoordinator(writer=writer)
    assert runtime.ingest("vehicle", value).accepted
    now = Timestamp(10_190_000_000, "linux_monotonic", "host-0", "evaluation")
    first = runtime.evaluate(now)
    assert first["observation"]["validity_mask"]["vehicle"] is mapped
    expired = runtime.evaluate(replace(now, timestamp_ns=proof.expires_host_ns))
    assert expired["combined_state"]["vehicle"]["validity"] == "TIME_INCOMPATIBLE"
    writer.finish()
    events = list(read_events(tmp_path))
    assert events[0].payload == value
    assert events[0].stamp == native
    assert events[0].payload.stamp.mapping == (proof if mapped else None)
    replay = replay_runtime(tmp_path)
    assert replay["passed"] and replay["derived_recomputed"]
    assert (replay["source_events"], replay["derived_events"]) == (3, 6)


def test_cached_mapping_rechecks_uncertainty_and_expiry_without_renewing_source():
    proof = ClockMapping("fc:boot=0", "host-0", 10_000_000_000, 2_000_000_000,
                         10_020_000_000, 1_000_000, 1000, 11_020_000_000, 3, 3)
    native = SynchronizedTimestamp(2_100_000_000, "px4_boot", "fc:boot=0", "sample", proof)
    runtime = RuntimeCoordinator(ttl_s={"vehicle": .1, "vio": 1., "perception": 1., "telemetry": 1.})
    runtime.ingest("vehicle", replace(vehicle(), stamp=native))
    now = Timestamp(10_190_000_000, "linux_monotonic", "host-0", "evaluation")
    original = runtime.evaluate(now)
    assert original["observation"]["validity_mask"]["vehicle"]
    stale = refresh_cached_snapshot(original, replace(now, timestamp_ns=10_200_000_000), max_age_s=2.)
    assert stale["cache"]["valid"]
    assert stale["combined_state"]["vehicle"]["age_s"] == pytest.approx(.09)
    assert stale["combined_state"]["vehicle"]["validity"] == "STALE"
    expired = refresh_cached_snapshot(original, replace(now, timestamp_ns=proof.expires_host_ns), max_age_s=2.)
    assert expired["cache"]["valid"]
    assert expired["combined_state"]["vehicle"]["validity"] == "TIME_INCOMPATIBLE"
    assert expired["evaluated_at"] == original["evaluated_at"]
    assert expired["combined_state"]["vehicle"]["value"] == original["combined_state"]["vehicle"]["value"]


def test_explicit_reset_revokes_old_mapping_before_a_new_sample_and_replays(tmp_path):
    proof = ClockMapping("fc:boot=0", "host-0", 10_000_000_000, 2_000_000_000,
                         10_020_000_000, 1_000_000, 1000, 11_020_000_000, 3, 3)
    native = SynchronizedTimestamp(2_100_000_000, "px4_boot", "fc:boot=0", "sample", proof)
    writer = RuntimeEventWriter(tmp_path)
    runtime = RuntimeCoordinator(writer=writer)
    runtime.ingest("vehicle", replace(vehicle(), stamp=native))
    now = Timestamp(10_190_000_000, "linux_monotonic", "host-0", "evaluation")
    assert runtime.evaluate(now)["observation"]["validity_mask"]["vehicle"]
    reset_time = replace(now, timestamp_ns=10_200_000_000, semantic="source_reset_observed")
    runtime.reset_channel("vehicle", reset_time, "telemetry_epoch_changed")
    empty = runtime.evaluate(reset_time)
    assert empty["queue_depth"] == 0 and empty["admissions"] == {}
    assert empty["combined_state"]["vehicle"]["value"] is None
    assert empty["combined_state"]["vehicle"]["validity"] == "SOURCE_UNAVAILABLE"
    assert not empty["observation"]["validity_mask"]["vehicle"]
    reset_sample = replace(native, timestamp_ns=100_000_000, clock_epoch="fc:boot=1", mapping=None)
    assert runtime.ingest("vehicle", replace(vehicle(sequence=0, epoch=1), stamp=reset_sample)).accepted
    assert runtime.evaluate(reset_time)["combined_state"]["vehicle"]["validity"] == "TIME_INCOMPATIBLE"
    writer.finish()
    reset_events = [event for event in read_events(tmp_path) if event.event_type == "channel_reset"]
    assert len(reset_events) == 1 and reset_events[0].stamp == reset_time
    assert reset_events[0].payload == {"channel": "vehicle", "reason": "telemetry_epoch_changed"}
    assert replay_runtime(tmp_path)["derived_recomputed"]


def test_source_write_failure_leaves_runtime_unchanged(tmp_path):
    writer = RuntimeEventWriter(tmp_path, max_bytes=1)
    runtime = RuntimeCoordinator(writer=writer)
    assert runtime.ingest("vehicle", vehicle()).accepted
    assert runtime.builder.depth == 1
    assert runtime.recording_error
    assert runtime.writer is None
    assert not writer.stats["complete"]
    assert runtime.evaluate(stamp(110))["observation"]["validity_mask"]["vehicle"]


def test_mock_proposal_and_expiration_replay(tmp_path):
    writer = RuntimeEventWriter(tmp_path)
    runtime = RuntimeCoordinator(writer=writer)
    command = NavigationCommand(SourceIdentity("navigation", 0, 1, "interface"), stamp(),
        200, "local_ned", (1., 2., 3.), 0., Status.VALID)
    first = runtime.evaluate(stamp(110), commands=(command,))
    assert first["arbitration"]["fallback_state"] == "PROPOSED_ONLY"
    assert first["arbitration"]["passive"]
    assert runtime.evaluate(stamp(200), commands=(command,))["arbitration"]["fallback_state"] == "NO_AUTHORITY"
    writer.finish()
    assert replay_runtime(tmp_path)["derived_events"] == 6


@pytest.mark.parametrize("now", [stamp(2_000_000_100), stamp(110, "other")])
def test_cache_expiry_preserves_original_identity_and_clears_masks(now):
    runtime = RuntimeCoordinator()
    runtime.ingest("vehicle", vehicle())
    original = runtime.evaluate(stamp(110))
    fresh = refresh_cached_snapshot(original, stamp(120), max_age_s=1)
    assert fresh["observation"]["validity_mask"]["vehicle"]
    assert fresh["combined_state"]["vehicle"]["age_s"] == 20 / 1e9
    expired = refresh_cached_snapshot(original, now, max_age_s=1)
    assert expired["evaluated_at"] == original["evaluated_at"]
    assert expired["combined_state"]["vehicle"]["value"] == original["combined_state"]["vehicle"]["value"]
    assert not any(expired["observation"]["validity_mask"].values())
    assert original["observation"]["validity_mask"]["vehicle"]
    assert expired["arbitration"]["command"] is None
    json.dumps(expired, allow_nan=False)


def test_health_transitions_are_bounded_and_replay_typed_health(tmp_path):
    from monitor import HealthState, ModuleHealth, SystemHealth
    module = ModuleHealth(HealthState.LIVE, True, 100, "scene-0", "receipt", 0., 1., None)
    health = SystemHealth(1, 110, "simulation", "scene-0", {"vision": module})
    writer = RuntimeEventWriter(tmp_path)
    runtime = RuntimeCoordinator(writer=writer)
    first = runtime.evaluate(stamp(110), health, {"mode": "test"})
    assert first["observation"]["health"]["contract_type"] == "SystemHealth"
    runtime.evaluate(stamp(120), replace(health, evaluated_monotonic_ns=120))
    runtime.evaluate(stamp(130), replace(health, modules={"vision": replace(module, state=HealthState.STALE)}))
    writer.finish()
    events = list(read_events(tmp_path))
    assert sum(event.event_type == "health_transition" for event in events) == 2
    assert replay_runtime(tmp_path)["passed"]


def test_stopped_runtime_clears_masks_even_when_snapshot_is_recent():
    runtime = RuntimeCoordinator()
    runtime.ingest("vehicle", vehicle())
    original = runtime.evaluate(stamp(110))
    invalid = refresh_cached_snapshot(original, stamp(110), max_age_s=1., available=False)
    assert not any(invalid["observation"]["validity_mask"].values())
    assert invalid["evaluated_at"] == original["evaluated_at"]


def test_fresh_status_rechecks_individual_source_ttl():
    runtime = RuntimeCoordinator(ttl_s={"vehicle": .01, "vio": 1., "perception": 1., "telemetry": 1.})
    runtime.ingest("vehicle", vehicle())
    original = runtime.evaluate(stamp(110))
    refreshed = refresh_cached_snapshot(original, stamp(20_000_100), max_age_s=1.)
    assert refreshed["cache"]["valid"]
    assert refreshed["combined_state"]["vehicle"]["validity"] == "STALE"
    assert not refreshed["observation"]["validity_mask"]["vehicle"]
    assert refreshed["evaluated_at"] == original["evaluated_at"]


def test_forced_invalidation_cannot_keep_rejected_or_valid_mask_active():
    runtime = RuntimeCoordinator()
    runtime.ingest("vehicle", vehicle())
    original = runtime.evaluate(stamp(110))
    expired = refresh_cached_snapshot(original, stamp(110), max_age_s=1., force_invalid=True)
    assert not any(expired["observation"]["validity_mask"].values())


@pytest.mark.parametrize("health_state", ["STOPPED", "FAILED", "STALE"])
def test_terminal_monitor_revokes_all_channels_and_proposals_with_replay(tmp_path, health_state):
    from monitor import HealthState, ModuleHealth, SystemHealth
    from runtime_contracts import VIOState
    module = ModuleHealth(HealthState(health_state), False, 100, "scene-0", "receipt", .0, 1., None)
    health = SystemHealth(1, 110, "simulation", "scene-0", {"monitor": module})
    writer = RuntimeEventWriter(tmp_path)
    runtime = RuntimeCoordinator(writer=writer)
    runtime.ingest("vehicle", vehicle())
    vio = VIOState(SourceIdentity("openvins", 0, 1, "estimator"), stamp(),
        position_m=(1., 2., 3.), orientation_wxyz=(1., 0., 0., 0.),
        linear_velocity_m_s=(0., 0., 0.), estimator_id="openvins", validity=Status.VALID,
        initialized=True, tracking_health="TRACKING")
    runtime.ingest("vio", vio)
    command = NavigationCommand(SourceIdentity("navigation", 0, 1, "interface"), stamp(),
        200, "local_ned", (1., 2., 3.), 0., Status.VALID)
    snapshot = runtime.evaluate(stamp(110), health, commands=(command,))
    assert not any(snapshot["observation"]["validity_mask"].values())
    assert snapshot["arbitration"]["command"] is None
    assert snapshot["arbitration"]["fallback_state"] == "NO_AUTHORITY"
    assert snapshot["combined_state"]["vio"]["value"]["validity"] == "VALID"
    writer.finish()
    assert replay_runtime(tmp_path)["passed"]


def test_real_nav_vio_camera_producers_record_and_replay_without_source_fusion(tmp_path):
    import csv
    from itertools import islice
    from runtime_adapters import perception_from_monitor, perception_from_nav, vio_from_native_pose

    nav_path = ROOT / "onboard/.agents/runs/onb-nav-01/nominal/vision/results.jsonl"
    camera_path = ROOT / "onboard/.agents/runs/onb-perception-02/native-720p/recording/frames.jsonl"
    vio_directory = ROOT / "onboard/.agents/runs/onb-vio-02/board/v103-candidate-viz-off-r1-vio"
    required = (nav_path, camera_path, vio_directory / "poses.csv", vio_directory / "summary.json")
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        pytest.skip("Existing producer evidence unavailable: " + ", ".join(missing))
    with nav_path.open() as stream:
        rows = (json.loads(line) for line in islice(stream, 128))
        nav_row = next((row for row in rows if row["estimate"]["pixel_measurement"]["valid"]), None)
    assert nav_row is not None, "No direct NAV pixel in first 128 recorded rows"
    with camera_path.open() as stream:
        camera_frame = json.loads(stream.readline(65537))
    with (vio_directory / "poses.csv").open() as stream:
        pose = next(csv.DictReader(stream))
    summary_text = (vio_directory / "summary.json").read_text()
    assert len(summary_text) < 65536
    summary = json.loads(summary_text)
    visual = perception_from_nav(nav_row, "recorded-sim", "recorded-host")
    vio = vio_from_native_pose(pose, summary, "euroc-v103-candidate", 0)
    camera = perception_from_monitor({
        "source_id": "recorded-usb-camera", "source_sequence": camera_frame["source_sequence"],
        "stream_epoch": camera_frame["stream_id"],
        "source_time": {"timestamp_ns": camera_frame["timestamp_ns"],
                        "clock_domain": camera_frame["clock_domain"],
                        "clock_epoch": "recorded-camera-epoch", "semantic": camera_frame["timestamp_semantic"]},
        "last_received_ns": camera_frame["received_monotonic_ns"],
        "processing_completed_monotonic_ns": None,
        "width": camera_frame["format"]["width"], "height": camera_frame["format"]["height"],
        "result": {"kind": "none", "state": "UNKNOWN", "center_px": None}}, "recorded-host")
    writer = RuntimeEventWriter(tmp_path, max_events=32, max_bytes=262144)
    runtime = RuntimeCoordinator(writer=writer)
    assert runtime.ingest("perception", visual).accepted
    assert runtime.ingest("vio", vio).accepted
    ground_truth = replace(vehicle(), source=SourceIdentity("simulation-evaluation", 0, 0, "ground_truth"))
    assert runtime.ingest("vehicle", ground_truth).reason == "evaluation_ground_truth"
    snapshot = runtime.evaluate(visual.stamp)
    assert snapshot["observation"]["validity_mask"]["visual"]
    assert not snapshot["observation"]["validity_mask"]["estimator"]
    assert snapshot["combined_state"]["vehicle"]["value"] is None
    assert snapshot["combined_state"]["vio"]["value"]["validity"] == "INVALID"
    assert snapshot["combined_state"]["vio"]["value"]["orientation_wxyz"] is None
    # Independent camera epochs cannot silently replace the simulation stream.
    assert runtime.ingest("perception", camera).reason == "source_changed_requires_reset"
    isolated = runtime.evaluate(camera.stamp)
    assert not any(isolated["observation"]["validity_mask"].values())
    writer.finish()
    events = list(read_events(tmp_path))
    sources = [event for event in events if not event.derived]
    assert sources[0].payload == visual
    assert sources[1].payload == vio
    assert sources[4].payload == camera
    assert visual.source.sequence == nav_row["source_sequence"]
    assert visual.stamp.timestamp_ns == nav_row["metadata"]["timestamp_ns"]
    assert vio.stamp.timestamp_ns == int(pose["timestamp_ns"])
    assert camera.receipt_stamp.timestamp_ns == camera_frame["received_monotonic_ns"]
    assert camera.stamp.timestamp_ns == camera_frame["timestamp_ns"]
    first = replay_runtime(tmp_path)
    assert first == replay_runtime(tmp_path)
    assert first["derived_recomputed"] and first["source_events"] == 6
