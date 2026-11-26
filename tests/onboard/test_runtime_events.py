"""Identity-preserving runtime sidecar and deterministic typed-state replay."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "onboard/python"),
                str(ROOT / "components/rm27_tracking_rk3576/src")]
from runtime_contracts import SourceIdentity, Status, Timestamp, VehicleState
from runtime_events import (EVENT_FILE, MANIFEST_FILE, EventEnvelope,
                            RecordingLimit, RuntimeEventWriter, read_events, verify_replay)
from runtime_state import ObservationBuilder, StateBuilder


def stamp(t=100):
    return Timestamp(t, "simulation", "scene-0", "simulation_state")


def vehicle(sequence=1, t=100, epoch=0, kind="estimator"):
    return VehicleState(SourceIdentity("vio", epoch, sequence, kind), stamp(t),
                        position_m=(1., 2., 3.), orientation_wxyz=(1., 0., 0., 0.),
                        linear_velocity_m_s=(0., 0., 0.), estimator_id="test-vio",
                        validity=Status.VALID)


def source_event(value=None):
    value = vehicle() if value is None else value
    return EventEnvelope("vehicle", value.source, value.stamp, value.validity, value, False)


def evaluation(sequence=1, t=110):
    return EventEnvelope("evaluation", SourceIdentity("runtime", 0, sequence, "interface"),
                         stamp(t), Status.VALID, {}, False)


def processor():
    state, observation = StateBuilder(), ObservationBuilder()

    def process(event):
        if event.event_type == "vehicle":
            state.update("vehicle", event.payload)
            return ()
        combined = state.snapshot(event.stamp)
        identity = SourceIdentity("runtime", 0, event.source.sequence, "derived")
        return (EventEnvelope("combined_state", identity, event.stamp, combined.vehicle.validity,
                              combined, True),
                EventEnvelope("observation", identity, event.stamp, combined.vehicle.validity,
                              observation.build(combined), True))
    return process


def record_state(output, sources):
    process = processor()
    with RuntimeEventWriter(output, max_bytes=100000) as writer:
        for event in sources:
            writer.append(event)
            for derived in process(event):
                writer.append(derived)


def test_same_source_timestamps_and_derived_state_recompute(tmp_path):
    record_state(tmp_path, (source_event(), evaluation()))
    events = list(read_events(tmp_path))
    assert len(events) == 4
    assert events[0].payload.stamp.timestamp_ns == 100
    assert events[1].stamp.timestamp_ns == 110
    assert events[2].payload.perception.value is None
    first = verify_replay(tmp_path, processor())
    second = verify_replay(tmp_path, processor())
    assert first == second
    assert first["source_events"] == 2 and first["derived_events"] == 2
    assert first["derived_recomputed"] is True


def test_sidecar_reuses_output_and_leaves_camera_recording_untouched(tmp_path):
    payload = tmp_path / "payload.bin"
    payload.write_bytes(b"existing raw camera evidence")
    with RuntimeEventWriter(tmp_path) as writer:
        assert writer.append(source_event()) == 0
    assert payload.read_bytes() == b"existing raw camera evidence"
    with pytest.raises(FileExistsError):
        RuntimeEventWriter(tmp_path)
    assert len(list(read_events(tmp_path))) == 1


def test_original_arrival_order_preserves_rejected_out_of_order_input(tmp_path):
    record_state(tmp_path, (source_event(vehicle(2, 200)), source_event(vehicle(1, 100)), evaluation(t=210)))
    events = list(read_events(tmp_path))
    assert [row.source.sequence for row in events[:2]] == [2, 1]
    assert events[3].payload.vehicle.value.source.sequence == 2
    assert verify_replay(tmp_path, processor())["passed"]


def test_ground_truth_recorded_as_input_cannot_enter_derived_observation(tmp_path):
    record_state(tmp_path, (source_event(vehicle(kind="ground_truth")), evaluation()))
    events = list(read_events(tmp_path))
    assert events[0].payload.source.kind == "ground_truth"
    assert events[-1].payload.vehicle.value is None
    assert events[-1].payload.validity_mask["vehicle"] is False
    assert verify_replay(tmp_path, processor())["passed"]


def test_old_and_new_source_epochs_replay_without_retimestamping(tmp_path):
    record_state(tmp_path, (source_event(vehicle(9, 900)), source_event(vehicle(0, 10, epoch=1)),
                            source_event(vehicle(10, 1000)), evaluation(t=20)))
    events = list(read_events(tmp_path))
    assert events[4].payload.vehicle.value.source.epoch == 1
    assert events[4].payload.vehicle.value.stamp.timestamp_ns == 10
    assert verify_replay(tmp_path, processor())["passed"]


def test_recording_limit_never_writes_partial_event(tmp_path):
    with RuntimeEventWriter(tmp_path, max_events=1) as writer:
        writer.append(source_event())
        size = writer.bytes
        with pytest.raises(RecordingLimit):
            writer.append(source_event(vehicle(2, 200)))
        assert writer.bytes == size
    assert len(list(read_events(tmp_path))) == 1


def test_byte_limit_precedes_whole_first_event(tmp_path):
    with RuntimeEventWriter(tmp_path, max_bytes=10) as writer:
        with pytest.raises(RecordingLimit):
            writer.append(source_event())
    assert list(read_events(tmp_path)) == []


def test_incomplete_recording_requires_explicit_permission(tmp_path):
    writer = RuntimeEventWriter(tmp_path)
    writer.append(source_event())
    writer.finish(complete=False, reason="injected interruption")
    with pytest.raises(ValueError, match="incomplete"):
        list(read_events(tmp_path))
    assert list(read_events(tmp_path, allow_incomplete=True)) == [source_event()]


@pytest.mark.parametrize("mutation", ["hash", "ordinal", "truncated", "count", "stream_hash"])
def test_storage_corruption_is_rejected(tmp_path, mutation):
    with RuntimeEventWriter(tmp_path) as writer:
        writer.append(source_event())
    event_path, manifest_path = tmp_path / EVENT_FILE, tmp_path / MANIFEST_FILE
    row = json.loads(event_path.read_text())
    manifest = json.loads(manifest_path.read_text())
    if mutation == "hash":
        row["event"]["stamp"]["timestamp_ns"] += 1
    elif mutation == "ordinal":
        row["record_sequence"] += 1
    elif mutation == "truncated":
        event_path.write_bytes(event_path.read_bytes()[:-1])
    elif mutation == "count":
        manifest["event_count"] += 1
    else:
        manifest["stream_sha256"] = "0" * 64
    if mutation in ("hash", "ordinal"):
        event_path.write_text(json.dumps(row) + "\n")
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        list(read_events(tmp_path))


def test_derived_replay_mismatch_is_detected(tmp_path):
    record_state(tmp_path, (source_event(), evaluation()))
    actual = processor()

    def mismatched(event):
        return [replace(row, validity=Status.INVALID) for row in actual(event)]

    with pytest.raises(ValueError, match="differs"):
        verify_replay(tmp_path, mismatched)


def test_integrity_only_replay_scope_is_explicit(tmp_path):
    record_state(tmp_path, (source_event(), evaluation()))
    result = verify_replay(tmp_path)
    assert result["passed"] and not result["derived_recomputed"]
    assert "integrity only" in result["scope"]


@pytest.mark.parametrize("mutation", ["unknown_field", "unknown_schema", "untyped_payload", "wrong_source", "wrong_stamp"])
def test_envelope_schema_and_payload_lineage_are_checked(mutation):
    row = source_event().to_dict()
    if mutation == "unknown_field":
        row["unexpected"] = True
    elif mutation == "unknown_schema":
        row["schema_version"] = 2
    elif mutation == "untyped_payload":
        row["payload"] = {}
    elif mutation == "wrong_source":
        row["source"]["sequence"] += 1
    else:
        row["stamp"]["timestamp_ns"] += 1
    with pytest.raises(ValueError):
        EventEnvelope.from_dict(row)


def test_nonfinite_metadata_is_rejected_before_any_events(tmp_path):
    with pytest.raises(ValueError, match="nonfinite"):
        RuntimeEventWriter(tmp_path, metadata={"bad": float("nan")})


def test_existing_health_type_roundtrip(tmp_path):
    from monitor import ModuleHealth, SystemHealth, HealthState
    health = SystemHealth(1, 100, "linux_monotonic", "boot-0", {
        "camera": ModuleHealth(HealthState.LIVE, True, 100, "boot-0", "receipt", 0., 1., None)})
    event = EventEnvelope("health", SourceIdentity("health", 0, 0, "derived"),
                          Timestamp(100, "linux_monotonic", "boot-0", "evaluation"),
                          Status.VALID, health, True)
    with RuntimeEventWriter(tmp_path) as writer:
        writer.append(event)
    replayed = list(read_events(tmp_path))
    assert replayed == [event]
    assert type(replayed[0].payload) is SystemHealth
