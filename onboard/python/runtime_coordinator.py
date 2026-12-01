"""Passive latest-state composition with bounded, deterministic event replay."""
from dataclasses import replace
import json
import math
from pathlib import Path
import time

from runtime_contracts import (SourceIdentity, Status, Timestamp,
                               contract_from_dict, contract_to_dict, timestamp_age)
from runtime_events import (EventEnvelope, MANIFEST_FILE, MAX_EVENT_BYTES,
                            RecordingLimit, RecordingWriteError, verify_replay)
from runtime_interfaces import ArbitrationDecision, PassiveArbiter
from runtime_state import (Admission, CHANNEL_TYPES, CombinedState,
                           ObservationBuilder, StateBuilder)


class RuntimeCoordinator:
    """Compose existing state and interface modules without actuator authority."""

    def __init__(self, *, writer=None, ttl_s=None, vehicle_frame="local_ned",
                 priorities=None, source_id="onboard-runtime", epoch=0):
        self.builder = StateBuilder(ttl_s, vehicle_frame=vehicle_frame)
        self.observations = ObservationBuilder()
        self.arbiter = PassiveArbiter(priorities or {"navigation": 1, "policy": 0}, vehicle_frame)
        SourceIdentity(source_id, epoch, 0, "interface")
        self.writer = writer
        self.recording_error = None
        self.source_id, self.epoch = source_id, epoch
        self._sequence = 0
        self._inputs, self._admissions = {}, {}
        self._health_signature = None
        self.configuration = {"ttl_s": dict(self.builder.ttl_s), "vehicle_frame": vehicle_frame,
                              "priorities": dict(self.arbiter.priorities),
                              "source_id": source_id, "epoch": epoch}
        if writer is not None:
            writer.manifest["metadata"]["runtime_configuration"] = self.configuration

    def ingest(self, channel, value):
        if channel not in CHANNEL_TYPES or type(value) is not CHANNEL_TYPES[channel]:
            raise ValueError("runtime channel requires its exact contract")
        if self._inputs.get(channel) == value:
            return self._admissions[channel]
        event = EventEnvelope(channel, value.source, value.stamp, value.validity, value, False)
        self._record((event,))
        admission = self.builder.update(channel, value)
        self._inputs[channel] = value
        self._admissions[channel] = admission
        return admission

    def reset_channel(self, channel, now, reason):
        """Forget a known reset even when its producer has no new sample yet."""
        if channel not in CHANNEL_TYPES or not isinstance(now, Timestamp):
            raise ValueError("channel reset requires a known channel and typed observation time")
        if not isinstance(reason, str) or not reason or len(reason) > 256:
            raise ValueError("channel reset requires a bounded explicit reason")
        self._record((EventEnvelope("channel_reset",
            SourceIdentity(self.source_id, self.epoch, self._sequence, "interface"),
            now, Status.SOURCE_UNAVAILABLE, {"channel": channel, "reason": reason}, False),))
        self.builder.reset(channel)
        self._inputs.pop(channel, None)
        self._admissions.pop(channel, None)

    def _derive(self, now, health, context, commands):
        combined = self.builder.snapshot(now)
        # A rejected replacement cannot leave a previously valid value active.
        for channel, admission in self._admissions.items():
            if not admission.accepted:
                combined = replace(combined, **{channel: replace(getattr(combined, channel),
                    validity=Status.INVALID, reason="input_rejected: " + admission.reason)})
        monitor = None if health is None else health.modules.get("monitor")
        unavailable = monitor is not None and monitor.state.value in ("STOPPED", "FAILED", "STALE")
        if unavailable:
            status = Status.STALE if monitor.state.value == "STALE" else Status.INVALID
            combined = replace(combined, **{
                name: replace(getattr(combined, name), validity=status,
                              reason="runtime_monitor_" + monitor.state.value.lower())
                for name in CHANNEL_TYPES})
        observation = self.observations.build(combined, health, context)
        arbitration = (ArbitrationDecision(now, None, None, "NO_AUTHORITY",
                                          {"runtime_monitor": monitor.state.value.lower()})
                       if unavailable else self.arbiter.select(commands, now))
        identity = SourceIdentity(self.source_id, self.epoch, self._sequence, "derived")
        events = [EventEnvelope("combined_state", identity, now, Status.VALID, combined, True),
                  EventEnvelope("observation", identity, now, Status.VALID, observation, True),
                  EventEnvelope("arbitration", identity, now, Status.VALID, arbitration, True)]
        signature = None if health is None else {
            name: (module.state.value, module.runtime_available, module.error)
            for name, module in health.modules.items()}
        if signature != self._health_signature:
            events.append(EventEnvelope("health_transition", identity, now, Status.VALID,
                {"previous": self._health_signature, "current": signature, "health": health}, True))
        return combined, observation, arbitration, events, signature

    def evaluate(self, now, health=None, context=None, *, commands=()):
        if not isinstance(now, Timestamp):
            raise ValueError("runtime evaluation requires a typed timestamp")
        began = time.perf_counter_ns()
        combined, observation, arbitration, events, signature = self._derive(now, health, context, commands)
        evaluation = EventEnvelope("evaluation",
            SourceIdentity(self.source_id, self.epoch, self._sequence, "interface"),
            now, Status.VALID, {"health": health, "context": context, "commands": tuple(commands)}, False)
        self._record((evaluation, *events))
        self._health_signature = signature
        self._sequence += 1
        algorithms = {name: {"source": contract_to_dict(value.source),
                            "validity": getattr(combined, name).validity.value,
                            "reason": getattr(combined, name).reason}
                      for name in CHANNEL_TYPES if (value := getattr(combined, name).value) is not None}
        return {"schema_version": 1, "evaluated_at": contract_to_dict(now),
                "combined_state": contract_to_dict(combined),
                "observation": contract_to_dict(observation),
                "arbitration": contract_to_dict(arbitration), "algorithms": algorithms,
                "admissions": {name: {"accepted": value.accepted, "reason": value.reason}
                               for name, value in self._admissions.items()},
                "queue_depth": self.builder.depth, "configuration": self.configuration,
                "recording_error": self.recording_error,
                "timings_ns": {"composition_host": time.perf_counter_ns() - began},
                "recording": None if self.writer is None else self.writer.stats}

    def _record(self, events):
        if self.writer is None:
            return
        try:
            for event in events:
                self.writer.append(event)
        except (RecordingLimit, RecordingWriteError, OSError) as error:
            self.recording_error = str(error)
            try:
                self.writer.finish(complete=False, reason="runtime_recording_failed: " + str(error))
            except OSError:
                pass
            self.writer = None

    def replay_source(self, event):
        if event.event_type in CHANNEL_TYPES:
            self.ingest(event.event_type, event.payload)
            return ()
        expected = SourceIdentity(self.source_id, self.epoch, self._sequence, "interface")
        if event.event_type == "channel_reset" and event.source == expected:
            if set(event.payload) != {"channel", "reason"} or event.validity is not Status.SOURCE_UNAVAILABLE:
                raise ValueError("channel reset source metadata differs")
            self.reset_channel(event.payload["channel"], event.stamp, event.payload["reason"])
            return ()
        if event.event_type != "evaluation" or event.source != expected:
            raise ValueError("unexpected source event in runtime replay")
        if set(event.payload) != {"health", "context", "commands"}:
            raise ValueError("evaluation source metadata differs")
        _, _, _, events, signature = self._derive(event.stamp, **event.payload)
        self._health_signature = signature
        self._sequence += 1
        return events


def replay_runtime(directory):
    """Recompute state, observations and passive arbitration at recorded times."""
    manifest_path = Path(directory) / MANIFEST_FILE
    if manifest_path.stat().st_size > MAX_EVENT_BYTES:
        raise ValueError("runtime manifest exceeds bounded size")
    manifest = json.loads(manifest_path.read_text())
    configuration = manifest.get("metadata", {}).get("runtime_configuration")
    if not isinstance(configuration, dict):
        raise ValueError("recording has no runtime configuration")
    runtime = RuntimeCoordinator(**configuration)
    return verify_replay(directory, runtime.replay_source)


def refresh_cached_snapshot(snapshot, now, *, max_age_s, health=None, available=True,
                            force_invalid=False):
    """Reevaluate cached source ages without renewing its publication timestamp."""
    if not isinstance(now, Timestamp) or type(max_age_s) not in (int, float) or not math.isfinite(max_age_s) or max_age_s <= 0:
        raise ValueError("cache refresh requires a timestamp and finite positive age limit")
    evaluated = contract_from_dict(snapshot["evaluated_at"])
    age_s = (now.timestamp_ns - evaluated.timestamp_ns) / 1e9 if evaluated.compatible(now) else None
    expired = force_invalid or not available or age_s is None or age_s < 0 or age_s > max_age_s
    combined = contract_from_dict(snapshot["combined_state"])
    ttl_s = snapshot.get("configuration", {}).get("ttl_s", {name: 1.0 for name in CHANNEL_TYPES})
    channels = {}
    for name in CHANNEL_TYPES:
        channel = getattr(combined, name)
        source_age, _, maximum_age, clock_error = (timestamp_age(channel.value.stamp, now)
            if channel.value is not None else (None, None, None, None))
        validity, reason = channel.validity, channel.reason
        if channel.value is None:
            validity = Status.SOURCE_UNAVAILABLE
        elif clock_error is not None:
            validity, reason = Status.TIME_INCOMPATIBLE, clock_error
        elif expired:
            validity, reason = Status.STALE, "runtime_cache_expired"
        elif maximum_age > ttl_s[name] and validity is Status.VALID:
            validity, reason = Status.STALE, "freshness_limit_exceeded"
        channels[name] = replace(channel, validity=validity, age_s=source_age, reason=reason)
    combined = CombinedState(now, **channels)
    old_observation = contract_from_dict(snapshot["observation"])
    observation = ObservationBuilder().build(combined,
        old_observation.health if health is None else health, old_observation.context)
    arbitration = contract_from_dict(snapshot["arbitration"])
    if expired or (arbitration.command is not None and arbitration.command.rejection(now)):
        arbitration = ArbitrationDecision(now, None, None, "NO_AUTHORITY", {"runtime_cache": "expired"})
    result = {**snapshot, "combined_state": contract_to_dict(combined),
              "observation": contract_to_dict(observation),
              "arbitration": contract_to_dict(arbitration),
              "cache": {"valid": not expired, "age_s": age_s, "checked_at": contract_to_dict(now)}}
    result["algorithms"] = {name: {**value, "validity": channels[name].validity.value,
                                   "reason": channels[name].reason}
                            for name, value in snapshot.get("algorithms", {}).items()}
    return result
