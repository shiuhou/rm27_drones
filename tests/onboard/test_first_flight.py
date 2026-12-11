from dataclasses import replace
import json
import math
from pathlib import Path
import socket
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "onboard/python"))

from first_flight import (ESTIMATOR_CONST_POS_MODE, ESTIMATOR_POS_HORIZ_REL,
                          FlightState, Mission, Settings,
                          demo, health_errors, load_config)
from first_flight_mavlink import FlightLink, NAVIGATION_FLAGS, POSITION_MASK, operate
from telemetry import Telemetry, mav


CHANNELS = ("heartbeat", "position", "attitude", "estimator", "landed", "battery", "rc")


def settings(**changes):
    return replace(Settings(initial_reference_height_m=.04, min_battery_voltage_v=7.), **changes)


def state_at(now, **changes):
    return replace(FlightState(position=(10., -2., -.04), mode="POSCTL", landed=True,
                               navigation_valid=True, rc_ok=True, prearm_ok=True,
                               system_ok=True, battery_v=8., receipts={name: now for name in CHANNELS}), **changes)


def flying(heading=0.):
    mission = Mission(settings())
    state = state_at(0., yaw=heading)
    mission.step(state, 0.)
    for tick in range(1, 31):
        mission.step(state_at(tick * .05, yaw=heading), tick * .05)
    assert mission.phase == "OFFBOARD"
    actions = mission.step(state_at(1.55, yaw=heading, mode="OFFBOARD"), 1.55)
    assert [action["kind"] for action in actions] == ["position", "arm"]
    state = state_at(1.6, yaw=heading, mode="OFFBOARD", armed=True)
    mission.step(state, 1.6)
    assert mission.phase == "TAKEOFF"
    return mission, state


@pytest.mark.parametrize("change", [dict(rate_hz=True), dict(height_m=float("nan")), dict(height_m=2.),
                                    dict(prime_s=.5), dict(distance_m=-1), dict(max_duration_s=181),
                                    dict(initial_reference_height_m=1.), dict(max_tracking_error_m=.1)])
def test_invalid_settings_are_rejected(change):
    with pytest.raises(ValueError):
        settings(**change)


def test_default_draft_has_no_endpoint_or_execution_and_does_not_invent_installation_values():
    config, values = load_config(ROOT / "configs/rk3576/first_flight.json")
    assert config["link"] is None and config["execution_enabled"] is False
    assert values.initial_reference_height_m is None and values.min_battery_voltage_v is None
    errors = health_errors(state_at(0.), 0., values, preflight=True)
    assert {"ground_reference_not_configured", "battery_limit_not_configured"} <= set(errors)


def test_near_ground_gate_requires_estimator_rest_relative_position_and_fresh_valid_touchdown_range():
    config = settings(near_ground_gate_enabled=True)
    state = state_at(1., navigation_valid=False, at_rest=True,
                     estimator_flags=ESTIMATOR_CONST_POS_MODE | ESTIMATOR_POS_HORIZ_REL,
                     distance_m=.02, distance_valid=True)
    state.receipts["distance"] = 1.
    assert health_errors(state, 1., config) == []

    assert health_errors(replace(state, at_rest=False), 1., config) == []
    rising = replace(state, at_rest=False, landed=False)
    assert health_errors(rising, 1., config, before_takeoff=False) == []
    assert "near_ground_distance_invalid" in health_errors(
        replace(rising, distance_valid=False), 1., config, before_takeoff=False)

    for changes, reason in ((dict(landed=False), "near_ground_landed_required"),
                            (dict(velocity=(0., .3, 0.)), "vehicle_not_stationary"),
                            (dict(estimator_flags=ESTIMATOR_CONST_POS_MODE),
                             "near_ground_pos_horiz_rel_required"),
                            (dict(distance_valid=False), "near_ground_distance_invalid"),
                            (dict(distance_m=0.), "near_ground_distance_invalid"),
                            (dict(receipts={name: 1. for name in CHANNELS}),
                             "near_ground_distance_invalid")):
        candidate = replace(state, **changes)
        assert reason in health_errors(candidate, 1., config)


def test_transition_height_is_fail_closed_to_predicted_horizontal_aiding():
    config = settings(near_ground_gate_enabled=True)
    state = state_at(1., position=(10., -2., -.19), at_rest=False,
                     estimator_flags=ESTIMATOR_POS_HORIZ_REL,
                     navigation_valid=False, pred_pos_horiz_rel=False)
    state.receipts["distance"] = 1.
    assert "navigation_invalid" in health_errors(state, 1., config, ground_z=0.)
    state.pred_pos_horiz_rel = True
    state.navigation_valid = True
    assert "navigation_invalid" not in health_errors(state, 1., config, ground_z=0.)


def test_near_ground_failure_requests_immediate_land_after_control_is_owned():
    config = settings(near_ground_gate_enabled=True)
    mission = Mission(config)
    mission.started = mission.entered = mission.last_tick = 1.
    mission.phase = "TAKEOFF"
    mission.control_requested = mission.arm_requested = True
    mission.epoch = 0
    mission.origin = mission.reference = (10., -2., -.04)
    mission.ground_z = 0.
    state = state_at(1.05, position=(10., -2., -.10), mode="OFFBOARD", armed=True,
                     at_rest=False, estimator_flags=ESTIMATOR_POS_HORIZ_REL,
                     navigation_valid=False, distance_m=.02, distance_valid=False)
    state.receipts["distance"] = 1.05
    assert [action["kind"] for action in mission.step(state, 1.05)] == ["land"]
    assert mission.phase == "ABORT_LAND"


def test_synthetic_demo_completes_but_is_not_flight_evidence():
    result = demo(settings())
    assert result["passed"] and result["phase"] == "COMPLETE"
    assert result["run_type"] == "synthetic_state_machine_demo"
    assert result["SITL"] == result["hardware"] == result["physics"] == "NOT_RUN"
    assert result["action_counts"]["arm"] == result["action_counts"]["land"] == 1
    assert result["final_position_ned_m"] == pytest.approx([10, 1, -.04])


@pytest.mark.parametrize("heading,delta", [(0., (3., 0.)), (math.pi / 2, (0., 3.)),
                                           (-math.pi / 2, (0., -3.)), (math.pi, (-3., 0.))])
def test_ground_height_heading_and_rate_limited_reference(heading, delta):
    mission, state = flying(heading)
    assert mission.goal == pytest.approx([10., -2., -1.])
    previous = mission.reference
    for tick in range(33, 1000):
        now = tick * .05
        state = state_at(now, position=mission.reference, yaw=heading, mode="OFFBOARD", armed=True, landed=False)
        actions = mission.step(state, now)
        if mission.phase == "LAND":
            assert actions[-1]["kind"] == "land"
            break
        assert math.dist(previous, mission.reference) <= .2 * .05 + 1e-9
        assert all(action.get("yaw_rad", heading) == heading for action in actions)
        previous = mission.reference
    else:
        pytest.fail("Route did not reach LAND")
    assert mission.goal == pytest.approx([10 + delta[0], -2 + delta[1], -1.])
    phases = [row["phase"] for row in mission.transitions]
    assert phases == ["PREFLIGHT", "PRIME", "OFFBOARD", "ARM", "TAKEOFF", "HOLD", "FORWARD", "SETTLE", "LAND"]


@pytest.mark.parametrize("field,value", [("rc_ok", False), ("navigation_valid", False),
                                        ("prearm_ok", False), ("battery_v", 6.5),
                                        ("mode", "ALTCTL"), ("armed", True), ("landed", False)])
def test_preflight_failure_never_requests_mode_or_arming(field, value):
    mission = Mission(settings())
    for tick in range(102):
        assert mission.step(state_at(tick * .05, **{field: value}), tick * .05) == []
    assert mission.phase == "FAILED"


@pytest.mark.parametrize("fault", ["stale", "epoch", "tilt", "battery", "jump", "yaw", "nan", "clock_gap",
                                  "navigation", "rc", "system", "future_receipt"])
def test_airborne_fault_requests_land_once_without_forced_disarm_or_stale_positions(fault):
    mission, _ = flying()
    state = state_at(1.65, mode="OFFBOARD", armed=True)
    now = 1.65
    if fault == "stale":
        state.receipts["position"] = 0
    elif fault == "epoch":
        state.epoch = 1
    elif fault == "tilt":
        state.tilt = math.radians(30)
    elif fault == "battery":
        state.battery_v = 6.
    elif fault == "jump":
        state.position = (12., -2., -.04)
    elif fault == "yaw":
        state.yaw = math.pi / 2
    elif fault == "nan":
        state.position = (float("nan"), -2., -.04)
    elif fault == "navigation":
        state.navigation_valid = False
    elif fault == "rc":
        state.rc_ok = False
    elif fault == "system":
        state.system_ok = False
    elif fault == "future_receipt":
        state.receipts["position"] = now + .1
    else:
        now = 2.
        state = state_at(now, mode="OFFBOARD", armed=True)
    actions = mission.step(state, now)
    assert [action["kind"] for action in actions] == ["land"]
    assert mission.phase == "ABORT_LAND"
    assert mission.step(state_at(now + .05, mode="LAND", armed=True, landed=False), now + .05) == []
    mission.step(state_at(now + .1, mode="LAND", armed=False, landed=True), now + .1)
    assert mission.phase == "FAILED" and mission.reason


def test_missing_heartbeat_after_reset_is_not_pilot_takeover():
    mission, _ = flying()
    assert mission.step(FlightState(epoch=1), 1.65) == []
    assert mission.phase == "FAILED"
    assert mission.reason == "stale_heartbeat"


def test_pilot_takeover_is_terminal_and_does_not_command_land_or_reenter():
    mission, _ = flying()
    assert mission.step(state_at(1.65, mode="POSCTL", armed=True), 1.65) == []
    assert mission.phase == "TAKEOVER"
    assert mission.step(state_at(1.7, mode="OFFBOARD", armed=True), 1.7) == []


def test_complete_link_loss_exits_without_blind_land_or_resuming_on_reconnect():
    mission, _ = flying()
    lost = state_at(1.65, mode="OFFBOARD", armed=True, receipts={})
    assert mission.step(lost, 1.65) == []
    assert mission.phase == "FAILED" and "stale_heartbeat" in mission.reason
    assert mission.step(state_at(1.7, mode="OFFBOARD", armed=True, epoch=1), 1.7) == []
    assert mission.phase == "FAILED"


@pytest.mark.parametrize("fault", ["epoch", "heartbeat", "landed_receipt"])
def test_landing_confirmation_cannot_use_reset_or_stale_evidence(fault):
    mission, _ = flying()
    mission.transition("LAND", 1.6)
    mission.step(state_at(1.65, mode="LAND", armed=True, landed=False), 1.65)
    current = state_at(1.7, mode="LAND", armed=False, landed=True)
    if fault == "epoch":
        current.epoch += 1
    elif fault == "heartbeat":
        current.receipts["heartbeat"] = -10
    else:
        current.receipts["landed"] = -10
        mission.entered = 1.7 - mission.config.landing_timeout_s - .01
    assert mission.step(current, 1.7) == []
    assert mission.phase == "FAILED" and mission.reason


def test_settling_requires_continuous_position_speed_and_heading_acceptance():
    mission, _ = flying()
    mission.reference = mission.goal
    mission.transition("HOLD", 1.6)
    for tick in range(33, 90):
        now = tick * .05
        mission.step(state_at(now, position=mission.goal, mode="OFFBOARD", armed=True), now)
    now = 4.5
    mission.step(state_at(now, position=mission.goal, mode="OFFBOARD", armed=True, velocity=(.2, 0., 0.)), now)
    for tick in range(91, 150):
        now = tick * .05
        mission.step(state_at(now, position=mission.goal, mode="OFFBOARD", armed=True), now)
    assert mission.phase == "HOLD"


def test_landing_needs_both_ground_and_disarm_and_does_not_require_flow_near_ground():
    mission, _ = flying()
    mission.transition("LAND", 1.6)
    mission.step(state_at(1.65, mode="LAND", armed=True), 1.65)
    assert mission.phase == "LAND"
    mission.step(state_at(1.7, mode="LAND", armed=False, landed=False), 1.7)
    assert mission.phase == "LAND"
    mission.step(state_at(1.75, mode="LAND", armed=False, landed=True, navigation_valid=False), 1.75)
    assert mission.phase == "COMPLETE"


def test_land_transition_stops_position_output_when_navigation_becomes_stale():
    mission, _ = flying()
    mission.transition("LAND", 1.6)
    state = state_at(1.65, mode="OFFBOARD", armed=True)
    state.receipts["position"] = 0.
    assert mission.step(state, 1.65) == []
    assert mission.phase == "ABORT_LAND"


def test_manual_disarm_on_ground_cannot_replace_observation_of_px4_land_mode():
    mission, _ = flying()
    mission.transition("LAND", 1.6)
    mission.step(state_at(1.65, mode="POSCTL", landed=True, armed=False), 1.65)
    assert mission.phase == "TAKEOVER"


def test_abort_wait_is_bounded_even_when_loop_repeatedly_stalls():
    mission, _ = flying()
    mission.abort("first_fault", state_at(1.65, mode="OFFBOARD", armed=True), 1.65)
    for now in range(3, 35):
        assert mission.step(state_at(float(now), mode="OFFBOARD", armed=True), float(now)) == []
    assert mission.phase == "FAILED" and mission.reason == "first_fault"


def test_prearm_failure_after_priming_does_not_issue_arm():
    mission = Mission(settings())
    mission.step(state_at(0.), 0.)
    assert mission.step(state_at(.05, prearm_ok=False), .05) == []
    assert mission.phase == "FAILED"


def test_offboard_and_arming_need_observed_telemetry_confirmation():
    mission = Mission(settings())
    for tick in range(130):
        now = tick * .05
        actions = mission.step(state_at(now), now)
        assert "arm" not in [action["kind"] for action in actions]
    mission.step(state_at(6.55), 6.55)
    assert mission.phase == "FAILED" and mission.reason == "offboard_not_confirmed"


@pytest.fixture
def link_factory():
    peers = []

    def create(execute=False):
        peer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        peer.bind(("127.0.0.1", 0))
        peer.settimeout(.03)
        peers.append(peer)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reservation:
            reservation.bind(("127.0.0.1", 0))
            bind = reservation.getsockname()
        config = dict(bind=list(bind), peer=list(peer.getsockname()), system=1, component=1)
        return FlightLink(config, settings(), execute=execute), peer

    yield create
    for peer in peers:
        peer.close()


def decode(packet):
    return mav.MAVLink(None).parse_buffer(packet)[0]


def heartbeat():
    return mav.MAVLink_heartbeat_message(mav.MAV_TYPE_QUADROTOR, mav.MAV_AUTOPILOT_PX4,
                                         0, 3 << 16, mav.MAV_STATE_STANDBY, 3)


def test_read_only_candidate_and_existing_monitor_block_all_flight_output_at_socket(link_factory):
    link, peer = link_factory()
    message = mav.MAVLink_command_long_message(1, 1, mav.MAV_CMD_COMPONENT_ARM_DISARM, 0, 1, 0, 0, 0, 0, 0, 0)
    with link:
        assert not link.send(message)
        assert not link.send(heartbeat())
        assert link.sent == 0
        with pytest.raises(socket.timeout):
            peer.recvfrom(2048)
    assert "COMMAND_LONG" not in Telemetry.allowed


def test_actual_mavlink_wire_has_fixed_ned_yaw_and_only_normal_arm_land(link_factory):
    link, peer = link_factory(execute=True)
    with link:
        action = dict(kind="position", position_ned_m=[10., 1., -1.], yaw_rad=math.pi / 2,
                      issued_s=1., expires_s=1.1)
        link.dispatch(action, 1.05)
        message = decode(peer.recvfrom(2048)[0])
        assert message.coordinate_frame == mav.MAV_FRAME_LOCAL_NED and message.type_mask == POSITION_MASK
        assert [message.x, message.y, message.z, message.yaw] == pytest.approx([10, 1, -1, math.pi / 2])
        for kind, command in (("offboard", mav.MAV_CMD_DO_SET_MODE),
                              ("arm", mav.MAV_CMD_COMPONENT_ARM_DISARM), ("land", mav.MAV_CMD_NAV_LAND)):
            link.dispatch(dict(kind=kind, issued_s=1., expires_s=1.1), 1.05)
            message = decode(peer.recvfrom(2048)[0])
            assert message.command == command and message.target_system == message.target_component == 1
            if kind == "arm":
                assert message.param1 == 1 and message.param2 == 0
        with pytest.raises(ValueError, match="expired"):
            link.dispatch(action, 1.2)


@pytest.mark.parametrize("command,param1,param2,target", [(mav.MAV_CMD_COMPONENT_ARM_DISARM, 0, 0, 1),
    (mav.MAV_CMD_COMPONENT_ARM_DISARM, 1, 21196, 1), (mav.MAV_CMD_DO_SET_MODE, 1, 4, 1),
    (mav.MAV_CMD_PREFLIGHT_REBOOT_SHUTDOWN, 1, 0, 1), (mav.MAV_CMD_NAV_LAND, 0, 0, 2)])
def test_flight_bridge_rejects_disarm_force_reboot_other_modes_and_targets(link_factory, command, param1, param2, target):
    link, peer = link_factory(execute=True)
    with link:
        message = mav.MAVLink_command_long_message(target, 1, command, 0, param1, param2, 0, 0, 0, 0, 0)
        assert not link.send(message)
        with pytest.raises(socket.timeout):
            peer.recvfrom(2048)


def test_wrong_source_crc_and_repeated_position_do_not_refresh_state(link_factory):
    link, peer = link_factory()
    encoder = mav.MAVLink(None, srcSystem=1, srcComponent=1)
    with link:
        peer.sendto(heartbeat().pack(encoder), link.sock.getsockname())
        link.poll()
        position = mav.MAVLink_local_position_ned_message(1000, 10, -2, -.04, 0, 0, 0)
        peer.sendto(position.pack(encoder), link.sock.getsockname())
        link.poll()
        stamp = link.state().receipts["position"]
        peer.sendto(position.pack(encoder), link.sock.getsockname())
        link.poll()
        assert link.state().receipts["position"] == stamp
        wrong = mav.MAVLink(None, srcSystem=2, srcComponent=1)
        peer.sendto(mav.MAVLink_local_position_ned_message(2000, 20, 0, 0, 0, 0, 0).pack(wrong), link.sock.getsockname())
        link.poll()
        assert link.state().position == pytest.approx([10, -2, -.04])
        packet = bytearray(position.pack(encoder))
        packet[-1] ^= 1
        peer.sendto(packet, link.sock.getsockname())
        link.poll()
        assert link.state().receipts["position"] == stamp
        assert link.rejected >= 2 and link.sent == 0


def test_position_jump_and_clock_regression_invalidate_epoch(link_factory):
    link, peer = link_factory()
    encoder = mav.MAVLink(None, srcSystem=1, srcComponent=1)
    with link:
        for message in (heartbeat(), mav.MAVLink_local_position_ned_message(1000, 0, 0, 0, 0, 0, 0),
                        mav.MAVLink_local_position_ned_message(1050, 2, 0, 0, 0, 0, 0),
                        mav.MAVLink_local_position_ned_message(1, 2, 0, 0, 0, 0, 0)):
            peer.sendto(message.pack(encoder), link.sock.getsockname())
            link.poll()
        assert link.state().epoch == 2


def test_preflight_wire_fields_are_required_instead_of_inferred_from_heartbeat(link_factory):
    link, peer = link_factory()
    encoder = mav.MAVLink(None, srcSystem=1, srcComponent=1)
    flags = mav.MAV_SYS_STATUS_PREARM_CHECK | mav.MAV_SYS_STATUS_SENSOR_RC_RECEIVER
    messages = [heartbeat(), mav.MAVLink_local_position_ned_message(1000, 10, -2, -.04, 0, 0, 0),
                mav.MAVLink_attitude_message(1000, 0, 0, math.pi / 2, 0, 0, 0),
                mav.MAVLink_estimator_status_message(1000000, NAVIGATION_FLAGS, 0, 0, 0, 0, 0, 0, .1, .1),
                mav.MAVLink_extended_sys_state_message(0, mav.MAV_LANDED_STATE_ON_GROUND),
                mav.MAVLink_sys_status_message(flags, flags, flags, 0, 8000, 0, 90, 0, 0, 0, 0, 0, 0),
                mav.MAVLink_rc_channels_message(1000, 8, *([1500] * 18), 100)]
    with link:
        for message in messages:
            peer.sendto(message.pack(encoder), link.sock.getsockname())
            link.poll()
        state = link.state()
        assert not health_errors(state, time.monotonic(), settings(), preflight=True)
        assert state.yaw == pytest.approx(math.pi / 2)
        assert link.sent == 0


@pytest.mark.parametrize("flags,valid", [(1023, True), (1023 & ~128, True), (1023 & ~8, False),
    (1023 & ~256, False), ((1023 & ~128) | 1024, False), ((1023 & ~128) | 2048, False)])
def test_px4_117_resting_estimator_requires_active_aiding_and_no_faults(link_factory, flags, valid):
    # PX4 1.17 get_ekf_soln_status sets CONST_POS also for vehicle_at_rest.
    # 1023 was captured from the actual GPS-aided SIH, not invented healthy flags.
    link, peer = link_factory()
    encoder = mav.MAVLink(None, srcSystem=1, srcComponent=1)
    with link:
        peer.sendto(heartbeat().pack(encoder), link.sock.getsockname())
        link.poll()
        peer.sendto(mav.MAVLink_estimator_status_message(
            1000000, flags, 0, 0, 0, 0, 0, 0, .1, .1).pack(encoder), link.sock.getsockname())
        link.poll()
        assert "estimator" in link.state().receipts
        assert link.state().navigation_valid is valid


def test_distance_sensor_and_estimator_rest_flags_are_preserved_for_near_ground_gate(link_factory):
    link, peer = link_factory()
    encoder = mav.MAVLink(None, srcSystem=1, srcComponent=1)
    flags = mav.ESTIMATOR_CONST_POS_MODE | mav.ESTIMATOR_POS_HORIZ_REL
    messages = [
        heartbeat(),
        mav.MAVLink_local_position_ned_message(1000, 0., 0., -.04, 0., 0., 0.),
        mav.MAVLink_estimator_status_message(1000000, flags, 0., 0., 0., 0., 0., 0., .1, .1),
        mav.MAVLink_distance_sensor_message(1000, 2, 600, 8, mav.MAV_DISTANCE_SENSOR_LASER,
                                            0, mav.MAV_SENSOR_ROTATION_PITCH_270, 0),
    ]
    with link:
        for message in messages:
            peer.sendto(message.pack(encoder), link.sock.getsockname())
            link.poll()
        state = link.state()
        assert not state.at_rest
        assert state.estimator_flags == flags
        assert "near_ground_landed_required" in health_errors(
            state, time.monotonic(), settings(near_ground_gate_enabled=True), ground_z=0.)
        assert state.distance_valid and state.distance_m == pytest.approx(.08)
        assert "distance" in state.receipts


@pytest.mark.parametrize("healthy", [True, False])
def test_px4_117_prearm_is_health_bit_without_present_or_enabled(link_factory, healthy):
    link, peer = link_factory()
    encoder = mav.MAVLink(None, srcSystem=1, srcComponent=1)
    rc = mav.MAV_SYS_STATUS_SENSOR_RC_RECEIVER
    # PX4 SYS_STATUS sets PREARM only in health, directly from can_arm_mode_flags.
    health = rc | (mav.MAV_SYS_STATUS_PREARM_CHECK if healthy else 0)
    with link:
        peer.sendto(heartbeat().pack(encoder), link.sock.getsockname())
        link.poll()
        message = mav.MAVLink_sys_status_message(rc, rc, health, 0, 8000, 0, 90, 0, 0, 0, 0, 0, 0)
        peer.sendto(message.pack(encoder), link.sock.getsockname())
        link.poll()
        assert "battery" in link.state().receipts
        assert link.state().prearm_ok is healthy


def test_arm_confirmation_delay_does_not_reapply_disarmed_stationarity_checks():
    mission = Mission(settings())
    for tick in range(33):
        now = tick * .05
        mode = "OFFBOARD" if mission.phase in ("OFFBOARD", "ARM") else "POSCTL"
        mission.step(state_at(now, mode=mode), now)
    assert mission.phase == "ARM" and mission.arm_requested
    actions = mission.step(state_at(1.65, mode="OFFBOARD", landed=False, prearm_ok=False,
                                    velocity=(0, .15, 0)), 1.65)
    assert mission.phase == "ARM" and [action["kind"] for action in actions] == ["position"]
    mission.step(state_at(1.7, mode="OFFBOARD", armed=True, landed=False, prearm_ok=False), 1.7)
    assert mission.phase == "TAKEOFF"


def test_reference_brakes_inside_tracking_envelope_during_px4_spool_up():
    mission, _ = flying()
    previous_reference = mission.reference
    previous_speed = 0.
    for tick in range(1, 121):
        now = 1.6 + tick * .05
        actions = mission.step(state_at(now, mode="OFFBOARD", armed=True, landed=True), now)
        assert mission.phase == "TAKEOFF"
        assert [action["kind"] for action in actions] == ["position"]
        distance = math.dist(mission.reference, previous_reference)
        speed = distance / .05
        assert speed <= settings().vertical_speed_m_s + 1e-8
        assert abs(speed - previous_speed) <= settings().acceleration_m_s2 * .05 + 1e-8
        assert math.dist(mission.reference, mission.origin) < settings().max_tracking_error_m
        previous_reference, previous_speed = mission.reference, speed
    assert math.dist(mission.reference, mission.origin) == pytest.approx(.3, abs=.02)
    assert speed < .01


def test_execution_disabled_fails_before_any_transport_or_output_is_created(tmp_path):
    output = tmp_path / "never-created"
    with pytest.raises(ValueError, match="enabled"):
        operate(dict(execution_enabled=False, link=None), settings(), execute=True, output=output)
    assert not output.exists()
    result = subprocess.run([sys.executable, str(ROOT / "onboard/python/first_flight.py"), "run", "--execute",
                             "--config", str(ROOT / "configs/rk3576/first_flight.json")], capture_output=True, text=True)
    assert result.returncode == 2 and "execution_enabled" in result.stderr


def test_interrupt_during_poll_requests_land_once_and_supervises_result(link_factory, monkeypatch, tmp_path):
    import first_flight_mavlink as bridge

    link, peer = link_factory(execute=True)
    mission, _ = flying()
    now = time.monotonic()
    mission.started = mission.entered = mission.last_tick = now
    polls = []

    def poll():
        polls.append(1)
        if len(polls) == 1:
            raise KeyboardInterrupt

    def state():
        current = time.monotonic()
        if len(polls) == 1:
            return state_at(current, mode="OFFBOARD", armed=True)
        return state_at(current, mode="LAND", armed=False, landed=True)

    monkeypatch.setattr(link, "poll", poll)
    monkeypatch.setattr(link, "state", state)
    monkeypatch.setattr(bridge, "FlightLink", lambda *args, **kwargs: link)
    monkeypatch.setattr(bridge, "Mission", lambda config: mission)
    # This test resumes an already-airborne mocked mission. Wire admission is
    # independently exercised by test_first_flight_transport.py.
    monkeypatch.setattr(bridge, "validate_profile", lambda profile, config: profile)
    monkeypatch.setattr(link, "identity_status", lambda now: {"status": "PASS", "errors": []})
    result = operate(dict(execution_enabled=True, link={}, admission={"timeout_s": 1}), settings(),
                     execute=True, output=tmp_path / "run")
    assert not result["passed"] and result["phase"] == "FAILED"
    assert result["reason"] == "operator_interrupt"
    assert decode(peer.recvfrom(2048)[0]).command == mav.MAV_CMD_NAV_LAND
    with pytest.raises(socket.timeout):
        peer.recvfrom(2048)


def test_read_only_check_uses_real_socket_and_sends_zero_frames(link_factory):
    link, peer = link_factory()
    config = dict(execution_enabled=False, link=dict(bind=link.bind, peer=link.peer, system=1, component=1))
    result = operate(config, settings(), seconds=.01)
    assert not result["passed"] and "stale_position" in result["reason"]
    assert result["run_type"] == "receive_only_check" and result["sent"] == 0
    with pytest.raises(socket.timeout):
        peer.recvfrom(2048)


def test_duplicate_config_keys_and_existing_evidence_are_rejected(tmp_path):
    path = tmp_path / "duplicate.json"
    path.write_text('{"schema_version":1,"schema_version":1}')
    with pytest.raises(ValueError, match="Duplicate"):
        load_config(path)
    output = tmp_path / "evidence"
    output.mkdir()
    marker = output / "keep"
    marker.write_text("keep")
    with pytest.raises(FileExistsError):
        operate(dict(execution_enabled=True, link=None), settings(), execute=True, output=output)
    assert marker.read_text() == "keep"


def test_shell_rest_report_uses_fc_sample_age_and_explicit_boolean():
    from first_flight_mavlink import rest_observation

    report = (b"TOPIC: estimator_status_flags\n"
              b"    timestamp: 2000000 (0.200000 seconds ago)\n"
              b"    timestamp_sample: 1800000 (200000 us before timestamp)\n"
              b"    cs_vehicle_at_rest: True\n")
    assert rest_observation(report, 12.2, 12.3, 1.5, 10.) == pytest.approx(13.3)
    assert rest_observation(report, 12.2, 13.31, 1.5, 10.) is None
    assert rest_observation(report, 18., 18.01, 1.5, 10.) is None
    assert rest_observation(report.replace(b"True", b"False"), 12.2, 12.3, 1.5, 10.) is None
    assert rest_observation(report + report, 12.2, 12.3, 1.5, 10.) is None


def test_flow_transition_caps_target_until_fresh_range_and_both_flags():
    cfg = settings(flow_transition_enabled=True, height_m=.5, distance_m=0.)
    mission = Mission(cfg)
    mission.origin = mission.reference = (0., 0., -.04)
    mission.ground_z = 0.
    mission.goal = (0., 0., -.5)
    mission.phase = "TAKEOFF"
    mission.entered = mission.started = 0.
    mission.control_requested = mission.arm_requested = True
    state = state_at(1., mode="OFFBOARD", armed=True, distance_valid=True,
                     distance_m=.10, xy_valid=True, cs_opt_flow=True)
    state.receipts.update(distance=1., xy_valid=1., cs_opt_flow=1.)
    mission.navigate(state, 1., .05)
    assert not mission.flow_acquired and mission.goal[2] == -cfg.max_tracking_error_m / 2
    state.distance_m = .11
    state.receipts.pop("xy_valid")
    mission.navigate(state, 1., .05)
    assert not mission.flow_acquired
    state.receipts["xy_valid"] = 1.
    mission.navigate(state, 1., .05)
    assert mission.flow_acquired and mission.goal[2] == -.5
    state.cs_opt_flow = False
    assert [a["kind"] for a in mission.navigate(state, 1., .05)] == ["land"]
