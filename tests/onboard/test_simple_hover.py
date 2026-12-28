import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from onboard.python.simple_hover import Hover, M

CONFIG = Path(__file__).resolve().parents[2] / "configs/rk3576/simple_hover.json"


def flight(execute=True, enabled=True):
    cfg = json.loads(CONFIG.read_text())
    cfg["execution_enabled"] = enabled
    return Hover(Mock(), cfg, 0, execute)


def sample(f, t, mode="OFFBOARD", armed=True, **overrides):
    values = dict(mode=mode, armed=armed, pos_ned=(1, 2, 0), yaw=0,
                  up_m_s=0, dist_m=0.02, tilt_deg=0, batt_v=8, landed=False)
    values.update(overrides)
    f.samples.update({key: (value, t) for key, value in values.items()})
    f.tick(t)


def climb(f):
    sample(f, 0, "POSCTL", False)
    sample(f, 1.15, "POSCTL", False)
    sample(f, 1.2, armed=False)
    sample(f, 1.25)
    assert f.phase == "CLIMB_ATTITUDE"


def test_two_stage_hover_and_land():
    f = flight()
    climb(f)
    for t in (1.3, 1.55):
        sample(f, t, dist_m=0.16, cs_opt_flow=True, xy_valid=True)
    assert f.phase == "HOVER_POSITION"
    assert f.goal == (1, 2, 0)
    sample(f, 1.60)
    assert -0.001 < f.goal[2] < 0
    sample(f, 2, pos_ned=(1, 2, -0.5))
    sample(f, 11.95, pos_ned=(1, 2, -0.5))
    assert f.phase == "HOVER_POSITION"
    sample(f, 12, pos_ned=(1, 2, -0.5))
    assert f.phase == "LAND"
    sample(f, 14, "AUTO LAND", False, landed=True)
    assert f.phase == "DONE"


@pytest.mark.parametrize("t, overrides", [(7.3, {}), (1.4, {"batt_v": 6}),
                                          (1.4, {"tilt_deg": 30})])
def test_landing_limits(t, overrides):
    f = flight()
    climb(f)
    sample(f, t, **overrides)
    assert f.phase == "LAND"
    assert f.link.mav.command_long_send.call_args.args[2] == M.MAV_CMD_NAV_LAND


def test_takeover_stops_transmission():
    f = flight()
    climb(f)
    f.link.mav.reset_mock()
    sample(f, 1.4, "ALTCTL")
    assert f.phase == "TAKEOVER"
    assert not f.link.mav.mock_calls


@pytest.mark.parametrize("phase", ["WAIT_OFFBOARD", "ARM", "CLIMB_ATTITUDE"])
def test_heartbeat_batch_cannot_hide_loss_of_authority(phase):
    f = flight()
    sample(f, 0, "POSCTL", False)
    sample(f, 1.15, "POSCTL", False)
    if phase != "WAIT_OFFBOARD":
        sample(f, 1.2, armed=False)
    if phase == "CLIMB_ATTITUDE":
        sample(f, 1.25)
    assert f.phase == phase
    f.link.mav.reset_mock()
    base_mode = M.MAV_MODE_FLAG_SAFETY_ARMED if phase == "CLIMB_ATTITUDE" else 0
    msg = Mock(base_mode=base_mode, autopilot=M.MAV_AUTOPILOT_PX4)
    msg.get_srcSystem.return_value, msg.get_srcComponent.return_value = f.target
    msg.get_type.return_value = "HEARTBEAT"
    for mode in (6, 3, 6):
        msg.custom_mode = mode << 16
        f.receive(msg, 1.4)
    f.tick(1.4)
    assert f.phase == "TAKEOVER"
    assert not f.link.mav.mock_calls


def test_armed_to_disarmed_during_arm_wait_does_not_launch_on_later_heartbeat():
    f = flight()
    sample(f, 0, "POSCTL", False)
    sample(f, 1.15, "POSCTL", False)
    sample(f, 1.2, armed=False)
    assert f.phase == "ARM"
    f.link.mav.reset_mock()
    msg = Mock(autopilot=M.MAV_AUTOPILOT_PX4, custom_mode=6 << 16)
    msg.get_srcSystem.return_value, msg.get_srcComponent.return_value = f.target
    msg.get_type.return_value = "HEARTBEAT"
    for armed in (True, False, True):
        msg.base_mode = M.MAV_MODE_FLAG_SAFETY_ARMED if armed else 0
        f.receive(msg, 1.21)
    f.tick(1.21)
    assert f.phase == "ABORT" and not f.link.mav.mock_calls


def test_landing_needs_fresh_confirmation_from_both_sources():
    f = flight()
    climb(f)
    sample(f, 1.4, batt_v=6, landed=True)
    assert f.phase == "LAND"
    f.samples["armed"] = False, 1.6
    f.tick(1.6)
    assert f.phase == "LAND"
    f.samples["landed"] = True, 1.7
    f.tick(1.7)
    assert f.phase == "DONE" and not f.mission_completed


def test_ground_contact_alone_still_times_out_at_twenty_seconds():
    f = flight()
    f.change("LAND", 1.)
    sample(f, 1.)
    sample(f, 20.99, "AUTO LAND", landed=True)
    assert f.phase == "LAND"
    sample(f, 21., "AUTO LAND", landed=True)
    assert f.phase == "ABORT" and f.reason == "landing confirmation timeout"
    assert f.link.mav.command_long_send.call_count == 1
    assert not f.link.mav.set_position_target_local_ned_send.called


def test_position_duplicates_do_not_renew_age_and_reversal_invalidates():
    f = flight()
    msg = Mock(x=1., y=2., z=-.6, vz=0., time_boot_ms=1000)
    msg.get_srcSystem.return_value, msg.get_srcComponent.return_value = f.target
    msg.get_type.return_value = "LOCAL_POSITION_NED"
    f.receive(msg, 1.)
    f.receive(msg, 1.7)
    assert f.get("pos_ned", 1.7) == (1., 2., -.6)
    assert f.get("pos_ned", 1.8) is None
    msg.time_boot_ms = 999
    f.receive(msg, 1.9)
    assert f.get("pos_ned", 1.9) is None and f.positions.error


@pytest.mark.parametrize("execute, enabled", [(False, True), (True, False)])
def test_dry_run_stops_transmission(execute, enabled):
    f = flight(execute, enabled)
    sample(f, 0, "POSCTL", False)
    assert f.ready(f.snapshot(0))
    assert not f.link.mav.mock_calls


def test_px4_offboard_heartbeat_with_manual_input_flag():
    f = flight()
    message = Mock(base_mode=M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED | M.MAV_MODE_FLAG_MANUAL_INPUT_ENABLED,
                   custom_mode=6 << 16, autopilot=M.MAV_AUTOPILOT_PX4)
    message.get_srcSystem.return_value, message.get_srcComponent.return_value = f.target
    message.get_type.return_value = "HEARTBEAT"
    f.receive(message, 0)
    assert f.snapshot(0)["mode"] == "OFFBOARD"


def test_fast_climb_requests_land_before_handoff():
    f = flight()
    climb(f)
    sample(f, 1.4, dist_m=0.23, up_m_s=0.8, xy_valid=True, cs_opt_flow=True)
    assert f.phase == "LAND"
    assert f.reason == "climb height margin exhausted"


@pytest.mark.parametrize("distance, speed", [(0.10, 0.12), (0.29, 0.10), (0.30, 0), (0.32, -0.03)])
def test_climb_speed_tapers_near_thirty_cm_raw_distance(distance, speed):
    f = flight()
    climb(f)
    sample(f, 3.3, dist_m=distance, up_m_s=speed)
    assert f.phase == "CLIMB_ATTITUDE"
    assert f.thrust == pytest.approx(f.cfg["climb_thrust_init"])


@pytest.mark.parametrize("raw,expected", [(0.02, None), (0.03, None), (0.04, 0.06),
                                            (0.06, 0.08), (0.08, 0.10), (0.13, 0.15),
                                            (0.50, None)])
def test_measured_range_calibration(raw, expected):
    f = flight()
    f.samples["dist_m"] = raw, 0
    row = f.snapshot(0)
    assert row["dist_m"] == raw
    assert row["range_at_floor"] == (raw <= 0.02)
    assert row["calibrated_distance_m"] == expected


def test_floor_reading_cannot_trigger_handoff():
    f = flight()
    f.cfg["transition_distance_m"] = 0.02
    climb(f)
    for t in (1.4, 1.7):
        sample(f, t, dist_m=0.02, xy_valid=True, cs_opt_flow=True)
    assert f.phase == "CLIMB_ATTITUDE"


def test_floor_lift_ramps_and_transfers_once():
    f = flight()
    climb(f)
    for i in range(1, 42):
        sample(f, 1.25 + i * 0.05)
    previous = f.thrust
    assert 0.56 < previous < 0.58
    sample(f, 3.35, dist_m=0.04, up_m_s=0.05)
    assert f.floor_lift
    sample(f, 3.40, dist_m=0.05, up_m_s=0.06)
    assert not f.floor_lift
    assert f.thrust == pytest.approx(previous)
    sample(f, 3.45)
    assert not f.floor_lift


def test_velocity_spike_pauses_and_range_confirms_transfer():
    f = flight()
    climb(f)
    sample(f, 1.30, up_m_s=0.236)
    assert f.floor_lift and f.thrust == 0.5
    sample(f, 1.35, dist_m=0.03)
    assert f.floor_lift and f.thrust > 0.5
    sample(f, 1.40, dist_m=0.04)
    f.tick(1.45)
    assert f.floor_lift
    sample(f, 1.50, dist_m=0.04)
    assert not f.floor_lift


@pytest.mark.parametrize("distance,speed", [(0.40, 0.0), (0.38, 0.06)])
def test_pre_handoff_ceiling_precedes_position_transfer(distance, speed):
    f = flight()
    climb(f)
    sample(f, 1.4, dist_m=0.30, xy_valid=True, cs_opt_flow=True)
    sample(f, 1.65, dist_m=distance, up_m_s=speed, xy_valid=True, cs_opt_flow=True)
    assert f.phase == "LAND"
    assert f.reason == "climb height margin exhausted"


def test_position_takeoff_pins_preflight_xy_and_yields_on_mode_loss():
    f = flight()
    f.cfg["position_takeoff"] = True
    sample(f, 0, "POSCTL", False, xy_reset_counter=0)
    sample(f, 1.15, "POSCTL", False)
    sample(f, 1.2, armed=False)
    sample(f, 1.25, pos_ned=(1.3, 2.2, 0))
    sample(f, 1.30)
    assert f.goal[:2] == (1, 2)
    assert -0.001 < f.goal[2] < 0
    assert not f.link.mav.set_attitude_target_send.called
    sample(f, 1.35, "ALTCTL")
    assert f.phase == "TAKEOVER"


@pytest.mark.parametrize("early", [True, False])
def test_launch_ramp_transfers_smoothly(early):
    f = flight()
    f.cfg.update(launch_thrust_start=0.20, climb_thrust_max=0.65)
    climb(f)
    assert f.thrust == pytest.approx(0.20)
    sample(f, 2.75)
    assert f.thrust == pytest.approx(0.425)
    if early:
        sample(f, 2.8, dist_m=0.10)
        assert f.thrust == pytest.approx(0.425)
    else:
        sample(f, 4.25)
        assert f.thrust == pytest.approx(0.65)
    assert not f.floor_lift


@pytest.mark.parametrize("early", [True, False])
def test_deployed_ramp_profile(early):
    f = flight()
    f.cfg.update(json.loads(CONFIG.with_name("ramp_hover.json").read_text()))
    f.cfg.update(continuous_climb=False, climb_thrust_max=0.70)
    climb(f)
    assert f.thrust == pytest.approx(.35)
    sample(f, 3.25)
    assert f.thrust == pytest.approx(.525)
    sample(f, 3.30 if early else 5.25, dist_m=.10 if early else .02)
    assert not f.floor_lift
    assert f.thrust == pytest.approx(.525 if early else .70)
    sample(f, 5.4, dist_m=.49)
    assert f.phase == "CLIMB_ATTITUDE"
    sample(f, 5.5, dist_m=.50)
    assert f.phase == "LAND"
    assert f.cfg["target_height_m"] == .65

def test_continuous_climb_above_ten_cm_and_braking():
    f = flight()
    f.cfg.update(json.loads(CONFIG.with_name("ramp_hover.json").read_text()))
    climb(f)
    for i in range(1, 90):
        sample(f, 1.25 + i * .05, dist_m=.14, up_m_s=0)
    assert f.thrust == pytest.approx(.65)
    sample(f, 5.75, dist_m=.20, up_m_s=.30)
    assert f.thrust < .65
    sample(f, 5.80, dist_m=.20, xy_valid=True, cs_opt_flow=True)
    sample(f, 6.05, dist_m=.20, xy_valid=True, cs_opt_flow=True)
    assert f.phase == "HOVER_POSITION"


def test_ground_flow_takeoff_requires_advancing_fusion_and_holds_on_dropout():
    f = flight()
    f.cfg.update(position_takeoff=True, target_height_m=0.60)
    f.ground_flow = True
    f.last_fuse = 1_000_000
    good = dict(cs_opt_flow=True, xy_valid=True, landed=True, xy_reset_counter=0)
    admitted = dict(good, local_position_invalid=False, offboard_control_signal_lost=False)
    sample(f, 0, "POSCTL", False, **good)
    assert f.phase == "PREFLIGHT"
    f.fuse_advanced_at = 0.1
    sample(f, .1, "POSCTL", False, **good)
    sample(f, 1.25, "POSCTL", False, **good)
    f.fuse_advanced_at = 1.3
    sample(f, 1.3, armed=False, **good)
    assert f.phase == "WAIT_OFFBOARD"
    sample(f, 1.35, armed=False, **admitted)
    sample(f, 1.40, **good)
    assert f.phase == "ARM"
    sample(f, 1.45, **admitted)
    assert f.phase == "HOVER_POSITION"
    assert not f.link.mav.set_attitude_target_send.called
    sample(f, 1.46, pos_ned=(1, 2, -.60), dist_m=.62, **good)
    assert f.recipe_runtime.hold.since == 1.46
    target = f.goal
    sample(f, 1.5, cs_opt_flow=False, xy_valid=True)
    assert f.phase == "HOVER_POSITION"
    assert f.goal[:2] == target[:2] and f.goal[2] < target[2]
    assert f.recipe_runtime.hold.since is None
    sample(f, 1.6, xy_valid=False)
    assert f.phase == "LAND"


@pytest.mark.parametrize("active, last_fuse, observed, expected", [
    (True, 3_100_000, 3.0, True),
    (False, 3_100_000, 3.0, False),
    (True, 3_100_000, 0.9, False),
    (True, 900_000, 3.0, False),
])
def test_ground_flow_poll_gap_requires_newer_recent_fusion(active, last_fuse, observed, expected):
    f = flight()
    f.ground_flow = True
    f.samples["cs_opt_flow"] = active, 0
    f.flag_timestamp_us["cs_opt_flow"] = 1_000_000
    f.last_fuse = last_fuse
    f.fuse_advanced_at = observed
    row = f.snapshot(3)
    assert row["cs_opt_flow"] is None
    assert not row["flow_recent"]
    assert row["flow_healthy_in_flight"] is expected


def test_ground_flow_builds_initial_reference_faster():
    f = flight()
    f.ground_flow = True
    f.home_reset_counter = 0
    f.phase = "HOVER_POSITION"
    f.entered = 1
    f.reference_at = 1
    f.goal = (1, 2, 0)
    f.ground_z, f.ground_distance, f.final_z = 0, .02, -.60
    f.yaw = 0
    for i in range(1, 21):
        now = 1 + i * .05
        f.fuse_advanced_at = now
        sample(f, now, cs_opt_flow=True, xy_valid=True, xy_reset_counter=0)
    assert f.phase == "HOVER_POSITION"
    assert f.goal[2] == pytest.approx(-.105)
    f.goal = (1, 2, -.21)
    sample(f, 2.05, cs_opt_flow=False, xy_valid=True, xy_reset_counter=0)
    assert f.goal[2] == pytest.approx(-.216)


def test_ground_flow_launch_velocity_feedforward_ramps_and_tapers():
    f = flight()
    f.cfg["launch_velocity_feedforward"] = True
    f.ground_flow = True
    f.home_reset_counter = 0
    f.phase = "HOVER_POSITION"
    f.entered = f.reference_at = 1
    f.goal = (1, 2, 0)
    f.ground_z, f.ground_distance, f.final_z = 0, .02, -.60
    f.yaw = 0
    for now, height, speed in [(1, 0, .20), (1.5, .05, .40), (2, .10, .60),
                               (2.05, .55, .10), (2.10, .60, 0)]:
        f.fuse_advanced_at = now
        sample(f, now, pos_ned=(1, 2, -height), dist_m=.02 + height,
               cs_opt_flow=True, xy_valid=True, xy_reset_counter=0)
        args = f.link.mav.set_position_target_local_ned_send.call_args.args
        assert args[4] == (0x9D8 if speed else 0x9F8)
        assert args[10] == pytest.approx(-speed)


def test_feedforward_slews_across_short_flow_dropout():
    f = flight()
    f.cfg.update(launch_velocity_feedforward=True, target_height_m=.60)
    f.ground_flow = f.hover_height_reached = True
    f.home_reset_counter = 0
    f.phase = "HOVER_POSITION"
    f.entered, f.reference_at = 0, 1
    f.goal = (1, 2, -.45)
    f.ground_z, f.ground_distance, f.final_z, f.yaw = 0, .02, -.60, 0
    f.last_feedforward = .30
    for now, healthy, expected in [(1.05, False, .30), (1.10, False, .30), (1.15, True, .30)]:
        f.fuse_advanced_at = now
        sample(f, now, pos_ned=(1, 2, -.45), dist_m=.47, cs_opt_flow=healthy, xy_valid=True, xy_reset_counter=0)
        assert f.link.mav.set_position_target_local_ned_send.call_args.args[10] == pytest.approx(-expected)
        assert f.goal[2] == pytest.approx(-.45 - .12 * (now - 1))
    for now in (1.20, 3.71):
        sample(f, now, pos_ned=(1, 2, -.45), dist_m=.47, cs_opt_flow=False, xy_valid=True, xy_reset_counter=0)
    assert f.phase == "LAND"
    assert f.reason == "optical flow loss"


def test_forward_leg_along_launch_heading_waits_for_arrival():
    import math
    f = flight()
    f.cfg.update(json.loads(CONFIG.with_name("forward_hover.json").read_text()))
    f.ground_flow = True
    f.home_reset_counter = 0
    f.phase = "HOVER_POSITION"
    f.entered = f.reference_at = f.ground_z = 0
    f.ground_distance, f.final_z, f.yaw = .02, -.60, math.pi / 2
    f.goal = (1, 2, -.60)
    for i in range(1, 541):
        now = i / 20
        y = 2 if now < 21 else 3.2
        f.fuse_advanced_at = now
        sample(f, now, pos_ned=(1,y,-.60), dist_m=.62, cs_opt_flow=True, xy_valid=True, xy_reset_counter=0)
        if now <= 3:
            assert f.goal == (1, 2, -.60)
        if 19 <= now < 24:
            assert f.goal == pytest.approx((1, 3.2, -.60))
            assert f.phase == "HOVER_POSITION"
        if f.phase == "LAND":
            break
    assert now == 24


def test_status_missing_stale_and_ground_admission():
    f = flight(execute=False)
    f.ground_flow = True
    assert "未知" in f.status_line(f.snapshot(0), 0)
    sample(f, 1, armed=False, landed=True, cs_opt_flow=True, xy_valid=True, xy_reset_counter=0)
    row = f.snapshot(1)
    assert f.ready(row)
    assert f.blockers(row, 1) == ["近期光流融合"]
    f.fuse_advanced_at = 1
    assert not f.blockers(f.snapshot(1), 1)
    assert "過期" in f.status_line(f.snapshot(4), 4)
    assert not f.link.mav.mock_calls


def land_ack(f, now, result, **fields):
    f.receive(SimpleNamespace(get_srcSystem=lambda: f.target[0], get_srcComponent=lambda: f.target[1],
                              get_type=lambda: "COMMAND_ACK", command=M.MAV_CMD_NAV_LAND,
                              result=result, **fields), now)


@pytest.mark.parametrize("case", ["denied", "absent", "in_progress", "wrong_target", "takeover", "accepted"])
def test_landed_does_not_prove_automatic_completion(case):
    f = flight()
    f.recipe_runtime = SimpleNamespace(terminal=SimpleNamespace(success=True), phase="LAND", turns=False)
    land_ack(f, .9, M.MAV_RESULT_ACCEPTED)
    f.change("LAND", 1.)
    sample(f, 1.)
    if case == "denied":
        land_ack(f, 1.01, M.MAV_RESULT_DENIED)
    if case == "wrong_target":
        land_ack(f, 1.01, M.MAV_RESULT_ACCEPTED, target_system=99)
    if case == "in_progress":
        land_ack(f, 1.01, M.MAV_RESULT_IN_PROGRESS)
    if case in ("accepted", "takeover", "denied"):
        land_ack(f, 1.02, M.MAV_RESULT_ACCEPTED)
    sample(f, 1.1, "POSCTL" if case == "takeover" else "AUTO LAND")
    sample(f, 1.2, "POSCTL", False, landed=True)
    assert f.phase == "DONE"
    assert f.mission_completed is (case == "accepted")
    assert f.link.mav.command_long_send.call_count == 1
    if case != "accepted":
        assert f.reason


@pytest.mark.parametrize("action", ["check", "run", "status"])
@pytest.mark.parametrize("available", [True, False])
def test_cli_separates_passive_telemetry_and_admission(action, available, tmp_path, monkeypatch, capsys):
    import sys
    from onboard.python import simple_hover as h

    clock = [0.]
    link = Mock()
    link.recv_match.return_value = None
    monkeypatch.setattr(h.mavutil, "mavlink_connection", lambda *a, **kw: link)
    monkeypatch.setattr(h, "time", SimpleNamespace(monotonic=lambda: clock[0],
                       sleep=lambda dt: clock.__setitem__(0, clock[0]+dt)))
    args = ["simple_hover", action, "--config", str(CONFIG.with_name("roundtrip.json"))]
    args += ["--output", str(tmp_path)] if action == "run" else ["--seconds", ".1"]
    monkeypatch.setattr(sys, "argv", args)
    tick = Hover.tick

    def receive_tick(self, now):
        if available:
            for key, value in dict(mode="POSCTL", armed=False, tilt_deg=0., dist_m=.02,
                                   pos_ned=(0,0,0), batt_v=8., landed=True).items():
                self.samples[key] = value, now
        tick(self, now)

    monkeypatch.setattr(Hover, "tick", receive_tick)
    rc = h.main()
    output = capsys.readouterr().out
    if action == "status":
        assert rc == 1 and "等待" in output
        return
    assert not link.mav.mock_calls
    assert rc == (0 if available else 1)
    result = json.loads(output if action == "check" else (tmp_path / "summary.json").read_text())
    assert result["telemetry_ready"] is available
    assert result["preflight"] is None and result["preflight_status"] == "NOT_EVALUATED"
    assert "近期光流融合" in result["preflight_blockers"]
    assert result["reason"] and not result["mission_completed"]


def test_split_xy_reply_does_not_refresh_or_discard_previous_pair():
    f = flight()
    f.ground_flow = True
    f.query_at, f.query_index = 1., 2
    f.samples.update(xy_reset_counter=(4, 0.), xy_valid=(True, 0.))

    def fragment(data):
        f.receive(SimpleNamespace(get_type=lambda: "SERIAL_CONTROL", get_srcComponent=lambda: f.target[1],
                  get_srcSystem=lambda: f.target[0], device=M.SERIAL_CONTROL_DEV_SHELL,
                  flags=M.SERIAL_CONTROL_FLAG_REPLY, count=len(data), data=data), 1.1)

    fragment(b"TOPIC: vehicle_local_position\n timestamp: 1000000 (0.01 seconds ago)\n xy_valid: True\n")
    assert f.frame_counter(1.1) == 4 and f.frame_counter(2.6) is None
    assert f.samples["xy_valid"] == (True, 0.)
    fragment(b" xy_reset_counter: 5\n")
    assert f.frame_counter(2.6) == 5
    assert f.samples["xy_valid"][1] == f.samples["xy_reset_counter"][1]


@pytest.mark.parametrize("armed", [False, True])
def test_frame_reset_during_arm_never_starts_route(armed):
    f = flight()
    f.ground_flow = True
    f.home_reset_counter = 1
    f.phase = "ARM"
    sample(f, .2, armed=armed, xy_reset_counter=2)
    assert f.phase == ("LAND" if armed else "ABORT")
    assert f.land_sent is armed
    assert not f.link.mav.set_position_target_local_ned_send.called


def test_legacy_passive_check_uses_same_admission_and_tilt_limit():
    from onboard.python.hover_check import observe

    def packet(kind, **fields):
        return SimpleNamespace(get_srcSystem=lambda: 1, get_srcComponent=lambda: 1,
                               get_type=lambda: kind, **fields)

    link = Mock()
    link.recv_match.side_effect = [
        packet("HEARTBEAT", custom_mode=6 << 16, base_mode=0, autopilot=M.MAV_AUTOPILOT_PX4),
        packet("ATTITUDE", roll=1., pitch=0., yaw=0.),
        packet("SYS_STATUS", voltage_battery=8000),
        packet("DISTANCE_SENSOR", orientation=25, min_distance=2, current_distance=3, max_distance=600),
        packet("LOCAL_POSITION_NED", time_boot_ms=10, x=0., y=0., z=0., vz=0.),
        None,
    ]
    result = observe(link, 1, json.loads(CONFIG.with_name("roundtrip.json").read_text()))
    assert result["heartbeat_fresh"] and not result["telemetry_ready"]
    assert result["preflight"] is None and "傾角" in result["preflight_blockers"]
    assert not link.mav.mock_calls


def test_status_checks_full_admission_and_execution_remembers_when_it_passed():
    f = flight(execute=False)
    f.ground_flow = True
    f.fuse_advanced_at = .5
    sample(f, .5, armed=False, xy_reset_counter=1, cs_opt_flow=True, xy_valid=True, landed=True)
    assert f.summary(.5)["preflight"] is None
    assert f.summary(.5, status=True)["preflight"] is True
    assert f.summary(4., status=True)["preflight"] is False
    f.execute = True
    f.tick(.5)
    assert f.phase == "PRIME_OFFBOARD"
    result = f.summary(4.)
    assert result["preflight"] and result["admitted_at_s"] == .5
    assert not result["telemetry_ready"]


def test_disabled_execution_cannot_return_a_successful_passive_exit(monkeypatch, tmp_path):
    import sys
    from onboard.python import simple_hover as h
    link = Mock()
    monkeypatch.setattr(h.mavutil, "mavlink_connection", link)
    monkeypatch.setattr(sys, "argv", ["simple_hover", "run", "--execute", "--config",
                                     str(CONFIG.with_name("roundtrip.json")), "--output", str(tmp_path)])
    with pytest.raises(SystemExit) as exc:
        h.main()
    assert exc.value.code == 2
    link.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_four_topic_polling_keeps_fresh_fusion_without_extending_ttl():
    """A complete shell reply must not occupy its full missing-reply timeout."""
    f = Hover(Mock(), json.loads(CONFIG.with_name("roundtrip.json").read_text()), 0, False)
    last = None
    checks = []
    for tick in range(280):
        now = tick * .052
        f.query(now)
        if f.query_index != last:
            last = f.query_index
            field = tuple(f.topics)[(last-1) % len(f.topics)]
            stamp = 50_000_000 + int(now * 1e6)
            value = str(stamp - 220_000) if field == "time_last_fuse" else (
                "False" if field == "local_position_invalid" else "True")
            body = (f"TOPIC: {f.topics[field]}\n timestamp: {stamp} (0.01 seconds ago)\n"
                    f" {field}: {value}\n xy_reset_counter: 2\n offboard_control_signal_lost: False\n").encode()
            for i in range(0, len(body), 70):
                data = body[i:i+70]
                f.receive(SimpleNamespace(get_type=lambda: "SERIAL_CONTROL", get_srcSystem=lambda: f.target[0],
                          get_srcComponent=lambda: f.target[1], device=M.SERIAL_CONTROL_DEV_SHELL,
                          flags=M.SERIAL_CONTROL_FLAG_REPLY, count=len(data), data=data), now + .04)
        if now > 5:
            checks.append(f.snapshot(now)["flow_healthy_in_flight"])
    assert all(checks)
    assert not f.snapshot(f.fuse_advanced_at + 2.001)["flow_healthy_in_flight"]
    f.query(now + .6)
    index = f.query_index
    f.query(now + .9)
    assert f.query_index == index  # no overlapping requests while a reply is missing


def test_old_or_incomplete_topic_cannot_renew_a_fusion():
    f = Hover(Mock(), json.loads(CONFIG.with_name("roundtrip.json").read_text()), 0, False)
    def packet(now, stamp, fuse):
        f.query_index, f.query_at, f.buffer, f.reply_complete = 3, now, b"", False
        f._topic_reply((f"TOPIC: estimator_aid_src_optical_flow\n timestamp: {stamp} (0.01 seconds ago)\n"
                        f" time_last_fuse: {fuse}\n").encode())

    packet(1., 1_000_000, 900_000)
    packet(2., 2_000_000, 1_900_000)
    assert f.fuse_advanced_at == pytest.approx(1.89)
    packet(3., 2_000_000, 1_900_000)
    packet(4., 1_000_000, 900_000)
    packet(4.5, 4_500_000, 1_900_000)
    assert f.fuse_advanced_at == pytest.approx(1.89)
    packet(5., 5_000_000, 7_000_000)
    assert f.fuse_advanced_at is None and f.last_fuse == 7_000_000 and f.fuse_peak == 1_900_000
    packet(6., 6_000_000, 1_000_000)
    assert f.fuse_advanced_at is None and f.last_fuse == 1_000_000 and f.fuse_peak == 1_900_000
    packet(6.5, 6_500_000, 1_900_000)
    assert f.fuse_advanced_at is None
    packet(7., 7_000_000, 6_800_000)
    assert f.fuse_advanced_at == pytest.approx(6.79)
    packet(8., 8_000_000, True)
    assert f.fuse_advanced_at == pytest.approx(6.79) and not f.reply_complete


def test_payloads_stay_in_their_own_listener_reply():
    from onboard.python.mission_mavlink import topic_fields

    reply = b"TOPIC: vehicle_local_position\r\n timestamp: 90000 (0.001 seconds ago)\r\n xy_valid: True\r\n"
    assert topic_fields(reply + b" xy_reset_counter: 8", "vehicle_local_position")[2] == {"xy_valid": True}
    assert topic_fields(reply + b"TOPIC: other\n xy_reset_counter: 3\n", "vehicle_local_position")[2] == {"xy_valid": True}
    assert not topic_fields(reply.replace(b"0.001", b"1.2.3"), "vehicle_local_position")
