"""Exercise the public host entry point and its evidence without transport."""
import json
import socket
import subprocess
import sys

import pytest

from onboard.python import mission_bench as bench, mission_cli as cli, mission_metrics as metrics
from onboard.python import mission_log, mission_replay


def read(p):
    return json.loads(p.read_text())


def run(name, tmp_path, **kwargs):
    result = bench.simulate(cli.config_for(name), tmp_path/name, **kwargs)
    return result, list(metrics.rows(tmp_path/name))


def test_cli_entry_works_from_another_cwd_without_flight_commands(tmp_path):
    def invoke(*args):
        return subprocess.run([sys.executable, cli.ROOT/"onboard/mission", *args],
                              cwd=tmp_path, capture_output=True, text=True)
    assert "waypoints" in invoke("list").stdout
    assert "0.35" in invoke("check", "custom", "--set", "actions.2.speed=0.35").stdout
    assert invoke("run", "roundtrip", "--execute").returncode != 0
    assert invoke("simulate", "roundtrip", "--execute").returncode != 0
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("setting", [
    "actions.2.speed=nan", "actions.1.seconds=0", "actions.1.seconds=inf", "actions.50.speed=.3",
    "actions.2.action=1", "actions.-1.speed=.2", "execution_enabled=1", "device=5", "mode=1",
    "launch_velocity_feedforward=1", "system_id=1", "actions.2.speed", "target_height_m=.4",
])
def test_route_edit_does_not_change_other_fields(setting):
    with pytest.raises(SystemExit) as exc:
        cli.main(["check", "custom", "--set", setting])
    assert exc.value.code == 1


@pytest.mark.parametrize("key, value", [
    ("baud", True), ("device", ""), ("system_id", 0), ("component_id", 256),
    ("execution_enabled", 1), ("position_takeoff", "false"), ("mission_timeout_s", 10**400),
])
def test_invalid_bundle_config_rejected_by_host_check(tmp_path, key, value):
    cfg = cli.config_for("hover")
    cfg[key] = value
    path = tmp_path/"invalid.json"
    path.write_text(json.dumps(cfg))
    with pytest.raises(ValueError):
        cli.config_for(str(path))


@pytest.mark.parametrize("bad", [[], {"actions": [None]}])
def test_cli_rejects_non_object_numeric_edit(tmp_path, bad, capsys):
    path = tmp_path/"bad.json"
    path.write_text(json.dumps(bad))
    key = "actions.0.height" if bad else "hover_s"
    with pytest.raises(SystemExit) as exit_status:
        cli.main(["check", str(path), "--set", f"{key}=0.6"])
    assert exit_status.value.code == 1 and "check:" in capsys.readouterr().err


def test_no_hardware_in_host_suites(tmp_path, monkeypatch):
    import serial

    def forbidden(*args, **kwargs):
        pytest.fail("transport opened")
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(serial, "Serial", forbidden)
    assert not cli.main(["batch", "--output", str(tmp_path/"nominal")])
    summary = read(tmp_path/"nominal/summary.json")
    assert summary["passed_count"] == summary["count"] == len(cli.PROFILES)
    assert not cli.main(["batch", "--faults", "--output", str(tmp_path/"negative")])
    summary = read(tmp_path/"negative/summary.json")
    assert summary["passed_count"] == summary["count"] == len(bench.EXPECTED)
    for result in summary["results"]:
        fault = result["name"]
        folder = tmp_path/"negative"/fault
        case = read(folder/"summary.json")
        assert case["hardware_execution"] is case["output_sent"] is False
        assert result["mission_passed"] is case["passed"] is (fault == "brief-flow")
        tail = list(metrics.rows(folder))[-1]
        assert tail["last_output"] is None
        if fault in ("takeover", "heartbeat-loss"):
            assert tail["land_ack"] is None and tail["phase"] in ("TAKEOVER", "ABORT")
        elif fault == "landing-denied":
            assert tail["land_ack"] == 2 and "rejected" in tail["reason"]
        else:
            assert tail["land_ack"] == 0 and tail["landed_disarmed"]


def test_replay_does_not_hide_rejected_landing(tmp_path, capsys):
    run("roundtrip", tmp_path, fault="landing-denied")
    folder = tmp_path/"replayed"
    # The decision to land matched exactly. PX4 still rejected the command.
    assert cli.main(["replay", str(tmp_path/"roundtrip"), "--output", str(folder)]) == 0
    result = read(folder/"summary.json")
    assert result["passed"] and result["original_run_passed"] is False
    assert "landing rejected" in result["original_reason"]
    assert "原任務 FAIL" in capsys.readouterr().out


def test_exact_replay_of_failed_decision_keeps_nonzero_exit(tmp_path, capsys):
    run("roundtrip", tmp_path, fault="frame-reset")
    dst = tmp_path/"replayed"
    assert cli.main(["replay", str(tmp_path/"roundtrip"), "--output", str(dst)]) == 1
    result = read(dst/"summary.json")
    assert result["passed"] is result["original_run_passed"] is False
    assert result["compared_decisions"] == result["compared_setpoints"] + 1 > 1
    output = capsys.readouterr().out
    assert f'決策 {result["compared_decisions"]} 筆一致' in output
    assert "原任務 FAIL" in output and "決策終態 FAIL" in output


def test_telemetry_gap_keeps_launch_profile_and_timeline(tmp_path):
    result, rows = run("roundtrip", tmp_path, fault="brief-flow")
    assert result["passed"]
    gap = [r for r in rows if not r["flow_healthy_in_flight"]]
    assert len(gap) >= 6
    for a, b in zip(gap, gap[1:]):
        assert b["target_ned"][2] < a["target_ned"][2]
        assert b["last_output"]["velocity_ned"][2] < a["last_output"]["velocity_ned"][2] < 0.
        assert not b["recipe_record"]["input"]["advance"]
    folder = tmp_path/"roundtrip"
    info = metrics.metrics(folder)
    assert info["ff_withdrawals"] == 0 and info["unhealthy_flow_samples"] == len(gap)
    assert info["peak_ff_delta_m_s"] <= .020001
    timeline = list(metrics.timeline(folder, follow=True))
    assert "DONE" in timeline[-1] and any("光流融合" in line for line in timeline)
    assert len(timeline) < len(rows)/5
    assert any(line["phase"] == "MOVE_OUT" and line["last_s"]-line["from_s"] == pytest.approx(3)
               for line in info["phases"])


def test_set_compare_replay_integrity_and_exclusive_output(tmp_path, capsys):
    base, variant = tmp_path/"base", tmp_path/"variant"
    for folder, edits in [(base, []), (variant, ["--set", "actions.2.speed=.3"])]:
        assert not cli.main(["simulate", "custom", *edits, "--output", str(folder)])
        assert metrics.integrity(folder) == "mission hashes verified"
    assert cli.config_for("custom")["actions"][2]["speed"] == .4
    assert not cli.main(["compare", str(base), str(variant)])
    assert "actions.2.speed 0.4 → 0.3" in capsys.readouterr().out
    assert not cli.main(["replay", str(variant), "--output", str(tmp_path/"played")])
    replayed = read(tmp_path/"played/summary.json")
    assert replayed["passed"] and replayed["compared_setpoints"] == replayed["compared_decisions"]-1 > 100
    assert not cli.main(["report", str(base)])
    assert not cli.main(["monitor", str(base)])
    with pytest.raises(SystemExit):
        cli.main(["simulate", "roundtrip", "--output", str(base)])
    for name in ("config.json", "sources.json", "summary.json", "trace.jsonl"):
        path = base/name
        original = path.read_bytes()
        path.write_bytes(original+b" ")
        with pytest.raises(ValueError, match="changed"):
            metrics.metrics(base)
        path.write_bytes(original)
    (base/"manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="incomplete"):
        metrics.integrity(base)


def test_recorded_commands_are_reconstructed_even_without_manifest(tmp_path):
    result, rows = run("waypoints", tmp_path)
    assert result["passed"]
    cfg = cli.config_for("waypoints")
    replay = mission_replay.replay_trace
    assert replay(cfg, rows, tmp_path/"intact")["compared_setpoints"] > 600
    climb = next(r for r in rows if r["recipe_record"] and r["last_output"]["velocity_ned"])
    turn = next(r for r in rows if r["subphase"].startswith("ROTATE"))
    last = next(r for r in rows if r["recipe_record"] and r["recipe_record"]["land"])
    for name, obj, key, value in (
            ("velocity", climb["last_output"], "velocity_ned", None),
            ("yaw", turn["last_output"], "target_yaw", -1.),
            ("step", turn, "target_ned", [0., 0., -.3]),
            ("time", climb["last_output"], "t", 123.),
            ("format", climb, "reference_format", "legacy"),
            ("late", last, "last_output", climb["last_output"])):
        old = obj[key]
        obj[key] = value
        with pytest.raises(ValueError, match="output|receipt|after land"):
            replay(cfg, rows, tmp_path/name)
        obj[key] = old


def test_manifest_paths_cannot_escape_recording(tmp_path):
    run_dir = tmp_path/"run"
    run_dir.mkdir()
    (run_dir/"manifest.json").write_text(json.dumps({"../unknown": "0"*64}))
    with pytest.raises(ValueError):
        mission_log.verify(run_dir, [])


def test_live_monitor_can_start_during_sitl_initialisation(tmp_path, monkeypatch):
    # Simulate PX4 startup before mission/ exists, then a partial line being flushed.
    folder = tmp_path/"mission"
    def startup(_):
        if not folder.exists():
            folder.mkdir()
            (folder/"trace.jsonl").write_text('{"phase":"PRIME",')
        else:
            with (folder/"trace.jsonl").open("a") as trace:
                trace.write('"t":0.0}\n')
            (folder/"summary.json").write_text("{}")
    monkeypatch.setattr(metrics.time, "sleep", startup)
    lines = list(metrics.timeline(tmp_path, follow=True))
    assert len(lines) == 1 and "PRIME" in lines[0]


def test_metrics_separate_estimate_from_truth_and_physical_failure(tmp_path):
    run("roundtrip", tmp_path)
    folder = tmp_path/"roundtrip"
    (tmp_path/"summary.json").write_text(json.dumps(dict(
        verification="synthetic test", passed=False, reason="short residence",
        truth_holds={"home": {"joint_s": 2.98}}, truth_motion={"ascent_xy_drift_m": .02})))
    folder.rename(tmp_path/"mission")
    data = metrics.metrics(tmp_path)
    assert data["passed"] is False and data["reason"] == "short residence"
    assert data["truth_hold_s"] == {"home": 2.98}
    assert data["truth_ascent_drift_m"] == .02 and data["ascent_xy_drift_m"] == 0.


@pytest.mark.parametrize("phase,armed,confirmed,expected", [
    ("DONE", False, True, 16.75), ("ABORT", False, True, None),
    ("DONE", True, True, None), ("DONE", False, False, None),
])
def test_report_distinguishes_disarm_from_confirmed_landing(tmp_path, phase, armed, confirmed, expected):
    rows = [dict(t=1., phase="HOVER_POSITION"), dict(t=3., phase="LAND"),
            dict(t=19.6, phase="LAND", armed=False),
            dict(t=19.75, phase=phase, armed=armed, landed_disarmed=confirmed)]
    (tmp_path/"trace.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
    (tmp_path/"summary.json").write_text(json.dumps(dict(truth_motion={"land_to_disarm_s": 16.55})))
    data = metrics.metrics(tmp_path)
    assert data["land_to_disarm_s"] == 16.55
    assert data["land_to_confirmation_s"] == expected


def test_sih_report_includes_climb_before_first_decision(tmp_path):
    # SIH starts the recipe *after* the initial climb, unlike the board trace.
    rows = [dict(trace_format="sih-v1", t=t, phase="CLIMB", ground_z=1., pos_ned=[x, 0., z])
            for t, x, z in [(1, .02, .7), (2, .13, .79), (3, .03, .4)]]
    sample = dict(advance=True, home_ned=[0., 0., 1.])
    rows.append(dict(rows[-1], phase="RECIPE", t=4, recipe_record={"input": sample}))
    (tmp_path/"trace.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
    gaps = {"vehicle_gps_position": 125.}
    (tmp_path/"summary.json").write_text(json.dumps(dict(max_sensor_gap_ms=gaps)))
    data = metrics.metrics(tmp_path)
    assert data["initial_wait_s"] == 3.
    assert data["ascent_xy_drift_m"] == .13
    assert data["ascent_sag_m"] == pytest.approx(.09)
    assert data["max_sensor_gap_ms"] == gaps
    assert "h=0.30m" in next(metrics.timeline(tmp_path))


def test_report_distinguishes_transit_lag_from_hold_error(tmp_path):
    rows = [dict(phase="RECIPE", t=i, subphase=name, pos_ned=[1.2-error, 0., -.6],
                 target_ned=[1.2, 0., -.6])
            for i, (name, error) in enumerate([("MOVE_OUT", .46), ("HOLD_REMOTE", .14),
                                               ("HOLD_REMOTE", .01)])]
    (tmp_path/"trace.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
    (tmp_path/"summary.json").write_text('{"passed": true}')
    data = metrics.metrics(tmp_path)
    assert data["peak_xy_error_m"] == pytest.approx(.46)
    assert data["peak_xy_phase"] == "MOVE_OUT"
    assert data["peak_hold_xy_error_m"] == pytest.approx(.14)


def test_report_uses_logged_armed_modes_even_if_heartbeat_missed_descend(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import numpy as np
    run("roundtrip", tmp_path)
    folder = tmp_path/"mission"
    (tmp_path/"roundtrip").rename(folder)
    meta = tmp_path/"summary.json"
    meta.write_text('{"passed": false, "reason": "optical flow loss"}')
    native = tmp_path/"flight.ulg"
    native.write_bytes(b"fixture")
    mission_log.manifest(tmp_path, [meta, native, *folder.iterdir()])
    status = dict(arming_state=np.array([1, 2, 2, 2, 2, 2, 1]), nav_state=np.array([4, 14, 18, 12, 12, 18, 14]),
                  failsafe=np.array([0, 0, 0, 1, 1, 0, 0]))
    log = SimpleNamespace(file_corruption=False, dropouts=[], get_dataset=lambda name: SimpleNamespace(data=status))
    monkeypatch.setitem(sys.modules, "pyulog", SimpleNamespace(ULog=lambda *a, **k: log))
    info = metrics.metrics(tmp_path)
    assert info["passed"] is False and info["px4_failsafe"] is True
    assert info["px4_armed_modes"] == "OFFBOARD → AUTO_LAND → DESCEND → AUTO_LAND"
    log.dropouts.append(1)
    assert metrics.metrics(tmp_path)["px4_failsafe"] is None
    log.dropouts.clear()
    del status["failsafe"]
    partial = metrics.metrics(tmp_path)
    assert partial["px4_failsafe"] is None and partial["px4_armed_modes"] == "incomplete ULog"
    assert partial["passed"] is False
    native.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        metrics.metrics(tmp_path)
