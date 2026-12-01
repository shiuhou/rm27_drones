"""Pure route behavior; ideal telemetry is not simulated flight qualification."""
from collections import Counter
import json
import math
from pathlib import Path
import socket
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "onboard/python"))
from first_flight import FlightState, Settings
from visual_mission import BearingReceiver, TargetMap, VisualMission, VisualObservation, validate_visual_config


class IdealFlight:
    def __init__(self, target=None):
        self.mission = VisualMission(Settings(initial_reference_height_m=.04, min_battery_voltage_v=7.), target or TargetMap())
        self.state = FlightState(position=(0., 0., -.04), yaw=math.radians(15.), mode="POSCTL", landed=True,
                                 navigation_valid=True, rc_ok=True, prearm_ok=True, system_ok=True, battery_v=8.)
        self.tick = 0
        self.now = 0.
        self.dt = 1 / self.mission.config.rate_hz
        self.sequence = 0
        self.actions = Counter()
        self.position_commands = []

    def observation(self, **changes):
        self.sequence += 1
        target = self.mission.target.position_ned_m
        values = dict(bearing_rad=math.atan2(target[1] - self.state.position[1], target[0] - self.state.position[0]),
                      captured_monotonic_s=self.now, epoch=0, sequence=self.sequence)
        values.update(changes)
        return VisualObservation(**values)

    def step(self, *, detect=True):
        self.now = self.tick * self.dt
        self.tick += 1
        if detect:
            self.mission.update_observation(self.observation(), self.now)
        self.state.receipts = {name: self.now for name in ("heartbeat", "position", "attitude", "estimator", "landed", "battery", "rc")}
        before = self.state.position
        actions = self.mission.step(self.state, self.now)
        for action in actions:
            self.actions[action["kind"]] += 1
            if action["kind"] == "position":
                self.position_commands.append(action)
                self.state.position = tuple(action["position_ned_m"])
                self.state.yaw = action["yaw_rad"]
                self.state.landed = self.state.position[2] >= -.04
            elif action["kind"] == "offboard":
                self.state.mode = "OFFBOARD"
            elif action["kind"] == "arm":
                self.state.armed = True
            elif action["kind"] == "land":
                self.state.mode = "LAND"
                self.state.position = (*self.state.position[:2], -.04)
                self.state.armed, self.state.landed = False, True
        self.state.velocity = tuple((new - old) / self.dt for old, new in zip(before, self.state.position))
        return actions

    def until(self, condition):
        for _ in range(2400):
            self.step()
            if condition(self.mission):
                return
            assert self.mission.phase not in self.mission.terminal, self.mission.reason
        pytest.fail("Ideal route did not reach the requested phase")


def test_complete_visual_route_uses_map_and_bounded_references_then_observed_land():
    flight = IdealFlight()
    flight.until(lambda mission: mission.phase == "COMPLETE")
    mission = flight.mission
    assert mission.approach_goal == (2., 0., -1.)
    assert mission.hover_origin == (0., 0., -1.)
    assert flight.state.position == (0., 0., -.04)
    assert [item["phase"] for item in mission.transitions] == [
        "PREFLIGHT", "PRIME", "OFFBOARD", "ARM", "TAKEOFF", "HOLD", "ACQUIRE", "ALIGN",
        "APPROACH", "OBSERVE", "RETREAT", "SETTLE", "LAND", "COMPLETE"]
    entered = {item["phase"]: item["elapsed_s"] for item in mission.transitions}
    assert entered["RETREAT"] - entered["OBSERVE"] >= 3.
    assert flight.actions["offboard"] == flight.actions["arm"] == flight.actions["land"] == 1
    for first, second in zip(flight.position_commands, flight.position_commands[1:]):
        assert math.dist(first["position_ned_m"], second["position_ned_m"]) <= .2 * flight.dt + 1e-9
        angle = second["yaw_rad"] - first["yaw_rad"]
        assert abs(math.atan2(math.sin(angle), math.cos(angle))) <= math.radians(30.) * flight.dt + 1e-9


def test_tilted_marker_plane_preserves_hover_height_and_signed_distance_through_return():
    length = math.hypot(.968, .25)
    target = TargetMap((3., 0., -1.2424), (-.968/length, 0., -.25/length), 1.)
    flight = IdealFlight(target)
    assert flight.mission.approach_goal is None
    flight.until(lambda mission: mission.phase == "COMPLETE")
    goal = flight.mission.approach_goal
    assert goal == pytest.approx((1.9045847400090317, 0., -1.))
    signed_distance = sum(n*(g-c) for n, g, c in zip(target.front_normal_ned, goal, target.position_ned_m))
    assert signed_distance == pytest.approx(1.)
    begin = next(item["elapsed_s"] for item in flight.mission.transitions if item["phase"] == "ACQUIRE")
    assert all(action["position_ned_m"][2] == -1. for action in flight.position_commands if action["issued_s"] >= begin)
    assert flight.mission.hover_origin == (0., 0., -1.) and flight.state.position == (0., 0., -.04)


def test_marker_plane_parallel_to_hover_plane_is_rejected_and_route_bound_remains():
    with pytest.raises(ValueError, match="horizontal component"):
        TargetMap(front_normal_ned=(0., 0., -1.))
    length = math.hypot(.968, .25)
    flight = IdealFlight(TargetMap((5., 0., -1.2424), (-.968/length, 0., -.25/length), 1.))
    for _ in range(1000):
        flight.step()
        if flight.mission.phase in flight.mission.terminal:
            break
    assert flight.mission.phase == "FAILED" and flight.mission.reason == "target_map_outside_short_route"
    assert not any(item["phase"] == "APPROACH" for item in flight.mission.transitions)
    assert flight.actions["land"] == 1


def test_visual_loss_freezes_reference_and_requires_new_confirmed_acquisition():
    flight = IdealFlight()
    flight.until(lambda mission: mission.phase == "APPROACH" and mission.reference[0] > .3)
    mission = flight.mission
    stopped = mission.reference
    mission.miss(flight.now)
    flight.step(detect=False)
    assert mission.phase == "ACQUIRE" and mission.reference == stopped and mission.speed == 0.
    # A late result captured before loss, even with a new sequence, cannot resume.
    old_capture = flight.observation(captured_monotonic_s=flight.now - .1)
    assert not mission.update_observation(old_capture, flight.now)
    flight.step(detect=False)
    assert mission.reference == stopped
    first = flight.observation()
    assert mission.update_observation(first, flight.now)
    flight.step(detect=False)
    assert mission.phase == "ACQUIRE" and mission.reference == stopped
    assert not mission.update_observation(first, flight.now)
    # A source duplicate cannot provide the second confirmation or refresh TTL.
    flight.step(detect=False)
    assert mission.phase == "ACQUIRE" and mission.reference == stopped
    assert mission.update_observation(flight.observation(), flight.now)
    flight.step(detect=False)
    assert mission.phase == "ALIGN" and mission.reference == stopped
    flight.step(detect=False)
    assert mission.phase == "APPROACH"
    flight.step()
    assert mission.reference[0] > stopped[0]
    # A persistent loss requests one normal LAND through the inherited abort.
    mission.miss(flight.now)
    for _ in range(410):
        flight.step(detect=False)
        if mission.phase in mission.terminal:
            break
    assert mission.phase == "FAILED" and mission.reason == "visual_acquisition_timeout"
    assert flight.actions["land"] == 1


def test_silent_camera_expiry_stops_approach_and_explicit_miss_preserves_source_identity():
    flight = IdealFlight()
    flight.until(lambda mission: mission.phase == "APPROACH" and mission.reference[0] > .3)
    mission = flight.mission
    for _ in range(8):
        flight.step(detect=False)
    assert mission.phase == "ACQUIRE"
    stopped = mission.reference
    unavailable = flight.observation(bearing_rad=None)
    assert mission.update_observation(unavailable, flight.now)
    assert not mission.update_observation(unavailable, flight.now)
    flight.step(detect=False)
    assert mission.reference == stopped


def test_visual_updates_cannot_reenter_after_manual_takeover():
    flight = IdealFlight()
    flight.until(lambda mission: mission.phase == "APPROACH")
    flight.state.mode = "POSCTL"
    assert flight.step() == []
    assert flight.mission.phase == "TAKEOVER"
    flight.state.mode = "OFFBOARD"
    assert not flight.mission.update_observation(flight.observation(), flight.now)
    assert flight.step() == [] and flight.actions["land"] == 0


@pytest.mark.parametrize("source", ["camera", "flight_state"])
def test_source_epoch_change_uses_terminal_abort_without_reacquisition(source):
    flight = IdealFlight()
    flight.until(lambda mission: mission.phase == "APPROACH")
    if source == "camera":
        assert not flight.mission.update_observation(flight.observation(epoch=1), flight.now)
    else:
        flight.state.epoch = 1
    actions = flight.step()
    assert [action["kind"] for action in actions] == ["land"]
    flight.step()
    assert flight.mission.phase == "FAILED" and flight.actions["land"] == 1


@pytest.fixture
def bearing_wire():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.bind(("127.0.0.1", 0))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserve:
            reserve.bind(("127.0.0.1", 0))
            destination = reserve.getsockname()
        config = dict(target_map=dict(position_ned_m=[3., 0., -1.], front_normal_ned=[-1., 0., 0.], stand_off_m=1.),
            input=dict(bind=list(destination), peer=list(sender.getsockname()), source_id="test-renderer-run", epoch=0,
                       clock_domain="linux_monotonic", clock_epoch=Path("/proc/sys/kernel/random/boot_id").read_text().strip()))
        mission = VisualMission(Settings(initial_reference_height_m=.04, min_battery_voltage_v=7.),
                                validate_visual_config(config))
        with BearingReceiver(config, mission) as receiver:
            yield sender, receiver, config


def bearing_packet(config, sequence, captured, **changes):
    packet = {key: config["input"][key] for key in ("source_id", "epoch", "clock_domain", "clock_epoch")}
    packet.update(schema_version=1, sequence=sequence, captured_monotonic_s=captured, bearing_rad=.15)
    packet.update(changes)
    return json.dumps(packet).encode()


def test_udp_bearings_keep_acquisition_age_dedup_loss_and_epoch_semantics(bearing_wire):
    sender, receiver, config = bearing_wire
    captured = time.monotonic() - .01

    def send(sequence, stamp, **changes):
        sender.sendto(bearing_packet(config, sequence, stamp, **changes), tuple(config["input"]["bind"]))
        return receiver.poll()

    first = send(1, captured)
    assert first["accepted"] == 1 and not first["observation"]["ready"]
    duplicate = send(1, captured)
    assert duplicate["accepted"] == 1 and duplicate["rejected"] == 1
    fresh = send(2, captured + .0001)
    assert fresh["observation"]["ready"] and fresh["accepted"] == 2
    stale = send(3, captured - 1.)
    assert stale["accepted"] == 2 and stale["observation"]["sequence"] == 2
    future = send(4, time.monotonic() + 1.)
    assert future["accepted"] == 2 and future["observation"]["captured_monotonic_s"] == captured + .0001
    missing = send(5, captured + .0002, bearing_rad=None)
    assert missing["accepted"] == 3 and not missing["observation"]["ready"]
    changed = send(6, time.monotonic(), epoch=1)
    assert changed["observation"]["fault"] == "visual_epoch_changed"
    assert receiver.mission.observation is None


def test_udp_bearings_reject_wrong_provenance_malformed_and_oversized_messages(bearing_wire):
    sender, receiver, config = bearing_wire
    captured = time.monotonic() - .01
    destination = tuple(config["input"]["bind"])
    for data in (bearing_packet(config, 1, captured, source_id="other-renderer"),
                 bearing_packet(config, 2, captured, clock_epoch="other-boot"),
                 b'{"schema_version":1,"schema_version":1}', b"x" * 2049):
        sender.sendto(data, destination)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as stranger:
        stranger.sendto(bearing_packet(config, 3, captured), destination)
    status = receiver.poll()
    assert status["received"] == status["rejected"] == 5
    assert status["accepted"] == 0 and receiver.mission.observation is None
    for key, value in (("clock_epoch", "other-boot"), ("bind", ["0.0.0.0", destination[1]])):
        altered = {**config, "input": {**config["input"], key: value}}
        with pytest.raises(ValueError):
            validate_visual_config(altered)
