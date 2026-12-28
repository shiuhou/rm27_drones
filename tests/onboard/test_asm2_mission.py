"""Physical acceptance is independent of PX4 position and the route's own success bit."""
import math
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from onboard.python import actions as a
from onboard.python.mission_cli import config_for
from rm27.experiments import asm2_mission as asm2
from rm27.experiments.asm2_mission import flight_quality, holds, truth_sample, validate_route


def test_private_sitl_setup_sets_controller_limit_without_changing_land_speed(tmp_path, monkeypatch):
    runtime = SimpleNamespace(binary=tmp_path/"px4")
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    asm2._configure_simulator(runtime, tmp_path, .02)
    commands = [c.args[0] for c in run.call_args_list]
    assert all(c[:3] == [tmp_path/"px4-param", "--instance", str(asm2.INSTANCE)] for c in commands)
    assert [c[3:] for c in commands] == [
        ["set", "EKF2_MIN_RNG", "0.02"], ["compare", "EKF2_MIN_RNG", "0.02"],
        ["set", "MPC_Z_VEL_MAX_DN", "0.7"], ["compare", "MPC_Z_VEL_MAX_DN", "0.7"],
        ["show", "-a"]]
    assert all(c.kwargs["check"] for c in run.call_args_list)


def test_map_requires_explicit_opt_in_on_the_mapped_route_only():
    green, real = config_for("green_standoff"), config_for("roundtrip")
    validate_route(green, True)
    validate_route(real, False)
    for cfg, synthetic in ((green, False), (real, True)):
        with pytest.raises(ValueError, match="synthetic-map"):
            validate_route(cfg, synthetic)


def test_truth_frame_handles_rotation_and_nwu():
    q = 2**-.5
    row = truth_sample(4000, dict(position_nwu=[2., 3., 4.], quaternion_flu_to_nwu=[q, 0., 0., q],
                                  ground_contact=False))
    assert row[:5] == [4000, 2., -3., -4., False]
    assert row[5] == pytest.approx(-math.pi/2)


def test_hold_truth_requires_all_three_seconds_in_this_window():
    cfg = config_for("custom")
    cfg.update(hold_confirm_s=.2, actions=a.sequence(a.Takeoff(.6), a.MoveTo(1., -1., .3), a.Hold(3.), a.Land()))
    goal = [5., 2., .4]
    record = dict(phase="HOLD_2", goal=goal, input=dict(home_ned=[4., 3., 1.]))
    rows = [dict(phase="HOVER_POSITION", recipe_record=record, sim_time_us=100_000),
            dict(phase="LAND", recipe_record=None, sim_time_us=3_120_000)]
    truth = [(0, 6., 7., 1.)]+[(t, 7., 6., .4) for t in range(100_000, 3_220_000, 20_000)]

    def measure():
        return holds(cfg, rows, truth, 100_000, 3_200_000)["HOLD_2"]
    assert measure()["sampled_home_requirement"] == "MET"
    rows[1]["sim_time_us"] -= 20_000
    assert measure()["joint_s"] == 2.98 and measure()["sampled_home_requirement"] == "FAIL"
    rows[1]["sim_time_us"] += 20_000
    truth[50] = (*truth[50][:2], 6.151, .4)
    assert measure()["sampled_home_requirement"] == "FAIL"
    rows.insert(1, dict(rows[0], sim_time_us=1_000_000, recipe_record=dict(record, goal=[5., 3., .4])))
    with pytest.raises(ValueError, match="moving"):
        measure()
    rows.pop(1)
    del truth[24:30]
    with pytest.raises(ValueError, match="incomplete"):
        measure()


def test_measured_turn_and_touchdown_are_independent_of_estimate():
    cfg = config_for("custom")
    cfg["actions"] = a.sequence(a.Takeoff(.6), a.RotateYaw(90., 30.), a.Hold(3.), a.Land())
    heading = math.radians(170.)
    truth = [[i*50000, i*.01, 0., 0., i < 2 or i >= 7,
              heading if i<4 else math.radians(-102.)] for i in range(10)]
    rows = [dict(sim_time_us=i*50_000, subphase=label, phase="LAND" if label=="LAND" else "HOVER_POSITION",
                 recipe_record=dict(input={"advance": i>=3})) for i, label in
            enumerate(["TAKEOFF", "TAKEOFF", "ROTATE_YAW_1", "HOLD_2", "HOLD_2", "LAND"], start=1)]
    def measure():
        return flight_quality(cfg, rows, truth, 50_000, 400_000)
    motion = measure()
    assert motion["turn_error_deg"]["ROTATE_YAW_1"] == pytest.approx(2.)
    assert motion["ascent_xy_drift_m"] == pytest.approx(.03)
    assert motion["descent_s"] == motion["contact_to_disarm_s"] == .05
    assert motion["arm_to_lift_s"] == .05
    truth[4][-1] = heading
    assert measure()["turn_error_deg"]["ROTATE_YAW_1"] == pytest.approx(90.)
    truth[-1][4] = False
    with pytest.raises(ValueError, match="touchdown"):
        measure()
    truth[-1][4] = True
    del truth[4]
    with pytest.raises(ValueError, match="missing"):
        measure()
