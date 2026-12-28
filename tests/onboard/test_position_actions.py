"""Exercise user-authored routes at the decision, transport and replay boundaries."""
from copy import deepcopy
import json
import math
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from onboard.python import actions as a
from onboard.python.mission_replay import replay_trace
from onboard.python.mission_steps import MissionSteps, Observation, validate
from onboard.python.simple_hover import Hover, M
from tests.onboard.test_simple_hover import sample, land_ack

PROFILE = Path(__file__).resolve().parents[2] / "configs/rk3576/waypoints.json"


def mission(*actions, yaw=0.):
    cfg = dict(recipe="custom", mission_timeout_s=30,
               actions=a.sequence(a.Takeoff(.6), *actions, a.Land()))
    route = MissionSteps(cfg, (3., -2., -7.), yaw, 0.)
    route.step(0., route.goal)
    return route


def test_heading_relative_and_fixed_waypoints_do_not_integrate_observer_error():
    r = mission(a.MoveRelative(-.1, .1, 1), *a.waypoints([(1, -.8), (0, 0)], 2), yaw=math.pi/2)
    previous = r.goal
    goals = {}
    for i in range(1, 100):
        phase = r.phase
        # Deliberately follow with a bias. It must never shift the next waypoint.
        result = r.step(.05*i, (r.goal[0] + .05, *r.goal[1:]))
        assert math.dist(previous, result.goal) <= .05*(1 if "RELATIVE" in phase else 2) + 1e-9
        previous = result.goal
        if phase != r.phase:
            goals[phase] = r.goal
        if result.land:
            break
    assert result.success and len(goals) == 3
    assert goals["MOVE_RELATIVE_1"] == pytest.approx((2.9, -2.1, -7.6))
    assert goals["MOVE_TO_2"] == pytest.approx((4., -2.8, -7.6))
    assert goals["MOVE_TO_3"] == pytest.approx((3., -2., -7.6))


@pytest.mark.parametrize("sign", [-1, 1])
def test_turn_requires_measured_completion_and_wraps_at_pi(sign):
    r = mission(a.RotateYaw(sign * 30, 60), a.MoveForward(.4, .4), yaw=math.radians(sign * 170))
    initial = r.heading
    for i in range(1, 12):
        assert r.step(i/10, r.goal, measured_yaw=initial, advance=i != 2).phase == "ROTATE_YAW_1"
        if i == 2:
            assert math.degrees(r.heading) == pytest.approx(sign * 176)
    assert math.degrees(r.heading) == pytest.approx(-sign * 160)
    assert r.step(1.2, r.goal, measured_yaw=r.heading).phase == "FORWARD_2"
    assert r.destination == pytest.approx((3+.4*math.cos(r.heading), -2+.4*math.sin(r.heading), -7.6))
    lost = mission(a.RotateYaw(sign * 90, 60))
    decision = lost.step(.1, lost.goal)
    assert decision.land and not decision.success and "heading" in decision.reason


def test_one_frame_cannot_complete_two_consecutive_waits():
    r = mission(a.WaitUntil("green", 1.), a.WaitUntil("green", 1.))
    frame = Observation("green", .1, 0)
    assert r.step(.1, r.goal, visual=frame).phase == "WAIT_UNTIL_2"
    assert not r.step(.15, r.goal, visual=frame).land
    assert r.step(.2, r.goal, visual=Observation("green", .19, 0)).success


def test_wait_needs_new_matching_local_observation_and_has_a_wall_time_limit():
    r = mission(a.Hold(.5), a.WaitUntil("green", 2))
    assert r.step(.5, r.goal).phase == "WAIT_UNTIL_2"
    for i, observation in enumerate([Observation("green", .49, 0), Observation("green", .9, 0),
                                     Observation("red", .8, 0), Observation("green", .8, 0, "camera"),
                                     Observation("green", .55, 0)]):
        assert not r.step(.6+i/10, r.goal, visual=observation).land
    assert r.step(1.1, r.goal, visual=Observation("green", 1., 0)).success
    r = mission(a.WaitUntil("green", 1.))
    assert validate(r.cfg).needs_observation
    stop = r.step(1., r.goal, advance=False)
    assert stop.land and not stop.success and stop.reason == "observation timeout"
    assert r.step(1.1, r.goal, visual=Observation("green", 1., 0)) is stop


@pytest.mark.parametrize("bad", [
    a.MoveRelative(0, 0, 1), a.MoveRelative(False, 1, 1), a.MoveTo(math.nan, 0, 1),
    a.MoveTo(0, 1, -1), a.ChangeAltitude(0, .2), a.ChangeAltitude(False, .2),
    a.RotateYaw(0, 20), a.RotateYaw(-181, 30), a.RotateYaw(180, 0),
    a.WaitUntil(" ", 2), a.WaitUntil(1, 1), a.WaitUntil("green", math.inf),
])
def test_invalid_parameters_rejected_before_start(bad):
    with pytest.raises(ValueError):
        mission(bad)


def test_vertical_and_heading_commands_reach_the_wire_and_replay(tmp_path):
    cfg = dict(json.loads(PROFILE.read_text()), execution_enabled=True)
    flight = Hover(MagicMock(), cfg, 0., True)
    pos, yaw = (3., 4., -2.), 0.
    rows = []
    for i in range(1400):
        now = i * .05
        flight.positions.accept(i*50, pos)
        flight.fuse_advanced_at = now
        mode = "POSCTL" if flight.phase in ("PREFLIGHT", "PRIME_OFFBOARD") else "OFFBOARD"
        armed = flight.phase in ("ARM", "HOVER_POSITION")
        if flight.phase == "LAND":
            land_ack(flight, now, M.MAV_RESULT_ACCEPTED)
        flight.last_output = None
        sample(flight, now, mode=mode, armed=armed, landed=not armed, pos_ned=pos,
               dist_m=.02 - 2. - pos[2], yaw=yaw, local_position_invalid=False,
               cs_opt_flow=True, xy_valid=True, xy_reset_counter=3, offboard_control_signal_lost=False)
        rows.append(flight.snapshot(now))
        if flight.phase == "DONE":
            break
        if flight.phase == "HOVER_POSITION":
            packet = flight.link.mav.set_position_target_local_ned_send.call_args.args
            assert packet[3] == M.MAV_FRAME_LOCAL_NED
            assert packet[5:8] == flight.goal == rows[-1]["target_ned"]
            assert packet[-2] == rows[-1]["target_yaw"] == flight.last_output["target_yaw"]
            if flight.recipe_runtime.altitude_changed:
                assert packet[4] == 0x9F8 and packet[10] == 0.
                assert abs(packet[7]-pos[2]) <= .25*.05 + 1e-9
            yaw, pos = packet[-2], packet[5:8]
    assert flight.mission_completed
    assert max(row.get("target_yaw", 0) for row in rows) == pytest.approx(math.pi/2)
    remote = next(r for r in rows if r["subphase"] == "HOLD_6")
    assert remote["target_ned"] == pytest.approx((3.8, 4.5, -2.9))
    assert pos == pytest.approx((3., 4., -2.6))
    assert replay_trace(cfg, rows, tmp_path/"pass")["passed"]
    for key in ("measured_yaw", "target_yaw"):
        damaged = deepcopy(rows)
        next(r for r in damaged if r["subphase"] == "ROTATE_YAW_4")[key] = .9
        with pytest.raises(ValueError, match="heading"):
            replay_trace(cfg, damaged, tmp_path/key)
