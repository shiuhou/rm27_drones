"""Versioned runtime-event sidecar for the existing bounded recording output.

Image payloads remain in rm27_tracking.recording. This sidecar shares its
complete-write and capacity/failure behavior and never rewrites source time.
"""
from collections import deque
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any

from rm27_tracking.recording import RecordingLimit, RecordingWriteError, _write_all
from runtime_contracts import (SourceIdentity, Status, Timestamp,
                               contract_from_dict, contract_to_dict)

SCHEMA_VERSION = 1
KIND = "rm27_runtime_event_sidecar"
EVENT_FILE = "runtime-events.jsonl"
MANIFEST_FILE = "runtime-events-manifest.json"
MAX_EVENT_BYTES = 1024 * 1024
DEFAULT_MAX_BYTES = 16 * 1024 * 1024
MAX_REPLAY_BYTES = 64 * 1024 * 1024
EVENT_TYPES = {
    "vehicle": "VehicleState", "perception": "PerceptionMeasurement",
    "vio": "VIOState", "telemetry": "TelemetryState", "combined_state": "CombinedState",
    "observation": "Observation", "navigation": "NavigationCommand",
    "arbitration": "ArbitrationDecision", "health": "SystemHealth",
    "health_transition": "dict", "evaluation": "dict", "channel_reset": "dict",
}


def _integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} requires an integer >= {minimum}")


def _nonfinite(value):
    raise ValueError(f"Runtime event contains nonfinite JSON value {value}")


def _json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


@dataclass(frozen=True)
class EventEnvelope:
    event_type: str
    source: SourceIdentity
    stamp: Timestamp
    validity: Status
    payload: Any
    derived: bool
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Unsupported runtime event schema")
        if self.event_type not in EVENT_TYPES or type(self.derived) is not bool:
            raise ValueError("Runtime event requires a registered type and explicit provenance")
        if not isinstance(self.source, SourceIdentity) or not isinstance(self.stamp, Timestamp):
            raise ValueError("Runtime event requires typed source and time")
        if not isinstance(self.validity, Status):
            raise ValueError("Runtime event requires typed validity")
        if type(self.payload).__name__ != EVENT_TYPES[self.event_type]:
            raise ValueError("Runtime event payload disagrees with its registered contract")
        if hasattr(self.payload, "source") and self.payload.source != self.source:
            raise ValueError("Runtime event source disagrees with payload")
        if hasattr(self.payload, "stamp") and self.payload.stamp != self.stamp:
            raise ValueError("Runtime event timestamp disagrees with payload")
        if hasattr(self.payload, "validity") and self.payload.validity != self.validity:
            raise ValueError("Runtime event validity disagrees with payload")
        contract_to_dict(self.payload)

    @property
    def identity(self):
        return self.event_type, self.source.id, self.source.epoch, self.source.sequence

    def to_dict(self):
        return {"schema_version": self.schema_version, "event_type": self.event_type,
                "source": contract_to_dict(self.source), "stamp": contract_to_dict(self.stamp),
                "validity": self.validity.value, "derived": self.derived,
                "payload": contract_to_dict(self.payload)}

    @classmethod
    def from_dict(cls, value):
        required = {"schema_version", "event_type", "source", "stamp", "validity", "derived", "payload"}
        if not isinstance(value, dict) or set(value) != required:
            raise ValueError("Runtime event envelope fields differ")
        return cls(event_type=value["event_type"], source=contract_from_dict(value["source"]),
                   stamp=contract_from_dict(value["stamp"]), validity=Status(value["validity"]),
                   payload=contract_from_dict(value["payload"]), derived=value["derived"],
                   schema_version=value["schema_version"])


class RuntimeEventWriter:
    """Exclusive event files inside the monitor's existing output directory.

    Event source order can regress because rejected input must remain replayable.
    The journal ordinal supplies a consecutive total arrival order. No queue or
    event history is retained in memory. Completion refers to application writes.
    """
    def __init__(self, output, max_bytes=DEFAULT_MAX_BYTES, max_events=10000, metadata=None):
        _integer(max_bytes, "max_bytes", 1)
        _integer(max_events, "max_events", 1)
        self.path = Path(output).resolve()
        self.path.mkdir(parents=True, exist_ok=True)
        self.event_path, self.manifest_path = self.path / EVENT_FILE, self.path / MANIFEST_FILE
        if self.event_path.exists() or self.manifest_path.exists():
            raise FileExistsError("Runtime event sidecar already exists")
        self.closed = self.failed = False
        self.count = self.bytes = 0
        self.digest = hashlib.sha256()
        self.manifest = {"kind": KIND, "schema_version": SCHEMA_VERSION, "event_file": EVENT_FILE,
                         "max_bytes": max_bytes, "max_events": max_events,
                         "max_event_bytes": MAX_EVENT_BYTES, "event_count": 0, "bytes": 0,
                         "stream_sha256": self.digest.hexdigest(), "complete": False,
                         "reason": "recording_in_progress", "metadata": contract_to_dict(metadata or {}),
                         "completion_semantic": "application writes completed; disk durability is not guaranteed"}
        encoded = _json_bytes(self.manifest)
        if len(encoded) > MAX_EVENT_BYTES:
            raise ValueError("Runtime recording metadata exceeds event limit")
        with self.manifest_path.open("xb", buffering=0) as manifest:
            _write_all(manifest, encoded + b"\n")
        self.stream = self.event_path.open("xb", buffering=0)

    @property
    def stats(self):
        return {"event_count": self.count, "bytes": self.bytes,
                "complete": self.manifest["complete"], "reason": self.manifest["reason"]}

    def append(self, event):
        if self.closed or self.failed:
            raise RecordingWriteError("Runtime event sidecar is closed or failed")
        if not isinstance(event, EventEnvelope):
            raise ValueError("Runtime recording requires EventEnvelope")
        encoded_event = _json_bytes(event.to_dict())
        # Reconstruct to validate nested typed values after any caller mutation.
        EventEnvelope.from_dict(json.loads(encoded_event, parse_constant=_nonfinite))
        row = {"record_sequence": self.count, "event": json.loads(encoded_event),
               "sha256": hashlib.sha256(encoded_event).hexdigest()}
        encoded = _json_bytes(row) + b"\n"
        if len(encoded) > MAX_EVENT_BYTES:
            raise ValueError("Runtime event exceeds the bounded record size")
        if self.count >= self.manifest["max_events"] or self.bytes + len(encoded) > self.manifest["max_bytes"]:
            raise RecordingLimit("Runtime event capacity reached before the next complete event")
        try:
            _write_all(self.stream, encoded)
        except OSError as error:
            self.failed = True
            self.finish(complete=False, reason=f"write_failed: {error}")
            raise RecordingWriteError(f"Runtime event storage failure: {error}") from error
        self.digest.update(encoded)
        self.bytes += len(encoded)
        self.count += 1
        return self.count - 1

    def finish(self, complete=True, reason="completed"):
        if self.closed:
            return
        self.closed = True
        failure = None
        try:
            self.stream.close()
        except OSError as error:
            failure = error
        self.manifest.update(event_count=self.count, bytes=self.bytes, stream_sha256=self.digest.hexdigest(),
                             complete=bool(complete and not self.failed and failure is None),
                             reason=reason if failure is None else f"close_failed: {failure}")
        temporary = self.path / ".runtime-events-manifest.tmp"
        with temporary.open("xb", buffering=0) as stream:
            _write_all(stream, _json_bytes(self.manifest) + b"\n")
        temporary.replace(self.manifest_path)
        if failure is not None:
            raise RecordingWriteError(f"Runtime event close failure: {failure}") from failure

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        self.finish(complete=kind is None, reason="completed" if kind is None else f"interrupted: {kind.__name__}")


def read_events(output, *, allow_incomplete=False, max_bytes=MAX_REPLAY_BYTES):
    """Stream verified original events without a replay clock substitution."""
    _integer(max_bytes, "max_bytes", 1)
    path = Path(output)
    manifest_path = path / MANIFEST_FILE
    if manifest_path.stat().st_size > MAX_EVENT_BYTES:
        raise ValueError("Runtime event manifest exceeds bounded size")
    manifest = json.loads(manifest_path.read_text(), parse_constant=_nonfinite)
    if (manifest.get("kind") != KIND or manifest.get("schema_version") != SCHEMA_VERSION or
            type(manifest.get("schema_version")) is not int or manifest.get("event_file") != EVENT_FILE or
            type(manifest.get("complete")) is not bool):
        raise ValueError("Unsupported runtime event manifest")
    for name in ("max_bytes", "max_events", "max_event_bytes", "event_count", "bytes"):
        _integer(manifest.get(name), name, 1 if name.startswith("max_") else 0)
    if manifest["max_bytes"] > max_bytes or manifest["max_event_bytes"] > MAX_EVENT_BYTES:
        raise ValueError("Runtime event recording exceeds replay bounds")
    if not manifest["complete"] and not allow_incomplete:
        raise ValueError("Runtime event recording is incomplete")
    event_path = path / EVENT_FILE
    if event_path.stat().st_size > min(max_bytes, manifest["max_bytes"]):
        raise ValueError("Runtime event file exceeds declared capacity")
    digest, count, size = hashlib.sha256(), 0, 0
    with event_path.open("rb") as stream:
        while line := stream.readline(manifest["max_event_bytes"] + 1):
            if len(line) > manifest["max_event_bytes"] or count >= manifest["max_events"]:
                raise ValueError("Runtime event record exceeds declared bound")
            if not line.endswith(b"\n"):
                if allow_incomplete and not manifest["complete"]:
                    break
                raise ValueError("Truncated runtime event record")
            row = json.loads(line, parse_constant=_nonfinite)
            if (not isinstance(row, dict) or set(row) != {"record_sequence", "event", "sha256"} or
                    type(row["record_sequence"]) is not int or row["record_sequence"] != count):
                raise ValueError("Runtime event journal order is corrupt")
            if hashlib.sha256(_json_bytes(row["event"])).hexdigest() != row["sha256"]:
                raise ValueError("Runtime event content hash mismatch")
            event = EventEnvelope.from_dict(row["event"])
            digest.update(line)
            count += 1
            size += len(line)
            yield event
    if manifest["complete"] and (count != manifest["event_count"] or size != manifest["bytes"] or
                                  digest.hexdigest() != manifest.get("stream_sha256")):
        raise ValueError("Runtime event file disagrees with complete manifest")


def verify_replay(output, on_source=None, *, max_derived_per_source=32):
    """Verify journal identity and optionally recompute each derived event.

    on_source receives each recorded source event and returns its derived events.
    Derivation must use the original evaluation stamp carried by that event.
    A callback-free run verifies storage integrity only and states that scope.
    """
    _integer(max_derived_per_source, "max_derived_per_source", 1)
    expected = deque()
    digest = hashlib.sha256()
    sources = derived = 0
    for event in read_events(output):
        encoded = _json_bytes(event.to_dict()) + b"\n"
        digest.update(encoded)
        if not event.derived:
            if expected:
                raise ValueError("Recorded source arrived before expected derived events")
            sources += 1
            if on_source is not None:
                for candidate in on_source(event) or ():
                    if len(expected) >= max_derived_per_source:
                        raise ValueError("Replay derivation exceeds bounded event count")
                    if not isinstance(candidate, EventEnvelope) or not candidate.derived:
                        raise ValueError("Replay callback must return derived EventEnvelope values")
                    expected.append(candidate)
        else:
            derived += 1
            if on_source is not None:
                if not expected or _json_bytes(expected.popleft().to_dict()) != _json_bytes(event.to_dict()):
                    raise ValueError("Recomputed runtime event differs from its recording")
    if expected:
        raise ValueError("Recording ended before recomputed derived events")
    return {"schema_version": SCHEMA_VERSION, "passed": True, "source_events": sources,
            "derived_events": derived, "events_sha256": digest.hexdigest(),
            "derived_recomputed": on_source is not None,
            "scope": "recorded timestamps and deterministic derived values" if on_source is not None
                     else "event storage identity and integrity only"}
