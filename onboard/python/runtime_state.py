"""Bounded latest-state admission and mission-independent observations."""
from dataclasses import dataclass
import math
from types import MappingProxyType
from typing import Any, Mapping, Optional, TYPE_CHECKING

from runtime_contracts import (PerceptionMeasurement, SourceIdentity, Status,
                               TelemetryState, Timestamp, VehicleState, VIOState)

if TYPE_CHECKING:
    from monitor import SystemHealth

CONTEXT_LABELS = frozenset(("mode", "source", "experiment", "run_id", "platform",
                            "recording_id", "configuration_id"))

CHANNEL_TYPES = {"vehicle": VehicleState, "vio": VIOState,
                 "perception": PerceptionMeasurement, "telemetry": TelemetryState}


@dataclass(frozen=True)
class Admission:
    accepted: bool
    reason: Optional[str]


@dataclass(frozen=True)
class ChannelState:
    value: Optional[Any]
    validity: Status
    age_s: Optional[float]
    reason: Optional[str]

    def __post_init__(self):
        if not isinstance(self.validity, Status):
            raise ValueError("channel validity requires Status")
        if self.age_s is not None and (type(self.age_s) not in (int, float) or not math.isfinite(self.age_s)):
            raise ValueError("channel age must be finite or null")
        if self.validity is Status.VALID and (self.value is None or self.age_s is None or self.age_s < 0):
            raise ValueError("valid channel requires data and nonnegative age")
        if self.validity is Status.VALID and self.value.validity is not Status.VALID:
            raise ValueError("valid channel cannot promote invalid source data")


@dataclass(frozen=True)
class CombinedState:
    stamp: Timestamp
    vehicle: ChannelState
    vio: ChannelState
    perception: ChannelState
    telemetry: ChannelState
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1 or not isinstance(self.stamp, Timestamp):
            raise ValueError("unsupported combined-state schema")
        for name, expected in CHANNEL_TYPES.items():
            channel = getattr(self, name)
            if not isinstance(channel, ChannelState) or (channel.value is not None and type(channel.value) is not expected):
                raise ValueError("combined-state channel has incompatible contract")
            if channel.value is not None:
                if channel.value.source.kind == "ground_truth":
                    raise ValueError("evaluation ground truth is excluded from combined state")
                compatible = channel.value.stamp.compatible(self.stamp)
                expected_age = ((self.stamp.timestamp_ns - channel.value.stamp.timestamp_ns) / 1e9
                                if compatible else None)
                if channel.age_s != expected_age:
                    raise ValueError("combined-state age disagrees with source clock")
                if channel.validity is Status.VALID and not compatible:
                    raise ValueError("valid combined-state data requires compatible clocks")


@dataclass(frozen=True)
class Observation:
    stamp: Timestamp
    vehicle: ChannelState
    visual: ChannelState
    estimator: ChannelState
    telemetry: ChannelState
    validity_mask: dict
    data_age_s: dict
    health: Optional["SystemHealth"]
    context: Mapping[str, str]
    normalization: dict
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1 or not isinstance(self.stamp, Timestamp):
            raise ValueError("unsupported observation schema")
        CombinedState(self.stamp, self.vehicle, self.estimator, self.visual, self.telemetry)
        channels = {"vehicle": self.vehicle, "visual": self.visual,
                    "estimator": self.estimator, "telemetry": self.telemetry}
        if set(self.validity_mask) != set(channels) or set(self.data_age_s) != set(channels):
            raise ValueError("observation masks and age fields must match channels")
        for name, channel in channels.items():
            if not isinstance(channel, ChannelState):
                raise ValueError("observation channels require typed channel state")
            if type(self.validity_mask[name]) is not bool or self.validity_mask[name] != (channel.validity is Status.VALID):
                raise ValueError("observation validity mask disagrees with source")
            if self.data_age_s[name] != channel.age_s:
                raise ValueError("observation age disagrees with source")
            if channel.value is not None and channel.value.source.kind == "ground_truth":
                raise ValueError("evaluation ground truth is excluded from observation")
        if not isinstance(self.context, Mapping) or not isinstance(self.normalization, dict):
            raise ValueError("observation metadata requires structured mappings")
        if (not set(self.context).issubset(CONTEXT_LABELS) or
                any(not isinstance(value, str) or not value or len(value) > 128
                    for value in self.context.values())):
            raise ValueError("observation context accepts bounded explicit metadata labels only")
        object.__setattr__(self, "context", MappingProxyType(dict(self.context)))
        if self.health is not None and (type(self.health).__name__ != "SystemHealth" or self.health.schema_version != 1):
            raise ValueError("observation health requires existing SystemHealth v1")


class StateBuilder:
    """One slot per channel, preserving source clocks and rejecting reordering.

    Snapshot validity is evaluated independently. No state/target fusion,
    interpolation or extrapolation occurs. Receipt and acquisition times remain
    separate, and an unmapped source clock yields TIME_INCOMPATIBLE.
    """
    def __init__(self, ttl_s=None, *, vehicle_frame="local_ned"):
        self.ttl_s = dict(ttl_s or {name: 1.0 for name in CHANNEL_TYPES})
        if set(self.ttl_s) != set(CHANNEL_TYPES) or any(
                type(value) not in (int, float) or not math.isfinite(value) or value <= 0
                for value in self.ttl_s.values()):
            raise ValueError("each runtime channel requires a finite positive freshness limit")
        if vehicle_frame not in ("local_ned", "local_enu"):
            raise ValueError("unsupported common vehicle frame")
        self.vehicle_frame = vehicle_frame
        self._latest = {}

    @property
    def depth(self):
        return len(self._latest)

    def reset(self, channel):
        if channel not in CHANNEL_TYPES:
            raise ValueError("unknown runtime channel")
        self._latest.pop(channel, None)

    def update(self, channel, value):
        if channel not in CHANNEL_TYPES or type(value) is not CHANNEL_TYPES[channel]:
            raise ValueError("channel requires its exact typed contract")
        if value.source.kind == "ground_truth":
            return Admission(False, "evaluation_ground_truth")
        previous = self._latest.get(channel)
        if previous is not None:
            if value.source.id != previous.source.id or value.source.kind != previous.source.kind:
                return Admission(False, "source_changed_requires_reset")
            if value.source.epoch < previous.source.epoch:
                return Admission(False, "old_source_epoch")
            if value.source.epoch == previous.source.epoch:
                if not value.stamp.compatible(previous.stamp):
                    return Admission(False, "clock_changed_without_source_epoch")
                if value.stamp.semantic != previous.stamp.semantic:
                    return Admission(False, "timestamp_semantic_changed_without_source_epoch")
                if value.source.sequence <= previous.source.sequence:
                    return Admission(False, "out_of_order_sequence")
                if value.stamp.timestamp_ns < previous.stamp.timestamp_ns:
                    return Admission(False, "out_of_order_timestamp")
        self._latest[channel] = value
        return Admission(True, None)

    def snapshot(self, now):
        if not isinstance(now, Timestamp):
            raise ValueError("state evaluation requires a typed timestamp")
        return CombinedState(now, **{name: self._channel(name, now) for name in CHANNEL_TYPES})

    def _channel(self, name, now):
        value = self._latest.get(name)
        if value is None:
            return ChannelState(None, Status.SOURCE_UNAVAILABLE, None, "no_source_data")
        if not value.stamp.compatible(now):
            return ChannelState(value, Status.TIME_INCOMPATIBLE, None, "unmapped_source_clock_or_epoch")
        age_s = (now.timestamp_ns - value.stamp.timestamp_ns) / 1e9
        if age_s < 0:
            return ChannelState(value, Status.TIME_INCOMPATIBLE, age_s, "source_time_in_future")
        if name in ("vehicle", "vio") and value.frame != self.vehicle_frame:
            return ChannelState(value, Status.INVALID, age_s, "coordinate_frame_incompatible")
        if value.validity is not Status.VALID:
            return ChannelState(value, value.validity, age_s, value.reason or "source_invalid")
        if age_s > self.ttl_s[name]:
            return ChannelState(value, Status.STALE, age_s, "freshness_limit_exceeded")
        return ChannelState(value, Status.VALID, age_s, None)


class ObservationBuilder:
    """Structured SI observation, independent of a model-specific input vector."""
    def build(self, combined, health=None, context=None):
        if not isinstance(combined, CombinedState):
            raise ValueError("observation requires a CombinedState")
        if context is not None and not isinstance(context, Mapping):
            raise ValueError("observation context requires a metadata mapping")
        channels = {"vehicle": combined.vehicle, "visual": combined.perception,
                    "estimator": combined.vio, "telemetry": combined.telemetry}
        return Observation(combined.stamp, **channels,
            validity_mask={name: channel.validity is Status.VALID for name, channel in channels.items()},
            data_age_s={name: channel.age_s for name, channel in channels.items()}, health=health,
            context={} if context is None else context, normalization={
                "position": {"unit": "m", "normalization": "none"},
                "linear_velocity": {"unit": "m/s", "normalization": "none"},
                "angular_velocity": {"unit": "rad/s", "frame": "per-state angular_velocity_frame", "normalization": "none"},
                "orientation": {"convention": "Hamilton wxyz", "normalization": "unit quaternion"},
                "visual": {"frame": "source_image_pixel_centers", "unit": "px", "normalization": "none"}})
