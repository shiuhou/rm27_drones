"""Versioned navigation proposals and passive authority selection.

This module owns interface admission only. Existing component algorithms are
injected as callables. No transport, model loader or actuator is present here.
"""
from dataclasses import dataclass
import math
import time
from typing import Callable, Optional, Protocol

from runtime_contracts import SourceIdentity, Timestamp, Status
from runtime_state import Observation

SCHEMA_VERSION = 1
REFERENCE_FRAMES = frozenset({"local_ned", "local_enu", "body_frd", "body_flu"})


def _compatible(left, right):
    return (left.clock_domain, left.clock_epoch) == (right.clock_domain, right.clock_epoch)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


@dataclass(frozen=True)
class NavigationCommand:
    source: SourceIdentity
    stamp: Timestamp
    expires_at_ns: int
    frame: str
    position_m: Optional[tuple]
    yaw_rad: Optional[float]
    validity: Status
    failure_reason: Optional[str] = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Unsupported navigation schema")
        if not isinstance(self.source, SourceIdentity) or not isinstance(self.stamp, Timestamp):
            raise ValueError("Navigation source and timestamp require common contracts")
        if type(self.expires_at_ns) is not int or self.expires_at_ns <= self.stamp.timestamp_ns:
            raise ValueError("Navigation expiration must follow its source timestamp")
        if self.frame not in REFERENCE_FRAMES:
            raise ValueError("Unregistered navigation reference frame")
        if not isinstance(self.validity, Status):
            raise ValueError("Navigation validity must be a contract status")
        if self.position_m is not None:
            point = tuple(self.position_m)
            if len(point) != 3 or not all(_finite(value) for value in point):
                raise ValueError("Navigation position requires three finite metres")
            object.__setattr__(self, "position_m", point)
        if self.yaw_rad is not None and not _finite(self.yaw_rad):
            raise ValueError("Navigation yaw requires finite radians")
        if self.validity == Status.VALID and (self.position_m is None or self.yaw_rad is None):
            raise ValueError("A valid position/yaw proposal requires both measurements")
        if self.failure_reason is not None and (not isinstance(self.failure_reason, str) or not self.failure_reason):
            raise ValueError("Navigation failure reason must be a nonempty string or null")
        if self.validity != Status.VALID and not self.failure_reason:
            raise ValueError("Invalid navigation proposal requires a reason")

    def rejection(self, now, expected_frame=None):
        if self.source.kind == "ground_truth":
            return "evaluation_source_forbidden"
        if self.validity != Status.VALID:
            return self.failure_reason or "invalid_command"
        if not _compatible(self.stamp, now):
            return "time_incompatible"
        if self.stamp.timestamp_ns > now.timestamp_ns:
            return "future_command"
        if now.timestamp_ns >= self.expires_at_ns:
            return "expired_command"
        if expected_frame is not None and self.frame != expected_frame:
            return "frame_incompatible"
        return None


@dataclass(frozen=True)
class NavigationInput:
    observation: Observation
    requested_at: Timestamp
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION or
                not isinstance(self.observation, Observation) or self.observation.schema_version != SCHEMA_VERSION):
            raise ValueError("Unsupported observation/navigation schema")
        if not isinstance(self.requested_at, Timestamp):
            raise ValueError("Navigation request requires a common timestamp")
        if not _compatible(self.observation.stamp, self.requested_at):
            raise ValueError("Navigation request and observation clocks are incompatible")
        if self.observation.stamp.timestamp_ns > self.requested_at.timestamp_ns:
            raise ValueError("Navigation observation is from the future")


@dataclass(frozen=True)
class InterfaceResult:
    status: str
    command: Optional[NavigationCommand]
    error: Optional[str]
    elapsed_host_ns: int
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Unsupported interface result schema")
        if self.status not in ("READY", "REJECTED", "FAILED", "INCOMPATIBLE", "TIMEOUT"):
            raise ValueError("Unknown interface result status")
        if type(self.elapsed_host_ns) is not int or self.elapsed_host_ns < 0:
            raise ValueError("Interface elapsed time requires nonnegative host nanoseconds")
        if self.status == "READY":
            if not isinstance(self.command, NavigationCommand) or self.error is not None:
                raise ValueError("Ready interface result requires a command and no error")
        elif self.command is not None or not isinstance(self.error, str) or not self.error:
            raise ValueError("Failed interface result requires a reason and no command")


class NavigationAdapter:
    """Admit proposals at host completion time when the request clock is local.

    Simulation and device requests retain their declared request time. Their
    arbiter must recheck proposals against the latest compatible source time.
    """
    def __init__(self, source_id, navigator: Callable, required_validity=("vehicle",), clock=time.monotonic_ns):
        if not isinstance(source_id, str) or not source_id or not callable(navigator):
            raise ValueError("Navigation adapter requires an owner identity and callable")
        required = tuple(required_validity)
        if any(name not in ("vehicle", "visual", "estimator", "telemetry") for name in required):
            raise ValueError("Unknown required observation channel")
        self.source_id, self.navigator, self.required_validity = source_id, navigator, required
        self.clock = clock

    def evaluate(self, request, expected_frame=None):
        if not isinstance(request, NavigationInput):
            return InterfaceResult("FAILED", None, "invalid_navigation_input", 0)
        missing = [name for name in self.required_validity if not request.observation.validity_mask[name]]
        if missing:
            return InterfaceResult("REJECTED", None, "missing_observation:" + ",".join(missing), 0)
        started = self.clock()
        try:
            command = self.navigator(request)
            if not isinstance(command, NavigationCommand):
                raise ValueError("Navigation owner must return NavigationCommand")
            completed = self.clock()
            elapsed = completed - started
            if elapsed < 0:
                return InterfaceResult("FAILED", None, "host_clock_reversed", 0)
            now = request.requested_at
            if now.clock_domain == "linux_monotonic":
                if completed < now.timestamp_ns:
                    return InterfaceResult("FAILED", None, "host_clock_precedes_request", elapsed)
                now = Timestamp(completed, now.clock_domain, now.clock_epoch, "interface_completion")
            reason = command.rejection(now, expected_frame)
            if command.source.id != self.source_id:
                reason = "output_source_mismatch"
            return InterfaceResult("REJECTED" if reason else "READY", None if reason else command, reason, elapsed)
        except Exception as error:
            return InterfaceResult("FAILED", None, f"{type(error).__name__}: {error}", max(0, self.clock() - started))


@dataclass(frozen=True)
class PolicyIdentity:
    policy_id: str
    model_version: str
    observation_schema_versions: tuple
    required_validity: tuple = ("vehicle",)
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Unsupported policy identity schema")
        if (not isinstance(self.policy_id, str) or not self.policy_id or
                not isinstance(self.model_version, str) or not self.model_version):
            raise ValueError("Policy identity and model version are required")
        versions = tuple(self.observation_schema_versions)
        if not versions or any(type(value) is not int or value < 1 for value in versions):
            raise ValueError("Policy must declare supported observation schema versions")
        object.__setattr__(self, "observation_schema_versions", versions)
        required = tuple(self.required_validity)
        if any(name not in ("vehicle", "visual", "estimator", "telemetry") for name in required):
            raise ValueError("Unknown required policy observation channel")
        object.__setattr__(self, "required_validity", required)


class PolicyAdapter(Protocol):
    identity: PolicyIdentity

    def infer(self, observation) -> NavigationCommand:
        """Map a compatible structured observation using a separately supplied model."""


def evaluate_policy(adapter, request, *, timeout_ns, expected_frame=None, clock=time.monotonic_ns):
    """Report cooperative inference deadline misses and revoke late proposals.

    The elapsed host clock measures execution only. It never advances the
    observation's simulation or device timestamp. Their arbiter must recheck
    against the latest compatible source time. Linux monotonic requests are
    admitted at actual completion time in the same declared boot epoch. This
    synchronous interface does not preempt an implementation that fails to return.
    """
    if type(timeout_ns) is not int or timeout_ns <= 0:
        raise ValueError("Policy timeout must be positive integer nanoseconds")
    if not isinstance(request, NavigationInput) or not isinstance(adapter.identity, PolicyIdentity):
        return InterfaceResult("FAILED", None, "invalid_policy_input", 0)
    if request.observation.schema_version not in adapter.identity.observation_schema_versions:
        return InterfaceResult("INCOMPATIBLE", None, "observation_schema_incompatible", 0)
    missing = [name for name in adapter.identity.required_validity if not request.observation.validity_mask[name]]
    if missing:
        return InterfaceResult("REJECTED", None, "missing_observation:" + ",".join(missing), 0)
    started = clock()
    try:
        command = adapter.infer(request.observation)
        completed = clock()
        elapsed = completed - started
        if elapsed < 0:
            return InterfaceResult("FAILED", None, "host_clock_reversed", 0)
        if elapsed >= timeout_ns:
            return InterfaceResult("TIMEOUT", None, "inference_deadline_exceeded", elapsed)
        if not isinstance(command, NavigationCommand):
            return InterfaceResult("FAILED", None, "invalid_policy_output", elapsed)
        now = request.requested_at
        if now.clock_domain == "linux_monotonic":
            if completed < now.timestamp_ns:
                return InterfaceResult("FAILED", None, "host_clock_precedes_request", elapsed)
            now = Timestamp(completed, now.clock_domain, now.clock_epoch, "interface_completion")
        reason = command.rejection(now, expected_frame)
        if command.source.id != adapter.identity.policy_id:
            reason = "output_source_mismatch"
        return InterfaceResult("REJECTED" if reason else "READY", None if reason else command, reason, elapsed)
    except Exception as error:
        return InterfaceResult("FAILED", None, f"{type(error).__name__}: {error}", max(0, clock() - started))


@dataclass(frozen=True)
class ArbitrationDecision:
    stamp: Timestamp
    selected_source: Optional[str]
    command: Optional[NavigationCommand]
    fallback_state: str
    rejections: dict
    passive: bool = True
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION or self.passive is not True:
            raise ValueError("Arbitration is a versioned passive decision")
        if not isinstance(self.stamp, Timestamp):
            raise ValueError("Arbitration requires a common timestamp")
        if self.fallback_state not in ("NO_AUTHORITY", "CONFLICT_HOLD", "PROPOSED_ONLY"):
            raise ValueError("Unknown arbitration fallback state")
        if self.fallback_state == "PROPOSED_ONLY":
            if not isinstance(self.command, NavigationCommand) or self.selected_source != self.command.source.id:
                raise ValueError("Arbitration selection requires matching source and command")
        elif self.command is not None or self.selected_source is not None:
            raise ValueError("Arbitration fallback cannot carry authority")
        if not isinstance(self.rejections, dict) or any(not isinstance(k, str) or not k or
                not isinstance(v, str) or not v for k, v in self.rejections.items()):
            raise ValueError("Arbitration rejections require source IDs and reasons")


class PassiveArbiter:
    """Deterministic proposed authority. No command is transmitted."""
    def __init__(self, priorities, expected_frame="local_ned"):
        if (not priorities or len(priorities) > 8 or any(not isinstance(key, str) or not key or type(value) is not int
                                  for key, value in priorities.items())):
            raise ValueError("Authority priorities require nonempty source IDs and integer priorities")
        if expected_frame not in REFERENCE_FRAMES:
            raise ValueError("Unregistered arbitration reference frame")
        self.priorities, self.expected_frame = dict(priorities), expected_frame

    def select(self, commands, now):
        if not isinstance(commands, (tuple, list)) or len(commands) > 32 or not isinstance(now, Timestamp):
            raise ValueError("Arbitration requires at most 32 proposals and a common timestamp")
        candidates, rejected = {}, {}
        for command in commands:
            if not isinstance(command, NavigationCommand):
                raise ValueError("Arbitration requires typed navigation commands")
            source = command.source.id
            reason = command.rejection(now, self.expected_frame)
            if source not in self.priorities:
                reason = "unregistered_authority"
            if source in candidates or source in rejected:
                candidates.pop(source, None)
                rejected[source] = "duplicate_source_conflict"
            elif reason:
                rejected[source] = reason
            else:
                candidates[source] = command
        if not candidates:
            return ArbitrationDecision(now, None, None, "NO_AUTHORITY", dict(sorted(rejected.items())))
        priority = max(self.priorities[source] for source in candidates)
        winners = sorted(source for source in candidates if self.priorities[source] == priority)
        if len(winners) > 1:
            rejected.update({source: "equal_priority_conflict" for source in winners})
            return ArbitrationDecision(now, None, None, "CONFLICT_HOLD", dict(sorted(rejected.items())))
        selected = winners[0]
        rejected.update({source: "lower_priority" for source in candidates if source != selected})
        return ArbitrationDecision(now, selected, candidates[selected], "PROPOSED_ONLY", dict(sorted(rejected.items())))


# The common codec registers these dataclasses alongside sensor/state schemas.
INTERFACE_CONTRACTS = (NavigationCommand, NavigationInput, InterfaceResult,
                       PolicyIdentity, ArbitrationDecision)
