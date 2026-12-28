from dataclasses import asdict
import json
import math
from pathlib import Path
import pytest
from onboard.python.actions import Hold, Land, MoveForward, ReturnHome, Takeoff, sequence
from onboard.python.mission_steps import MissionSteps, Observation
from onboard.python.mission_replay import replay, replay_trace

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
    expected = []
    for i in range(1800):
        now = i * .05
        visual = Observation("green_1", now, math.atan2(-pos[1], 2.2-pos[0]))
        rows.append(dict(t=now, home_ned=[0, 0, 0], pos_ned=pos, yaw=0,
                         reset_counter=0, position_valid=True, mode="OFFBOARD", armed=True,
                         advance=True, visual=vars(visual)))
        decision = runtime.step(now, pos, visual=visual)
        expected.append(dict(asdict(decision), step=i+1, t=now))
        if decision.land:
            break
        pos = tuple(a + .25*(b-a) for a,b in zip(pos, decision.goal))
    assert decision.phase == "LAND"
    if recipe in ("roundtrip", "green_standoff"):
        assert math.dist(pos[:2], (0, 0)) < .15
    results = [replay(c, rows, tmp_path / f"run{i}") for i in range(2)]
    assert all(r["passed"] for r in results)
    compared = replay(c, rows, tmp_path / "compare", expected=expected)
    assert compared["compared_decisions"] == len(rows)
    assert compared["receipt_check"] == "NOT_EVALUATED"
    expected[1]["phase"] = "WRONG"
    with pytest.raises(ValueError, match="step 2 field phase"):
        replay(c, rows, tmp_path / "mismatch", expected=expected)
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
               position_valid=True, reset_counter=0, mode="POSCTL", armed=True, advance=True)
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


@pytest.mark.parametrize("recipe", ["hover", "forward", "roundtrip", "green_standoff"])
@pytest.mark.parametrize("reset", [3, None])
def test_live_lifecycle_uses_recipe_and_handles_frame_reset(recipe, reset, tmp_path):
    from tests.onboard.test_simple_hover import flight, sample
    f = flight()
    f.cfg.update(config(recipe))
    f.ground_flow = True
    f.phase = "HOVER_POSITION"
    f.entered = f.reference_at = 0
    f.ground_z, f.ground_distance, f.final_z, f.yaw = 0, .02, -.6, 0
    f.goal = (0,0,-.6)
    f.home_reset_counter = 2
    f.fuse_advanced_at = .1
    f.positions.accept(100, (0,0,-.6))
    sample(f,.1,pos_ned=(0,0,-.6),dist_m=.62,xy_valid=True,cs_opt_flow=True,xy_reset_counter=2)
    assert f.recipe_runtime.phase == "HOLD_HOME"
    rows = [f.snapshot(.1)]
    f.positions.accept(150, (0,0,-.6))
    f.fuse_advanced_at = .15
    sample(f,.15,pos_ned=(0,0,-.6),dist_m=.62,xy_valid=True,cs_opt_flow=True,xy_reset_counter=reset)
    assert f.phase == "LAND" and f.land_sent
    rows.append(f.snapshot(.15))
    assert rows[-1]["recipe_record"]["input"]["reset_counter"] == reset
    assert not replay_trace(f.cfg, rows, tmp_path/"reset")["passed"]


@pytest.mark.parametrize("recipe", ["hover", "forward", "roundtrip", "green_standoff", "custom"])
def test_all_recipes_through_real_mavlink_lifecycle(recipe, tmp_path):
    """Kinematic input through Hover.tick, including common LAND/disarm handling."""
    from tests.onboard.test_simple_hover import flight, sample, land_ack
    from onboard.python.simple_hover import M
    f = flight()
    if recipe == "custom":
        from onboard.python.simple_hover import Hover
        cfg = json.loads((ROOT / "configs/rk3576/custom.json").read_text())
        assert not cfg["execution_enabled"]
        f = Hover(f.link, dict(cfg, execution_enabled=True), 0, True)
    else:
        f.cfg.update(config(recipe))
        f.ground_flow = True
    pos = (0., 0., 0.)
    phases = set()
    trace = []
    for i in range(1600):
        now = i * .05
        mode = "POSCTL" if f.phase in ("PREFLIGHT", "PRIME_OFFBOARD") else "OFFBOARD"
        armed = f.phase in ("ARM", "HOVER_POSITION")
        f.fuse_advanced_at = now
        f.positions.accept(i * 50, pos)
        if f.phase == "LAND":
            land_ack(f, now, M.MAV_RESULT_ACCEPTED)
        f.visual_observation = Observation("green_1", now, math.atan2(-pos[1], 2.2-pos[0]))
        sample(f, now, mode=mode, armed=armed, pos_ned=pos, dist_m=.02-pos[2],
               cs_opt_flow=True, xy_valid=True, xy_reset_counter=2,
               local_position_invalid=False, offboard_control_signal_lost=False,
               landed=not armed)
        trace.append(json.loads(json.dumps(f.snapshot(now))))
        if f.recipe_runtime:
            phases.add(f.recipe_runtime.phase)
            if f.phase == "HOVER_POSITION":
                assert f.status_line(trace[-1], now).startswith(f.recipe_runtime.phase + " |")
        if f.phase == "DONE":
            break
        assert f.phase not in ("ABORT", "TAKEOVER")
        if f.phase == "HOVER_POSITION":
            pos = tuple(a + .25*(b-a) for a,b in zip(pos, f.goal))
    assert f.phase == "DONE"
    assert f.mission_completed
    if recipe == "custom":
        assert phases == {"TAKEOFF", "HOLD_1", "FORWARD_2", "HOLD_3", "RETURN_HOME_4", "HOLD_5", "LAND"}
        assert math.dist(pos, (0, 0, -.6)) <= .15
    else:
        assert "HOLD_HOME" in phases
    if recipe not in ("hover", "custom"):
        assert "MOVE_OUT" in phases and "HOLD_REMOTE" in phases
    if recipe in ("roundtrip", "green_standoff"):
        assert "MOVE_HOME" in phases and "HOLD_RETURN" in phases
        assert math.dist(pos[:2], (0, 0)) <= .15
    land = [c for c in f.link.mav.command_long_send.call_args_list
            if c.args[2] == M.MAV_CMD_NAV_LAND]
    assert len(land) == 1
    summary = replay_trace(f.cfg, trace, tmp_path/"host-trace")
    assert summary["passed"] and summary["compared_decisions"] > 0
    assert summary["receipt_check"] == "onboard-v1"
    assert "actions.py" in json.loads((tmp_path/"host-trace/sources.json").read_text())
    last = max(i for i, r in enumerate(trace) if r["recipe_record"] is not None)
    trace[last]["recipe_record"] = None
    with pytest.raises(ValueError, match="incomplete"):
        replay_trace(f.cfg, trace, tmp_path/"missing-terminal-decision")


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
                 position_valid=True, reset_counter=0, mode="OFFBOARD", armed=True, advance=True)
            for i in range(500)]
    result = replay(c, rows, tmp_path/"missing-target")
    assert result["last_phase"] == "LAND"
    assert not result["passed"]


def test_replay_requires_continuous_explicit_decisions(tmp_path):
    cfg = config("hover")
    cfg["hover_s"] = 1.
    sample = dict(t=0., pos_ned=[0, 0, -.6], home_ned=[0, 0, 0], yaw=0,
                  position_valid=True, reset_counter=0, mode="OFFBOARD", armed=True, advance=True)
    good = [dict(sample, t=i * .1) for i in range(11)]
    assert replay(cfg, good, tmp_path/"ok")["passed"]
    with pytest.raises(ValueError, match="after terminal"):
        replay(cfg, good + [{}], tmp_path/"extra")
    for name, edit in (("gap", {"t": 10.1}), ("duplicate", {"t": 0.}), ("reverse", {"t": -.1}),
                       ("bool", {"armed": "false"}), ("valid", {"position_valid": "false"}),
                       ("bad_time", {"t": float("nan")}), ("frame", {"visual": {
                           "target_id": "green_1", "captured_s": 0., "bearing_rad": 0.}})):
        with pytest.raises(ValueError, match="cannot reconstruct"):
            replay(cfg, [sample, dict(good[1], **edit)], tmp_path/name)
    with pytest.raises(ValueError, match="advance"):
        replay(cfg, [{k: v for k, v in sample.items() if k != "advance"}], tmp_path/"missing")
    assert not replay(cfg, [dict(r, advance=False) for r in good], tmp_path/"paused")["passed"]
    good[5]["advance"] = False
    assert not replay(cfg, good, tmp_path/"interrupted")["passed"]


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
@pytest.mark.parametrize("counter", ["missing", "changed", "lost"])
@pytest.mark.parametrize("recipe", ["hover", "forward", "roundtrip", "green_standoff"])
def test_position_recipe_never_arms_with_unknown_or_changed_home(counter, recipe):
    from tests.onboard.test_simple_hover import flight, sample
    from onboard.python.simple_hover import M
    f = flight()
    f.cfg.update(config(recipe))
    f.ground_flow = True
    for t, mode in ((0, "POSCTL"), (1.15, "POSCTL"), (1.2, "OFFBOARD")):
        f.fuse_advanced_at = t
        value = None if counter == "missing" else 1
        if t and counter != "missing":
            value = 2 if counter == "changed" else None
        sample(f, t, mode, False, landed=True, cs_opt_flow=True, xy_valid=True, xy_reset_counter=value,
               local_position_invalid=False, offboard_control_signal_lost=False)
    assert f.phase in ("PREFLIGHT", "ABORT")
    assert all(c.args[2] != M.MAV_CMD_COMPONENT_ARM_DISARM for c in f.link.mav.command_long_send.call_args_list)


def test_observation_file_requires_explicit_frame(tmp_path):
    from onboard.python.simple_hover import read_observation
    path = tmp_path / "observation.json"
    record = dict(target_id="green_1", captured_s=1., bearing_rad=.2)
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="explicit"):
        read_observation(path)
    path.write_text(json.dumps(dict(record, frame="local_ned")))
    assert read_observation(path).frame == "local_ned"


@pytest.mark.parametrize("lag, recent", [(31_000_000, False), (10_000, True), (-1, False)])
def test_flow_publication_does_not_refresh_old_fusion(lag, recent):
    from types import SimpleNamespace
    from tests.onboard.test_simple_hover import flight
    from onboard.python.simple_hover import M
    f = flight()
    f.ground_flow = True
    f.topics["time_last_fuse"] = "estimator_aid_src_optical_flow"
    for n in (0, 1):
        stamp = 32_000_000 + n * 1_000_000
        data = (f"TOPIC: estimator_aid_src_optical_flow\n timestamp: {stamp} (0.001 seconds ago)\n"
                f" time_last_fuse: {stamp-lag}\n").encode()
        msg = SimpleNamespace(get_srcSystem=lambda: f.target[0], get_srcComponent=lambda: f.target[1],
                              get_type=lambda: "SERIAL_CONTROL", data=data, count=len(data),
                              device=M.SERIAL_CONTROL_DEV_SHELL, flags=M.SERIAL_CONTROL_FLAG_REPLY)
        f.query_index, f.query_at, f.buffer = 3, n, b""
        f.receive(msg, n+.02)
    f.samples['cs_opt_flow'] = True, 1.
    assert f.last_fuse == stamp - lag
    assert f.snapshot(1.05)['flow_recent'] is recent


@pytest.mark.parametrize("interrupt,custom_profile", [
    (False, True), (False, False), (True, False), ("frozen", False), ("missing", False),
    ("wrong_sender", False), ("disarmed", False), ("lost_then_resumed", False),
    ("admission_takeover", False),
    ("old_landed", False), ("denied", False), ("no_ack", False),
])
def test_sih_records_final_row_without_claiming_physical_success(tmp_path, monkeypatch, interrupt, custom_profile):
    """Use a fake clock, fake transport and scripted estimates only."""
    import sys
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from onboard.python import mission_sitl as sih

    output = tmp_path / "workflow"
    profile = ROOT / "configs/rk3576/ground_flow_hover.json"
    cfg = json.loads(profile.read_text())
    height = cfg["target_height_m"]
    if custom_profile:
        height = .75
        cfg = json.loads((ROOT / "configs/rk3576/custom.json").read_text())
        cfg["actions"] = sequence(Takeoff(height), Hold(1), Land())
        profile = tmp_path / "custom.json"
        profile.write_text(json.dumps(cfg))
    link = MagicMock()
    clock = [0.]
    at_takeover = []
    constants = sih.mavutil.mavlink

    def packet(**kwargs):
        return SimpleNamespace(get_srcSystem=lambda: 1, get_srcComponent=lambda: 1, **kwargs)

    def messages():
        for i in range(400):
            flying = i >= 45 and link.mav.command_long_send.call_args_list[-1].args[2] != constants.MAV_CMD_NAV_LAND
            if i >= 45 and not flying and interrupt != "no_ack":
                yield packet(get_type=lambda: "COMMAND_ACK", command=constants.MAV_CMD_NAV_LAND,
                             result=constants.MAV_RESULT_DENIED if interrupt == "denied" else constants.MAV_RESULT_ACCEPTED)
            if interrupt in (True, "disarmed", "lost_then_resumed") and i == 50:
                at_takeover.extend(link.mav.mock_calls)
            # The simulated pilot lands independently of the offboard sender.
            if (interrupt == "disarmed" and i >= 50) or (at_takeover and i >= 56):
                flying = False
            offboard = flying and not (interrupt is True and i >= 50)
            if interrupt == "admission_takeover" and i == 44:
                at_takeover.extend(link.mav.mock_calls)
                for main_mode in (6, 3):
                    yield packet(get_type=lambda: "HEARTBEAT", autopilot=constants.MAV_AUTOPILOT_PX4,
                                 base_mode=0, custom_mode=main_mode << 16)
                offboard = True
            if interrupt == "lost_then_resumed" and i == 50:
                yield packet(get_type=lambda: "HEARTBEAT", autopilot=constants.MAV_AUTOPILOT_PX4,
                             base_mode=constants.MAV_MODE_FLAG_SAFETY_ARMED, custom_mode=0)
            yield packet(get_type=lambda: "HEARTBEAT", autopilot=constants.MAV_AUTOPILOT_PX4,
                                  base_mode=constants.MAV_MODE_FLAG_SAFETY_ARMED if flying else 0,
                                  custom_mode=6 << 16 if offboard else 0)
            # A biased first fix must not become the mission origin.
            sample = packet(get_type=lambda: "LOCAL_POSITION_NED", x=.4 if i == 0 else 0., y=0.,
                            time_boot_ms=i*50, z=-height if flying else 0.)
            if i >= 50:
                if interrupt == "frozen":
                    sample.time_boot_ms = 49*50
                elif interrupt == "missing":
                    del sample.time_boot_ms
                elif interrupt == "wrong_sender":
                    sample.get_srcSystem = lambda: 2
                elif interrupt is False and i == 50:
                    # A poll can repeat the previous position. It is not another decision.
                    sample.time_boot_ms = 49*50
            yield sample
            if interrupt != "old_landed" or i < 45 or flying:
                airborne = flying and interrupt != "old_landed"
                yield packet(get_type=lambda: "EXTENDED_SYS_STATE",
                             landed_state=constants.MAV_LANDED_STATE_IN_AIR if airborne
                             else constants.MAV_LANDED_STATE_ON_GROUND)
            yield None

    link.recv_match.side_effect = messages()
    monkeypatch.setattr(sih, "time", SimpleNamespace(monotonic=lambda: clock[0],
                        sleep=lambda dt: clock.__setitem__(0, clock[0] + dt)))
    monkeypatch.setattr(sih.mavutil, "mavlink_connection", lambda *a, **kw: link)
    # Some pymavlink versions display UNKNOWN even for PX4 main mode 6.
    monkeypatch.setattr(sih.mavutil, "mode_string_v10", lambda hb: "UNKNOWN" if hb.custom_mode else "OTHER")
    monkeypatch.setattr(sys, "argv", ["check", "--config", str(profile), "--output", str(output)])
    assert sih.main() == int(bool(interrupt))
    summary = json.loads((output / "summary.json").read_text())
    assert 0 < summary["home_ned"][0] < .011
    assert summary["workflow_passed"] is (not interrupt)
    assert summary["independent_physical_assessment"] == "NOT_RUN"
    rows = list(map(json.loads, (output / "trace.jsonl").read_text().splitlines()))
    if interrupt == "old_landed":
        assert summary["reason"] == "stale SIH telemetry"
        assert not any(row["terminal"] for row in rows)
        return
    if interrupt in ("frozen", "wrong_sender", "missing"):
        assert "telemetry" in summary["reason"] or "position" in summary["reason"]
        assert not any(row["terminal"] for row in rows)
        assert all(row["recipe_record"] is None for row in rows[50:])
        with pytest.raises(ValueError, match="incomplete"):
            replay_trace(cfg, rows, tmp_path / "replay")
        return
    assert rows[-1]["terminal"] and rows[-1]["landed"] and not rows[-1]["armed"]
    assert not any(row["terminal"] for row in rows[:-1])
    if at_takeover:
        assert link.mav.mock_calls == at_takeover
        assert rows[-1]["phase"] == summary["phase"] == "TAKEOVER"
        assert not summary["passed"]
    if interrupt == "admission_takeover":
        assert all(row["recipe_record"] is None for row in rows)
        with pytest.raises(ValueError, match="missing recipe decision records"):
            replay_trace(cfg, rows, tmp_path / "replay")
        return
    if interrupt in ("denied", "no_ack"):
        assert "landing" in summary["reason"]
        return
    if interrupt:
        with pytest.raises(ValueError, match="incomplete"):
            replay_trace(cfg, rows, tmp_path / "replay")
    else:
        replayed = replay_trace(cfg, rows, tmp_path / "replay")
        assert replayed["passed"] and replayed["compared_decisions"] > 1
        assert replayed["receipt_check"] == "sih-v1"
        if cfg.get("recipe") == "custom":
            assert rows[0]["target_ned"][2] == -height
        sample = next(r for r in rows if r["recipe_record"])
        for key, value in (("pos_ned", [2., 0., 0.]), ("t", 12.)):
            old = sample[key]
            sample[key] = value
            with pytest.raises(ValueError, match="SIH"):
                replay_trace(cfg, rows, tmp_path / ("changed-" + key))
            sample[key] = old
        held, = [r for r in rows if r["held_position_sample"]]
        assert held["recipe_record"] is None
        held["position_time_boot_ms"] += 1
        with pytest.raises(ValueError, match="held SIH sample"):
            replay_trace(cfg, rows, tmp_path / "tampered")


def test_sih_hover_uses_source_elapsed_time_not_host_polling_time():
    from types import SimpleNamespace
    from onboard.python.mission_sitl import SihRecipe

    cfg = dict(config("hover"), hover_s=1.)
    feed = SimpleNamespace(position_ms=1000, pos=(0., 0., -.6), armed=True, hold_interrupted=False)
    recipe = SihRecipe(cfg, (0., 0., 0.), feed)
    for i in range(21):
        feed.position_ms = 1000 + 10*i
        decision, row = recipe.sample(i*.05, feed)
    assert row["t"] == 1.2 and not decision.success
    feed.position_ms += 101
    with pytest.raises(ValueError, match="discontinuous"):
        recipe.sample(1.05, feed)


def test_onboard_replay_requires_source_residence_and_matching_receipts(tmp_path):
    from onboard.python.mission_steps import RecipeInput

    cfg = dict(config("hover"), hover_s=3.)
    steps = MissionSteps(cfg, (0, 0, 0), 0., 0.)
    rows = []
    for i in range(121):
        # Three host seconds for 60 ms of source time, then 3 s of fresh samples.
        stamp = 1000 + min(i, 60) + 50 * max(i - 60, 0)
        sample = RecipeInput(i * .05, steps.goal, "OFFBOARD", True, True, 0, True,
                             position_source_ms=stamp)
        decision, record = steps.decide(sample)
        rows.append(dict(asdict(sample), trace_format="onboard-v1", position_source_error=None,
                         xy_reset_counter=0, recipe_record=record))
        if i == 60:
            assert not decision.success
        if decision.land:
            break
    assert decision.success and stamp >= 4000
    assert replay_trace(cfg, rows, tmp_path / "fresh")["passed"]
    for row in rows:
        row["recipe_record"]["input"]["t"] += 1500.
        row["recipe_record"]["t"] += 1500.
    assert replay_trace(cfg, rows, tmp_path / "offset")["passed"]
    for key in ("position_source_ms", "trace_format", "t", "armed", "mode", "scaled_time", "counter"):
        changed = [dict(row) for row in rows]
        for row in changed:
            if key in ("position_source_ms", "trace_format"):
                del row[key]
            elif key == "scaled_time":
                row["t"] *= .99
            elif key == "counter":
                row["xy_reset_counter"] += 1
            else:
                row[key] = {"t": 0, "armed": False, "mode": "POSCTL"}[key]
        with pytest.raises(ValueError):
            replay_trace(cfg, changed, tmp_path / key)
    rows[3]["position_source_ms"] += 1
    with pytest.raises(ValueError, match="source mismatch"):
        replay_trace(cfg, rows, tmp_path / "tampered")


def custom(*steps):
    return dict(recipe="custom", mission_timeout_s=30, actions=sequence(*steps))


def test_repeated_actions_use_initial_heading_and_previous_goal_not_drift():
    cfg = custom(Takeoff(.8), MoveForward(.2, .5), MoveForward(.2, 1),
                 ReturnHome(.25), MoveForward(.3, .5), Land())
    home = (1., 2., 3.)
    r = MissionSteps(cfg, home, math.pi/2, 0)
    assert r.step(.1, home).phase == "TAKEOFF"
    assert r.goal == (1., 2., 2.2)
    assert r.step(.2, r.goal, advance=False).phase == "TAKEOFF"
    assert r.step(.3, r.goal).phase == "FORWARD_1"
    assert r.step(.4, r.goal).goal == pytest.approx((1., 2.05, 2.2))
    for i in range(5, 8):
        r.step(i/10, (1.03, 2.1, 2.2))
    assert r.phase == "FORWARD_2"
    assert r.step(.8, r.goal).goal == pytest.approx((1., 2.3, 2.2))
    assert r.step(.9, r.goal).phase == "RETURN_HOME_3"
    assert r.step(1, r.goal).goal == pytest.approx((1., 2.375, 2.2))
    for i in range(11, 26):
        r.step(i/10, r.goal)
    assert r.phase == "FORWARD_4"
    assert r.goal == pytest.approx(r.origin)
    for i in range(26, 32):
        result = r.step(i/10, r.goal)
    assert result.land and result.success
    assert result.goal == pytest.approx((1., 2.3, 2.2))


def test_adjacent_holds_restart_independently_and_do_not_share_state():
    cfg = custom(Takeoff(.5), Hold(.125), Hold(.25), Land())
    a, b = (MissionSteps(cfg, (0, 0, 0), 0, 0) for _ in range(2))
    assert a.step(0, a.goal).phase == "HOLD_1"
    assert a.step(.125, a.goal).phase == "HOLD_2"
    assert a.hold.since == .125
    assert b.phase == "TAKEOFF" and b.hold.since is None
    assert not a.step(.25, a.goal).land
    assert not a.step(.375, (1, 0, -.5)).land
    assert not a.step(.5, a.goal).land
    assert not a.step(.625, a.goal).land
    assert a.step(.75, a.goal).success


def test_custom_direct_landing_waits_for_takeoff_and_latches_failure():
    cfg = custom(Takeoff(.6), Land())
    r = MissionSteps(cfg, (0, 0, 0), 0, 0)
    assert not r.step(.1, r.home).land
    failed = r.step(.2, r.goal, reset_counter=1)
    assert failed.land and not failed.success
    assert r.step(.3, r.goal) == failed
    r = MissionSteps(cfg, (0, 0, 0), 0, 0)
    assert r.step(.1, r.goal).success


@pytest.mark.parametrize("bad", [
    [], [{"action": "land"}], [None], [{"action": "takeoff", "height": .5}],
    [{"action": "skip"}],
    [{"action": "forward", "speed": .4}], [{"action": "hold", "seconds": True}],
    [{"action": "return_home", "speed": float("nan")}],
    [{"action": "forward", "distance": -1., "speed": .2}],
    [{"action": "hold", "seconds": 0}], [{"action": "hold", "seconds": 1, "typo": 2}],
])
def test_malformed_sequences_rejected_before_runtime(bad):
    from onboard.python.simple_hover import validate_config
    cfg = json.loads((ROOT / "configs/rk3576/custom.json").read_text())
    first, last = cfg["actions"][0], cfg["actions"][-1]
    for rows in (bad, [first, *bad, last] if bad else [last, first]):
        with pytest.raises(ValueError):
            validate_config(dict(cfg, actions=rows))


@pytest.mark.parametrize("changes", [
    {"recipe": "hover"}, {"hover_s": 5}, {"target_height_m": .3},
    {"position_takeoff": False}, {"ground_flow_takeoff": False},
])
def test_custom_profile_rejects_conflicting_controls(changes):
    from onboard.python.simple_hover import validate_config
    cfg = json.loads((ROOT / "configs/rk3576/custom.json").read_text())
    with pytest.raises(ValueError):
        validate_config(dict(cfg, **changes))
