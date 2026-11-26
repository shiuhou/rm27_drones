"""Versioned runtime data in SI, Hamilton WXYZ and explicitly named clocks.

Source time is never rewritten to receipt time. Missing quantities are None.
Validation raises ValueError before malformed data enters a runtime buffer.
"""
from dataclasses import asdict, dataclass, fields, is_dataclass
from enum import Enum
import math
from typing import Any, Mapping, Optional


class Status(str, Enum):
    VALID = "VALID"
    STALE = "STALE"
    INVALID = "INVALID"
    NOT_INITIALIZED = "NOT_INITIALIZED"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    TIME_INCOMPATIBLE = "TIME_INCOMPATIBLE"


def _text(value, name):
    if not isinstance(value, str) or not value or len(value) > 256:
        raise ValueError(f"{name} requires a bounded nonempty string")


def _integer(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} requires a nonnegative integer")


def _vector(value, size, name):
    if value is None:
        return None
    if (not isinstance(value, (tuple, list)) or len(value) != size or
            any(type(item) not in (int, float) or not math.isfinite(item) for item in value)):
        raise ValueError(f"{name} requires {size} finite numeric values or null")
    return tuple(value)


def _base(value):
    if value.schema_version != 1 or type(value.schema_version) is not int:
        raise ValueError("unsupported runtime schema version")
    if not isinstance(value.source, SourceIdentity) or not isinstance(value.stamp, Timestamp):
        raise ValueError("runtime source and stamp require typed identities")
    if not isinstance(value.validity, Status):
        raise ValueError("runtime validity requires Status")
    if value.reason is not None:
        _text(value.reason, "reason")


@dataclass(frozen=True)
class SourceIdentity:
    id: str
    epoch: int
    sequence: int
    kind: str = "sensor"

    def __post_init__(self):
        _text(self.id, "source id")
        _integer(self.epoch, "source epoch")
        _integer(self.sequence, "source sequence")
        if self.kind not in ("sensor", "estimator", "simulation_sensor", "ground_truth", "derived", "interface"):
            raise ValueError("unsupported source provenance kind")


@dataclass(frozen=True)
class Timestamp:
    timestamp_ns: int
    clock_domain: str
    clock_epoch: str
    semantic: str

    def __post_init__(self):
        _integer(self.timestamp_ns, "timestamp_ns")
        for name in ("clock_domain", "clock_epoch", "semantic"):
            _text(getattr(self, name), name)

    def compatible(self, other):
        return (isinstance(other, Timestamp) and self.clock_domain == other.clock_domain
                and self.clock_epoch == other.clock_epoch)


@dataclass(frozen=True)
class VehicleState:
    source: SourceIdentity
    stamp: Timestamp
    frame: str = "local_ned"
    position_m: Optional[tuple] = None
    orientation_wxyz: Optional[tuple] = None
    linear_velocity_m_s: Optional[tuple] = None
    angular_velocity_rad_s: Optional[tuple] = None
    estimator_id: str = "unknown"
    covariance: Optional[tuple] = None
    validity: Status = Status.INVALID
    reason: Optional[str] = None
    schema_version: int = 1
    angular_velocity_frame: Optional[str] = None

    def __post_init__(self):
        _base(self)
        _text(self.frame, "vehicle coordinate frame")
        _text(self.estimator_id, "estimator_id")
        for name in ("position_m", "linear_velocity_m_s", "angular_velocity_rad_s"):
            object.__setattr__(self, name, _vector(getattr(self, name), 3, name))
        if self.angular_velocity_frame is not None:
            _text(self.angular_velocity_frame, "angular velocity coordinate frame")
        if self.angular_velocity_rad_s is not None and self.angular_velocity_frame is None:
            raise ValueError("angular velocity requires its explicit coordinate frame")
        object.__setattr__(self, "orientation_wxyz", _vector(self.orientation_wxyz, 4, "orientation_wxyz"))
        if self.orientation_wxyz is not None and abs(sum(v*v for v in self.orientation_wxyz)-1) > .02:
            raise ValueError("orientation requires a unit Hamilton WXYZ quaternion")
        if self.covariance is not None:
            object.__setattr__(self, "covariance", _vector(self.covariance, 36, "covariance"))
            if any(self.covariance[index] < 0 for index in range(0, 36, 7)):
                raise ValueError("covariance diagonal must be nonnegative")
        if self.validity is Status.VALID and any(value is None for value in
                (self.position_m, self.orientation_wxyz, self.linear_velocity_m_s)):
            raise ValueError("valid vehicle state requires position, orientation and velocity")


@dataclass(frozen=True)
class VIOState(VehicleState):
    initialized: bool = False
    tracking_health: str = "UNKNOWN"

    def __post_init__(self):
        super().__post_init__()
        if type(self.initialized) is not bool:
            raise ValueError("VIO initialization requires bool")
        if self.tracking_health not in ("UNKNOWN", "TRACKING", "LOST", "INITIALIZING", "FAILED"):
            raise ValueError("unsupported VIO tracking health")
        if self.validity is Status.VALID and (not self.initialized or self.tracking_health != "TRACKING"):
            raise ValueError("valid VIO requires initialized tracking")


@dataclass(frozen=True)
class PerceptionMeasurement:
    source: SourceIdentity
    stamp: Timestamp
    receipt_stamp: Optional[Timestamp]
    processing_stamp: Optional[Timestamp]
    image_width: int
    image_height: int
    pixel: Optional[tuple] = None
    tracking_status: str = "UNKNOWN"
    validity: Status = Status.INVALID
    reason: Optional[str] = None
    covariance_px2: Optional[tuple] = None
    schema_version: int = 1

    def __post_init__(self):
        _base(self)
        if any(type(value) is not int or not 0 < value <= 16384 for value in (self.image_width, self.image_height)):
            raise ValueError("image dimensions must be integers in [1, 16384]")
        for stamp in (self.receipt_stamp, self.processing_stamp):
            if stamp is not None and not isinstance(stamp, Timestamp):
                raise ValueError("receipt/processing times must be typed Timestamp or null")
        if (self.receipt_stamp is not None and self.processing_stamp is not None and
                self.receipt_stamp.compatible(self.processing_stamp) and
                self.processing_stamp.timestamp_ns < self.receipt_stamp.timestamp_ns):
            raise ValueError("processing completion precedes receipt")
        object.__setattr__(self, "pixel", _vector(self.pixel, 2, "pixel"))
        if self.pixel is not None and not (0 <= self.pixel[0] < self.image_width and 0 <= self.pixel[1] < self.image_height):
            raise ValueError("pixel lies outside source image")
        _text(self.tracking_status, "tracking_status")
        object.__setattr__(self, "covariance_px2", _vector(self.covariance_px2, 4, "covariance_px2"))
        if self.covariance_px2 is not None and (self.covariance_px2[0] < 0 or self.covariance_px2[3] < 0):
            raise ValueError("pixel covariance diagonal must be nonnegative")
        if self.validity is Status.VALID and self.pixel is None:
            raise ValueError("valid perception requires an actual pixel")


@dataclass(frozen=True)
class TelemetryState:
    source: SourceIdentity
    stamp: Timestamp
    heartbeat_stamp: Optional[Timestamp] = None
    attitude_stamp: Optional[Timestamp] = None
    position_stamp: Optional[Timestamp] = None
    connection: str = "UNAVAILABLE"
    validity: Status = Status.SOURCE_UNAVAILABLE
    reason: Optional[str] = None
    schema_version: int = 1

    def __post_init__(self):
        _base(self)
        if self.connection not in ("LIVE", "STALE", "UNAVAILABLE", "FAILED"):
            raise ValueError("unsupported telemetry connection")
        for stamp in (self.heartbeat_stamp, self.attitude_stamp, self.position_stamp):
            if stamp is not None and not isinstance(stamp, Timestamp):
                raise ValueError("telemetry field time requires Timestamp or null")
        if self.validity is Status.VALID and (self.connection != "LIVE" or self.heartbeat_stamp is None):
            raise ValueError("valid telemetry requires a live heartbeat")


def contract_to_dict(value):
    """Encode registered dataclasses with explicit wire type and schema version."""
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {"contract_type": type(value).__name__, **{
            field.name: contract_to_dict(getattr(value, field.name)) for field in fields(value)}}
    if isinstance(value, Mapping):
        return {str(key): contract_to_dict(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [contract_to_dict(item) for item in value]
    if value is not None and type(value) not in (str, int, float, bool):
        raise ValueError("unsupported contract payload")
    if type(value) is float and not math.isfinite(value):
        raise ValueError("nonfinite contract payload")
    return value


def contract_from_dict(payload):
    """Strict round-trip, rejecting unknown types, fields and schema versions."""
    if isinstance(payload, list):
        return tuple(contract_from_dict(item) for item in payload)
    if not isinstance(payload, dict):
        return payload
    if "contract_type" not in payload:
        return {key: contract_from_dict(value) for key, value in payload.items()}
    name = payload["contract_type"]
    registry = {cls.__name__: cls for cls in
                (SourceIdentity, Timestamp, VehicleState, VIOState, PerceptionMeasurement, TelemetryState)}
    if name in ("CombinedState", "ChannelState", "Observation"):
        from runtime_state import ChannelState, CombinedState, Observation
        registry.update({cls.__name__: cls for cls in (ChannelState, CombinedState, Observation)})
    if name in ("ModuleHealth", "SystemHealth"):
        from monitor import ModuleHealth, SystemHealth
        registry.update(ModuleHealth=ModuleHealth, SystemHealth=SystemHealth)
    if name not in registry:
        from runtime_interfaces import INTERFACE_CONTRACTS
        registry.update({cls.__name__: cls for cls in INTERFACE_CONTRACTS})
    if name not in registry:
        raise ValueError("unknown runtime contract type")
    cls = registry[name]
    values = {key: contract_from_dict(value) for key, value in payload.items() if key != "contract_type"}
    if set(values) != {field.name for field in fields(cls)}:
        raise ValueError("runtime schema fields differ")
    if "validity" in values:
        values["validity"] = Status(values["validity"])
    if name == "ModuleHealth":
        from monitor import HealthState
        values["state"] = HealthState(values["state"])
    try:
        return cls(**values)
    except (TypeError, AttributeError) as error:
        raise ValueError("invalid runtime schema") from error
