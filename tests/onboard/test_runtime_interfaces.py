"""Passive interface admission, policy compatibility and deterministic authority."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "onboard/python"))
from runtime_contracts import SourceIdentity, Status, Timestamp, VehicleState
from runtime_state import StateBuilder, ObservationBuilder
from runtime_interfaces import (
    ArbitrationDecision, InterfaceResult, NavigationAdapter, NavigationCommand,
    NavigationInput, PassiveArbiter, PolicyIdentity, evaluate_policy,
)


def stamp(ns=1_000_000_000, clock="simulation", epoch="episode-1"):
    return Timestamp(ns, clock, epoch, "simulation_state")


def proposal(source="navigation", **updates):
    values = dict(source=SourceIdentity(source, 0, 1, "interface"), stamp=stamp(),
                  expires_at_ns=2_000_000_000, frame="local_ned", position_m=(0., 0., -1.),
                  yaw_rad=.1, validity=Status.VALID)
    values.update(updates)
    return NavigationCommand(**values)


def request(valid_vehicle=True):
    builder = StateBuilder()
    if valid_vehicle:
        builder.update("vehicle", VehicleState(SourceIdentity("estimator", 0, 1, "estimator"), stamp(),
            position_m=(0., 0., -1.), orientation_wxyz=(1., 0., 0., 0.),
            linear_velocity_m_s=(0., 0., 0.), validity=Status.VALID))
    observation = ObservationBuilder().build(builder.snapshot(stamp()))
    return NavigationInput(observation, stamp())


@pytest.mark.parametrize("updates", [
    {"schema_version": 2}, {"schema_version": True}, {"expires_at_ns": 1_000_000_000},
    {"frame": "camera"}, {"position_m": (0., 0.)}, {"position_m": (0., 0., float("nan"))},
    {"yaw_rad": float("inf")}, {"position_m": None}, {"validity": "VALID"},
    {"validity": Status.INVALID},
])
def test_command_schema_rejects_invalid_or_incomplete_reference(updates):
    with pytest.raises(ValueError):
        proposal(**updates)


@pytest.mark.parametrize("now,expected", [
    (stamp(999_999_999), "future_command"),
    (stamp(2_000_000_000), "expired_command"),
    (stamp(clock="host_monotonic"), "time_incompatible"),
    (stamp(epoch="episode-2"), "time_incompatible"),
])
def test_command_time_contract(now, expected):
    assert proposal().rejection(now) == expected


def test_navigation_input_requires_structured_observation_and_matching_clock():
    with pytest.raises(ValueError, match="schema"):
        NavigationInput(SimpleNamespace(schema_version=1), stamp())
    observed = request().observation
    with pytest.raises(ValueError, match="clocks"):
        NavigationInput(observed, stamp(clock="host_monotonic"))
    with pytest.raises(ValueError, match="future"):
        NavigationInput(observed, stamp(999_999_999))


def test_navigation_adapter_calls_injected_owner_and_admits_typed_proposal():
    calls = []
    adapter = NavigationAdapter("navigation", lambda value: calls.append(value) or proposal())
    observed = request()
    result = adapter.evaluate(observed, "local_ned")
    assert calls == [observed] and result.status == "READY"
    assert result.command == proposal() and result.error is None


def test_navigation_missing_state_does_not_invoke_owner():
    adapter = NavigationAdapter("navigation", lambda _: pytest.fail("Missing state reached owner"))
    result = adapter.evaluate(request(False))
    assert result.status == "REJECTED" and result.error == "missing_observation:vehicle"


def test_navigation_owner_failure_and_source_spoof_are_explicit():
    def failed(_):
        raise RuntimeError("owner unavailable")
    assert NavigationAdapter("navigation", failed).evaluate(request()).status == "FAILED"
    result = NavigationAdapter("navigation", lambda _: proposal("other")).evaluate(request())
    assert result.error == "output_source_mismatch" and result.command is None
    result = NavigationAdapter("navigation", lambda _: proposal(frame="body_frd")).evaluate(request(), "local_ned")
    assert result.error == "frame_incompatible"


class Policy:
    def __init__(self, versions=(1,), command=None, required=("vehicle",)):
        self.identity = PolicyIdentity("policy", "untrained-mock-v1", versions, required)
        self.command = command or proposal("policy")
        self.calls = 0

    def infer(self, observation):
        self.calls += 1
        return self.command


def clock_ticks(*ticks):
    sequence = iter(ticks)
    return lambda: next(sequence)


def test_policy_metadata_schema_validation_without_loading_model():
    adapter = Policy(versions=(2,))
    result = evaluate_policy(adapter, request(), timeout_ns=100, clock=clock_ticks(0, 1))
    assert result.status == "INCOMPATIBLE" and adapter.calls == 0
    with pytest.raises(ValueError):
        PolicyIdentity("policy", "", (1,))
    with pytest.raises(ValueError):
        PolicyIdentity("policy", "v1", (True,))


def test_policy_uses_required_mask_and_rejects_invalid_output():
    adapter = Policy()
    result = evaluate_policy(adapter, request(False), timeout_ns=100)
    assert result.status == "REJECTED" and adapter.calls == 0
    adapter.command = "bad-output"
    result = evaluate_policy(adapter, request(), timeout_ns=100, clock=clock_ticks(1000, 1010))
    assert result.error == "invalid_policy_output" and result.command is None


def test_policy_timeout_revokes_output_and_preserves_simulation_timestamp():
    adapter = Policy()
    observed = request()
    original = observed.observation.stamp
    result = evaluate_policy(adapter, observed, timeout_ns=10, clock=clock_ticks(1000, 1010))
    assert result.status == "TIMEOUT" and result.command is None
    assert result.elapsed_host_ns == 10 and observed.observation.stamp == original
    ready = evaluate_policy(adapter, observed, timeout_ns=10, clock=clock_ticks(5000, 5009))
    assert ready.status == "READY" and ready.command.stamp == original


def test_policy_output_source_is_bound_to_metadata_identity():
    result = evaluate_policy(Policy(command=proposal("navigation")), request(), timeout_ns=100,
                             clock=clock_ticks(0, 1))
    assert result.error == "output_source_mismatch"


def test_arbitration_is_order_independent_and_remains_passive():
    arbiter = PassiveArbiter({"navigation": 10, "policy": 5})
    commands = [proposal(), proposal("policy")]
    first = arbiter.select(commands, stamp())
    second = arbiter.select(list(reversed(commands)), stamp())
    assert first == second and first.selected_source == "navigation"
    assert first.fallback_state == "PROPOSED_ONLY" and first.passive
    assert first.rejections == {"policy": "lower_priority"}


def test_arbitration_expiration_and_frame_rejections_have_no_authority():
    arbiter = PassiveArbiter({"navigation": 10, "policy": 5})
    result = arbiter.select([proposal(), proposal("policy", frame="body_frd")], stamp(2_000_000_000))
    assert result.command is None and result.selected_source is None
    assert result.fallback_state == "NO_AUTHORITY"
    assert result.rejections == {"navigation": "expired_command", "policy": "expired_command"}
    assert arbiter.select([proposal(frame="body_frd")], stamp()).rejections["navigation"] == "frame_incompatible"


def test_arbitration_conflict_holds_instead_of_lexicographic_authority():
    arbiter = PassiveArbiter({"navigation": 10, "policy": 10})
    result = arbiter.select([proposal(), proposal("policy")], stamp())
    assert result.fallback_state == "CONFLICT_HOLD" and result.command is None
    assert set(result.rejections.values()) == {"equal_priority_conflict"}
    duplicate = arbiter.select([proposal(), proposal()], stamp())
    assert duplicate.rejections == {"navigation": "duplicate_source_conflict"}


def test_arbitration_expired_preferred_source_falls_back_to_valid_lower_priority():
    arbiter = PassiveArbiter({"navigation": 10, "policy": 5})
    result = arbiter.select([proposal(), proposal("policy", expires_at_ns=3_000_000_000)], stamp(2_000_000_000))
    assert result.selected_source == "policy" and result.rejections == {"navigation": "expired_command"}
    assert arbiter.select([], stamp()).fallback_state == "NO_AUTHORITY"


def test_ground_truth_never_receives_proposed_authority():
    command = replace(proposal(), source=SourceIdentity("navigation", 0, 1, "ground_truth"))
    result = PassiveArbiter({"navigation": 10}).select([command], stamp())
    assert result.rejections == {"navigation": "evaluation_source_forbidden"}
    assert result.command is None


def test_arbitration_input_capacity_and_decision_schema_are_enforced():
    arbiter = PassiveArbiter({"navigation": 10})
    with pytest.raises(ValueError):
        arbiter.select([proposal()] * 33, stamp())
    with pytest.raises(ValueError):
        replace(arbiter.select([], stamp()), passive=False)
    with pytest.raises(ValueError):
        InterfaceResult("READY", None, None, 0)


@pytest.mark.parametrize("interface", ["navigation", "policy"])
@pytest.mark.parametrize("completed,error", [(120, "expired_command"), (99, "host_clock_precedes_request")])
def test_host_proposal_is_rechecked_at_callable_completion(interface, completed, error):
    now = Timestamp(100, "linux_monotonic", "host-boot", "runtime_evaluation")
    observed = ObservationBuilder().build(StateBuilder().snapshot(now))
    submitted = NavigationInput(observed, now)
    command = proposal(interface, stamp=now, expires_at_ns=110)
    clock = clock_ticks(90, completed)
    if interface == "navigation":
        result = NavigationAdapter("navigation", lambda _: command, required_validity=(), clock=clock).evaluate(submitted)
    else:
        result = evaluate_policy(Policy(command=command, required=()), submitted, timeout_ns=100, clock=clock)
    assert result.command is None and result.error == error
    assert result.status == ("REJECTED" if error == "expired_command" else "FAILED")
    assert submitted.requested_at == now
