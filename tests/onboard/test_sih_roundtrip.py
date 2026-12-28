"""SIH checks use a separate truth origin and never credit a moving reference."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import pytest

from onboard.python.mission_sitl import SihRecipe
from rm27.experiments.sih_review import residence, roundtrip_holds
from rm27.experiments.sih_roundtrip import ROOT, check_plan


def profile(name):
    return json.loads((ROOT/f"configs/rk3576/{name}.json").read_text())


def test_missing_ulog_topic_preserves_negative_trial(tmp_path, monkeypatch):
    from rm27.experiments import sih_roundtrip as trial
    fw, out = tmp_path/"fw", tmp_path/"result"
    (fw/"bin").mkdir(parents=True)
    (fw/"bin/px4").write_bytes(b"fixture")
    monkeypatch.setattr(trial, "run_px4", MagicMock(return_value=0))
    monkeypatch.setattr(trial, "assess", MagicMock(side_effect=IndexError("missing ULog topic")))
    result = trial.run("custom", out, fw)
    assert result["passed"] is False and result["reason"] == "missing ULog topic"
    assert trial.log.verify(out, ["summary.json", "probe_source.py"])


def test_range_fusion_age_does_not_count_repeated_publications_as_fusions():
    from rm27.experiments.sih_review import range_fusion_age
    status = dict(timestamp=[900_000, 1_000_000, 1_900_000, 2_000_000, 2_200_000, 3_000_000],
                  time_last_fuse=[0, 990_000, 990_000, 1_970_000, 2_180_000, 2_180_000])
    rows = [dict(phase="CLIMB", subphase=None, position_time_boot_ms=1000),
            dict(phase="RECIPE", subphase="HOLD_HOME", position_time_boot_ms=2000),
            dict(phase="LAND", subphase="LAND", position_time_boot_ms=3000)]
    ulog = SimpleNamespace(get_dataset=lambda topic: SimpleNamespace(data=status))
    assert range_fusion_age(ulog, 1_000_000, rows) == {"launch": 910., "route": 30.}
    status["time_last_fuse"][2] = 2_000_000
    with pytest.raises(ValueError, match="range fusion clock"):
        range_fusion_age(ulog, 1_000_000, rows)


def test_emulator_shares_no_existing_px4_or_host_parameter_overrides(tmp_path, monkeypatch):
    from rm27.experiments import sih_roundtrip as trial
    run, launch = MagicMock(), MagicMock()
    monkeypatch.setattr(trial.subprocess, "run", run)
    monkeypatch.setattr(trial.subprocess, "Popen", launch)
    monkeypatch.setattr(trial.socket, "socket", MagicMock())
    monkeypatch.setattr(trial.time, "sleep", lambda _: None)
    affinity = MagicMock()
    monkeypatch.setattr(trial.os, "sched_getaffinity", lambda pid: {5, 3})
    monkeypatch.setattr(trial.os, "sched_setaffinity", affinity)
    monkeypatch.setenv("PX4_PARAM_UNRELATED", "1")
    config = ROOT/"configs/rk3576/custom.json"
    run.return_value.returncode = 0
    with pytest.raises(ValueError, match="active"):
        trial.run_px4(tmp_path, tmp_path, config)
    launch.assert_not_called()
    affinity.assert_not_called()
    run.return_value.returncode = 1
    launch.return_value.poll.return_value = None
    launch.side_effect = lambda *a, **kw: (affinity.assert_called_once_with(0, {3}) or launch.return_value)
    assert trial.run_px4(tmp_path, tmp_path, config) == 3
    cmd = launch.call_args.args[0]
    env = launch.call_args.kwargs["env"]
    assert cmd[0] == tmp_path/"bin/px4"
    assert affinity.call_args_list == [call(0, {3}), call(0, {3, 5})]
    assert "PX4_PARAM_UNRELATED" not in env and env["PX4_SIM_MODEL"] == "sihsim_quadx"
    assert all(env["PX4_PARAM_"+k] == str(v) for k,v in trial.PROFILE.items())
    assert run.call_args.args[0][1:3] == ["-m", "onboard.python.mission_sitl"]
    launch.return_value.send_signal.assert_called_once()


def test_lockstep_cpu_restored_on_launch_failure(monkeypatch):
    from rm27.experiments import sih_roundtrip as trial
    affinity = MagicMock()
    monkeypatch.setattr(trial.os, "sched_getaffinity", lambda pid: {2, 6})
    monkeypatch.setattr(trial.os, "sched_setaffinity", affinity)
    with pytest.raises(OSError, match="launch"):
        with trial.lockstep_cpu() as cpu:
            assert cpu == 2
            raise OSError("launch failed")
    assert affinity.call_args_list == [call(0, {2}), call(0, {2, 6})]


@pytest.mark.parametrize("name", ["roundtrip", "custom"])
def test_review_rejects_an_easier_profile(name):
    cfg = profile(name)
    check_plan(cfg)
    if name == "custom":
        cfg["actions"][3]["seconds"] = 2.99
    else:
        cfg["forward_distance_m"] = 1.
    with pytest.raises(ValueError):
        check_plan(cfg)


def test_settling_is_additive_and_cached_samples_do_not_extend_deadline():
    feed = SimpleNamespace(position_ms=0, pos=(0., 0., -.6), armed=True, hold_interrupted=False)
    recipe = SihRecipe(profile("roundtrip"), (0., 0., 0.), feed, settle_s=2.)
    for ms in range(0, 5050, 50):
        feed.position_ms = ms
        decision, record = recipe.sample(ms/1000, feed)
        assert record["input"]["advance"] == (ms >= 2000)
        assert decision.phase == ("HOLD_HOME" if ms < 5000 else "MOVE_OUT")
    assert recipe.sample(5.05, feed) is None
    feed.position_ms += 50
    with pytest.raises(ValueError, match="stale"):
        recipe.sample(5.101, feed)


def test_sih_delays_start_of_hold_until_near_center_then_uses_original_band():
    feed = SimpleNamespace(position_ms=0, pos=(.022, .084, -.6), armed=True, hold_interrupted=False)
    recipe = SihRecipe(profile("roundtrip"), (0., 0., 0.), feed, settle_s=3.)
    for ms in range(0, 6450, 50):
        feed.position_ms = ms
        if ms == 3400:
            feed.pos = (.03, 0., -.6)
        elif ms == 3450:
            feed.pos = (.10, 0., -.6)
        decision, record = recipe.sample(ms/1000, feed)
        assert record["input"]["advance"] == (ms >= 3400)
        assert decision.phase == ("HOLD_HOME" if ms < 6400 else "MOVE_OUT")


def test_home_requires_distinct_disarmed_positions_until_mode_request():
    from rm27.experiments.sih_roundtrip import check_home
    rows = [dict(phase="PRIME", t=i/10, position_time_boot_ms=i*100, pos_ned=(i, 0., 0.),
                 armed=False, landed=True) for i in range(23)]
    # First command at t=2.1. Do not include a repeated sample or the following tick.
    rows[3].update(rows[2], t=.3)
    summary = dict(home_ned=[(sum(range(22))-3)/21, 0., 0.], ground_samples=21, ground_window_s=2.)
    check_home(rows, summary, 2.)
    for changes in ({"home_ned": [10., 0., 0.]}, {"ground_samples": 22}, {"ground_window_s": .4}):
        with pytest.raises(ValueError):
            check_home(rows, {**summary, **changes}, 2.)
    with pytest.raises(ValueError):
        check_home(rows[:21], summary, 2.)
    rows[2]["armed"] = True
    with pytest.raises(ValueError):
        check_home(rows, summary, 2.)


@pytest.mark.parametrize("timestamp", [float("nan"), float("inf"), True])
def test_truth_timestamps_cannot_mask_a_gap(timestamp):
    samples = [(t, 0., 0., -.6) for t in (0, 100, timestamp, 300, 400)]
    with pytest.raises(ValueError):
        residence(samples, 100, 400, .6, 3.)


def test_native_sensor_gaps_cover_both_armed_edges_and_interior():
    from rm27.experiments.sih_review import sensor_gaps

    topics = {name: list(range(0, 1_400_001, 100_000))
              for name in ("vehicle_air_data", "vehicle_gps_position", "vehicle_magnetometer")}
    ulog = SimpleNamespace(get_dataset=lambda name: SimpleNamespace(data=dict(timestamp=topics[name])))
    gap, missing = sensor_gaps(ulog, 120_000, 1_280_000)
    assert not missing and set(gap.values()) == {100.}
    topics["vehicle_air_data"] = [0, 100_000, 900_000, 1_000_000, 1_200_000]
    topics["vehicle_gps_position"] = [0, 700_000, 800_000, 1_200_000]
    topics["vehicle_magnetometer"] = [100_000, 200_000, 300_000]
    gap, missing = sensor_gaps(ulog, 120_000, 1_280_000)
    assert set(missing) == set(topics)
    assert gap == {"vehicle_air_data": 800., "vehicle_gps_position": 700., "vehicle_magnetometer": 980.}


def test_independent_hold_windows_do_not_merge_legs_or_count_motion():
    # The estimate and simulator truth have distinct NED origins.
    home = (4., 1., -2.)
    rows, truth = [], [(0, -1., 2., 1.)]
    for i in range(1, 101):
        moving = i in (32, 64)
        offset = 1.2 if 32 <= i <= 63 else 0.
        rows.append(dict(phase="LAND" if i == 96 else "RECIPE", position_time_boot_ms=i*100,
                         subphase="MOVE" if moving else "HOLD_TEST", target_ned=(4.+offset, 1., -2.6)))
        truth.append((i*100000, -1.+offset, 2., .4))

    def measure():
        return roundtrip_holds(truth, 100000, 10000000, rows, home)

    assert measure() == {"home": 3., "remote": 3., "return": 3.}
    truth[48] = (4800000, .2, 2.151, .4)
    assert measure()["remote"] == 1.4
    truth[16] = (1600000, -1., 2., .56)
    assert measure()["home"] == 1.4
    assert measure()["return"] == 3.
    rows[95]["phase"] = "RECIPE"
    with pytest.raises(ValueError, match="missing"):
        measure()
    rows[95]["phase"] = "LAND"
    del truth[64]
    with pytest.raises(ValueError, match="incomplete"):
        measure()


def test_native_mode_and_reset_checks_respect_same_tick_event_order():
    import numpy as np
    from rm27.experiments.sih_review import check_flight_modes

    status = dict(timestamp=np.array([1, 1, 2, 3, 4]), arming_state=np.array([1, 2, 2, 2, 1]),
                  nav_state=np.array([4, 14, 14, 18, 14]), failsafe=np.zeros(5))
    local = dict(timestamp=np.arange(1, 4), xy_valid=np.ones(3), z_valid=np.ones(3),
                 xy_reset_counter=np.ones(3), z_reset_counter=np.ones(3))
    land = dict(timestamp=np.arange(1, 4), landed=np.array([1, 0, 1]))
    topics = dict(vehicle_status=status, vehicle_local_position=local, vehicle_land_detected=land)
    log = SimpleNamespace(get_dataset=lambda name: SimpleNamespace(data=topics[name]))
    check_flight_modes(log, 1, 4)
    for field, i, value in [(status["nav_state"], 2, 3), (status["failsafe"], 2, 1),
                            (local["xy_reset_counter"], 1, 2), (land["landed"], 2, 0)]:
        old, field[i] = field[i], value
        with pytest.raises(ValueError):
            check_flight_modes(log, 1, 4)
        field[i] = old
