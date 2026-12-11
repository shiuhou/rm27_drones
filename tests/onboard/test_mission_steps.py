import json
import math
from pathlib import Path
import pytest
from onboard.python.mission_steps import MissionSteps, Observation
from onboard.python.mission_replay import replay

ROOT = Path(__file__).resolve().parents[2]


def config(recipe):
    c = json.loads((ROOT / "configs/rk3576/roundtrip.json").read_text())
    c["recipe"] = recipe
    c["target"] = dict(id="green_1", position_ned_m=[2.2, 0, -.6],
                       front_normal_ned=[-1, 0, 0], stand_off_m=1.)
    return c


@pytest.mark.parametrize("recipe", ["hover", "forward", "roundtrip", "green_standoff"])
def test_closed_kinematic_decisions_replay_identically(recipe, tmp_path):
    c = config(recipe)
    runtime = MissionSteps(c, (0, 0, 0), 0, 0)
    pos = (0, 0, -.6)
    rows = []
    for i in range(1800):
        now = i * .05
        visual = Observation("green_1", now, math.atan2(-pos[1], 2.2-pos[0]))
        rows.append(dict(t=now, home_ned=[0, 0, 0], pos_ned=pos, yaw=0,
                         reset_counter=0, position_valid=True, mode="OFFBOARD", armed=True,
                         visual=vars(visual)))
        decision = runtime.step(now, pos, visual=visual)
        if decision.land:
            break
        pos = tuple(a + .25*(b-a) for a,b in zip(pos, decision.goal))
    assert decision.phase == "LAND"
    if recipe in ("roundtrip", "green_standoff"):
        assert math.dist(pos[:2], (0, 0)) < .15
    results = [replay(c, rows, tmp_path / f"run{i}") for i in range(2)]
    assert all(r["passed"] for r in results)
    assert (tmp_path/"run0/trace.jsonl").read_bytes() == (tmp_path/"run1/trace.jsonl").read_bytes()


def test_frame_reset_invalidates_home():
    r = MissionSteps(config("roundtrip"), (0, 0, 0), 0, 0)
    assert r.step(.1, (0, 0, -.6), reset_counter=1).land


def test_visual_wrong_id_timeout_and_no_blind_movement():
    r = MissionSteps(config("green_standoff"), (0, 0, 0), 0, 0)
    r.change("ACQUIRE", 0)
    initial = r.goal
    for i in range(201):
        now = i * .05
        d = r.step(now, initial, visual=Observation("other", now, 0))
        if now < 10:
            assert d.goal == initial
    assert d.phase in ("MOVE_HOME", "HOLD_RETURN")


def test_takeover_and_incomplete_old_input(tmp_path):
    c = config("roundtrip")
    with pytest.raises(ValueError, match="cannot reconstruct"):
        replay(c, [dict(t=0)], tmp_path/"old")
    row = dict(t=0, pos_ned=[0,0,-.6], home_ned=[0,0,0], yaw=0,
               position_valid=True, reset_counter=0, mode="POSCTL", armed=True)
    result = replay(c, [row], tmp_path/"takeover")
    assert result["last_phase"] == "TAKEOVER"
    assert not result["passed"]


def test_dropout_freezes_translation_and_restarts_hold():
    r = MissionSteps(config("roundtrip"), (0,0,0), 0, 0)
    r.change("MOVE_OUT", 0)
    first = r.step(.1, r.goal)
    paused = r.step(.2, r.goal, advance=False)
    assert paused.goal == first.goal
    assert paused.reason == "waiting for flight state"


def test_observation_future_and_stale_are_rejected():
    for stamp in (-1, 2):
        r = MissionSteps(config("green_standoff"), (0,0,0), 0, 0)
        r.change("ACQUIRE",0)
        d = r.step(1, r.goal, visual=Observation("green_1", stamp, 0))
        assert d.phase == "ACQUIRE"


@pytest.mark.parametrize("yaw", [0, math.pi/2, math.pi, -math.pi/2])
def test_destination_uses_initial_heading(yaw):
    r = MissionSteps(config("roundtrip"), (2,3,0), yaw, 0)
    assert r.destination == pytest.approx((2+1.2*math.cos(yaw), 3+1.2*math.sin(yaw), -.6))


def test_live_lifecycle_uses_recipe_and_handles_frame_reset():
    from tests.onboard.test_simple_hover import flight, sample
    f = flight()
    f.cfg.update(config("roundtrip"))
    f.ground_flow = True
    f.phase = "HOVER_POSITION"
    f.entered = f.reference_at = 0
    f.ground_z, f.ground_distance, f.final_z, f.yaw = 0, .02, -.6, 0
    f.goal = (0,0,-.6)
    f.home_reset_counter = 2
    f.fuse_advanced_at = .1
    sample(f,.1,pos_ned=(0,0,-.6),dist_m=.62,xy_valid=True,cs_opt_flow=True,xy_reset_counter=2)
    assert f.recipe_runtime.phase == "HOLD_HOME"
    f.fuse_advanced_at = .2
    sample(f,.2,pos_ned=(0,0,-.6),dist_m=.62,xy_valid=True,cs_opt_flow=True,xy_reset_counter=3)
    assert f.phase == "LAND"
    assert f.land_sent


@pytest.mark.parametrize("recipe", ["hover", "forward", "roundtrip", "green_standoff"])
def test_all_recipes_through_real_mavlink_lifecycle(recipe):
    """Kinematic input through Hover.tick, including common LAND/disarm handling."""
    from tests.onboard.test_simple_hover import flight, sample
    from onboard.python.simple_hover import M
    f = flight()
    f.cfg.update(config(recipe))
    f.ground_flow = True
    pos = (0., 0., 0.)
    phases = set()
    for i in range(1600):
        now = i * .05
        mode = "POSCTL" if f.phase in ("PREFLIGHT", "PRIME_OFFBOARD") else "OFFBOARD"
        armed = f.phase in ("ARM", "HOVER_POSITION")
        f.fuse_advanced_at = now
        f.visual_observation = Observation("green_1", now, math.atan2(-pos[1], 2.2-pos[0]))
        sample(f, now, mode=mode, armed=armed, pos_ned=pos, dist_m=.02-pos[2],
               cs_opt_flow=True, xy_valid=True, xy_reset_counter=2,
               local_position_invalid=False, offboard_control_signal_lost=False,
               landed=not armed)
        if f.recipe_runtime:
            phases.add(f.recipe_runtime.phase)
        if f.phase == "DONE":
            break
        assert f.phase not in ("ABORT", "TAKEOVER")
        if f.phase == "HOVER_POSITION":
            pos = tuple(a + .25*(b-a) for a,b in zip(pos, f.goal))
    assert f.phase == "DONE"
    assert f.mission_completed
    assert "HOLD_HOME" in phases
    if recipe != "hover":
        assert "MOVE_OUT" in phases and "HOLD_REMOTE" in phases
    if recipe in ("roundtrip", "green_standoff"):
        assert "MOVE_HOME" in phases and "HOLD_RETURN" in phases
        assert math.dist(pos[:2], (0, 0)) <= .15
    land = [c for c in f.link.mav.command_long_send.call_args_list
            if c.args[2] == M.MAV_CMD_NAV_LAND]
    assert len(land) == 1


def test_hold_requires_continuous_residence():
    r = MissionSteps(config("hover"), (0,0,0), 0, 0)
    r.step(0, (0,0,-.6))
    r.step(2.9, (0,0,-.6))
    assert not r.step(3, (0,0,-.2)).land
    assert r.hold.since is None
    assert not r.step(4, (0,0,-.6)).land
    assert not r.step(6.9, (0,0,-.6)).land
    assert r.step(7, (0,0,-.6)).land


def test_move_reference_is_rate_limited_and_does_not_overshoot():
    from onboard.python.mission_steps import MoveTo
    action = MoveTo(.4)
    assert action.advance((0,0,-.6), (1.2,0,-.6), .05) == pytest.approx((.02,0,-.6))
    assert action.advance((1.19,0,-.6), (1.2,0,-.6), .05) == (1.2,0,-.6)


def test_route_admission_keeps_vertical_feedforward():
    from tests.onboard.test_simple_hover import flight, sample
    f = flight()
    f.cfg.update(config("roundtrip"))
    f.ground_flow = True
    f.phase = "HOVER_POSITION"
    f.entered = f.reference_at = f.ground_z = f.yaw = 0
    f.ground_distance, f.final_z = .02, -.6
    f.goal = (0,0,-.599)
    f.home_reset_counter = 2
    for now in (4., 4.05):
        f.fuse_advanced_at = now
        sample(f, now, pos_ned=(0,0,-.48), dist_m=.5, cs_opt_flow=True,
               xy_valid=True, xy_reset_counter=2)
        assert f.last_output['velocity_ned'][2] == pytest.approx(-.24)
    assert f.recipe_runtime.phase == "HOLD_HOME"


def test_missing_visual_target_returns_but_is_not_success(tmp_path):
    c = config("green_standoff")
    rows = [dict(t=i*.05, pos_ned=[0,0,-.6], home_ned=[0,0,0], yaw=0,
                 position_valid=True, reset_counter=0, mode="OFFBOARD", armed=True)
            for i in range(500)]
    result = replay(c, rows, tmp_path/"missing-target")
    assert result["last_phase"] == "LAND"
    assert not result["passed"]


def test_failed_decision_is_terminal():
    r = MissionSteps(config("roundtrip"), (0,0,0), 0, 0)
    failed = r.step(.1, r.goal, valid=False)
    assert failed.land
    assert r.step(.2, r.goal) == failed


def test_move_completion_uses_route_order(monkeypatch):
    from onboard.python.mission_steps import ROUTES
    monkeypatch.setitem(ROUTES, "forward", ("HOLD_HOME", "MOVE_OUT", "LAND"))
    r = MissionSteps(config("forward"), (0,0,0), 0, 0)
    r.change("MOVE_OUT", 0)
    r.goal = r.destination
    assert r.step(.1, r.goal).land


def test_successful_terminal_does_not_resume():
    r = MissionSteps(config("hover"), (0,0,0), 0, 0)
    r.step(0, r.goal)
    done = r.step(3, r.goal)
    assert done.success and done.land
    assert r.step(4, r.goal, advance=False) == done


@pytest.mark.parametrize("name", ["ground_flow_hover", "forward_hover", "roundtrip", "green_standoff"])
def test_current_profiles_validate_without_inactive_launch_settings(name):
    from onboard.python.simple_hover import validate_config
    c = json.loads((ROOT / f"configs/rk3576/{name}.json").read_text())
    assert "climb_thrust_init" not in c
    assert "transition_distance_m" not in c
    validate_config(c)


def test_failed_mission_landing_is_not_completion():
    from tests.onboard.test_simple_hover import flight
    f = flight()
    f.recipe_runtime = MissionSteps(config("roundtrip"), (0,0,0), 0, 0)
    f.recipe_runtime.step(.1, (0,0,-.6), valid=False)
    f.phase = "DONE"
    assert not f.mission_completed
