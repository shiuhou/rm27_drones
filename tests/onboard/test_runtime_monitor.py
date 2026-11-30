"""Production monitor subprocess checks with bounded loopback-only inputs."""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "onboard/python"))
from monitor import runtime_health, sample_health
from telemetry import mav
from runtime_contracts import contract_from_dict


@pytest.fixture
def recorded_monitor(tmp_path, request):
    config = json.loads((ROOT / "configs/rk3576/monitor.json").read_text())
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
        peer.bind(("127.0.0.1", 0))
        peer.settimeout(.03)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", 0))
            address = probe.getsockname()
        config.update(camera=None, duration_s=20, status_interval_s=.25,
                      telemetry=dict(bind=address, peer=peer.getsockname(), system=22, ttl_s=.5))
        if getattr(request, "param", None) == "timesync_reset":
            config["telemetry"].update(allow_tx=["TIMESYNC"], timesync=dict(
                request_interval_s=.05, max_rtt_s=.04, valid_for_s=3.,
                source_quantum_ns=1000, max_rate_error_ppm=1000))
        config_path = tmp_path / "monitor.json"
        config_path.write_text(json.dumps(config))
        out = tmp_path / "run"
        executable = os.environ.get("RM27_TEST_MONITOR")
        command = [executable] if executable else [sys.executable, "-IB", str(ROOT / "onboard/python/monitor.py")]
        arguments = ["run", "--runtime-record", "--config", str(config_path), "--out", str(out)]
        if getattr(request, "param", None) == "malformed_vio":
            vio_path = tmp_path / "vio.json"
            vio_path.write_text('{"unexpected": "not a typed VIOState"}')
            arguments += ["--vio-state", str(vio_path)]
        process = subprocess.Popen(command + arguments, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True)
        encoder = mav.MAVLink(None, srcSystem=22, srcComponent=1)
        heartbeat = mav.MAVLink_heartbeat_message(2, mav.MAV_AUTOPILOT_PX4, 0, 0, 0, 3).pack(encoder)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                peer.sendto(heartbeat, address)
                if process.poll() is not None:
                    pytest.fail(process.stderr.read())
                path = out / "status.json"
                if path.exists() and json.loads(path.read_text()).get("phase") == "RUNNING":
                    break
                time.sleep(.025)
            else:
                pytest.fail("Runtime monitor did not accept heartbeat within five seconds")
            yield process, peer, out, command
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGCONT)
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
            process.stderr.close()


def cli(command, operation, out):
    result = subprocess.run(command + [operation, "--out", str(out)], capture_output=True,
                            text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_recorded_runtime_loopback_health_receive_only_and_replay(recorded_monitor):
    process, peer, out, command = recorded_monitor
    state = cli(command, "status", out)
    modules = state["system_health"]["modules"]
    assert modules["monitor"]["state"] == "LIVE"
    for name in ("camera", "perception", "tracking", "navigation", "policy", "vio"):
        assert modules[name]["state"] == "NOT_CONFIGURED"
    assert modules["runtime_recording"]["state"] == "LIVE"
    assert state["telemetry"]["sent"] == 0
    assert contract_from_dict(state["runtime"]["observation"]).validity_mask["telemetry"]
    with pytest.raises(socket.timeout):
        peer.recvfrom(2048)
    # Let the real heartbeat TTL expire while the supervisor keeps evaluating.
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        stale = cli(command, "status", out)
        if stale["telemetry"]["link"] == "STALE":
            break
        time.sleep(.05)
    assert stale["system_health"]["modules"]["telemetry"]["state"] == "STALE"
    assert stale["telemetry"]["sent"] == 0
    cli(command, "stop", out)
    process.wait(timeout=4)
    assert process.returncode == 0
    stopped = cli(command, "status", out)
    assert stopped["phase"] == "STOPPED"
    assert not any(contract_from_dict(stopped["runtime"]["observation"]).validity_mask.values())
    assert contract_from_dict(stopped["runtime"]["arbitration"]).selected_source is None
    manifest = json.loads((out / "runtime-events-manifest.json").read_text())
    assert manifest["complete"] and 0 < manifest["event_count"] <= 10000
    assert manifest["bytes"] <= 16 * 1024 * 1024
    before = {path.name: path.read_bytes() for path in out.iterdir() if path.is_file()}
    first = cli(command, "replay-events", out)
    assert first == cli(command, "replay-events", out)
    assert first
    assert before == {path.name: path.read_bytes() for path in out.iterdir() if path.is_file()}


@pytest.mark.parametrize("recorded_monitor", ["timesync_reset"], indirect=True)
def test_system_time_reset_clears_mapped_vehicle_when_no_new_pose_arrives(recorded_monitor):
    process, peer, out, command = recorded_monitor
    address = tuple(json.loads((out / "effective-config.json").read_text())["telemetry"]["bind"])
    encoder = mav.MAVLink(None, srcSystem=22, srcComponent=1)
    parser = mav.MAVLink(None)
    peer.settimeout(.005)
    origin = time.monotonic_ns() - 2_000_000_000
    flags = (mav.ESTIMATOR_ATTITUDE | mav.ESTIMATOR_VELOCITY_HORIZ | mav.ESTIMATOR_VELOCITY_VERT |
             mav.ESTIMATOR_POS_HORIZ_REL | mav.ESTIMATOR_POS_VERT_ABS | mav.ESTIMATOR_PRED_POS_HORIZ_REL)

    def send(message):
        peer.sendto(message.pack(encoder), address)
        encoder.seq = (encoder.seq + 1) & 255

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        boot_ns = time.monotonic_ns() - origin
        sample_us = (boot_ns - 30_000_000) // 1000
        send(mav.MAVLink_heartbeat_message(2, mav.MAV_AUTOPILOT_PX4, 0, 0, 0, 3))
        send(mav.MAVLink_system_time_message(0, boot_ns // 1_000_000))
        send(mav.MAVLink_odometry_message(sample_us, mav.MAV_FRAME_LOCAL_NED, mav.MAV_FRAME_LOCAL_NED,
            1., 2., -1., [1., 0., 0., 0.], 0., 0., 0., 0., 0., 0.,
            [float("nan")] * 21, [float("nan")] * 21, 0, mav.MAV_ESTIMATOR_TYPE_AUTOPILOT, 0))
        send(mav.MAVLink_estimator_status_message(sample_us, flags, 0., 0., 0., 0., 0., 0., .1, .1))
        try:
            data, _ = peer.recvfrom(2048)
        except socket.timeout:
            pass
        else:
            for message in parser.parse_buffer(data) or ():
                if message.get_type() == "TIMESYNC" and message.tc1 == 0:
                    send(mav.MAVLink_timesync_message(time.monotonic_ns() - origin, message.ts1))
        state = json.loads((out / "status.json").read_text())
        if state["runtime"]["observation"]["validity_mask"]["vehicle"]:
            break
        assert process.poll() is None
    else:
        pytest.fail("Loopback monitor did not establish a mapped vehicle within five seconds")
    previous = contract_from_dict(state["runtime"]["combined_state"]).vehicle.value
    assert previous.stamp.mapping is not None and previous.source.epoch == 0
    send(mav.MAVLink_system_time_message(0, 1))
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        send(mav.MAVLink_heartbeat_message(2, mav.MAV_AUTOPILOT_PX4, 0, 0, 0, 3))
        state = json.loads((out / "status.json").read_text())
        if state["telemetry"]["epoch"] == 1:
            break
        time.sleep(.01)
    assert state["telemetry"]["epoch"] == 1 and state["telemetry"]["link"] == "LIVE"
    assert state["telemetry"]["fields"]["ODOMETRY"]["fc_boot_us"] is None
    combined = contract_from_dict(state["runtime"]["combined_state"])
    assert combined.stamp.timestamp_ns < previous.stamp.mapping.expires_host_ns
    assert combined.vehicle.value is None and not state["runtime"]["observation"]["validity_mask"]["vehicle"]
    cli(command, "stop", out)
    process.wait(timeout=4)
    assert process.returncode == 0
    assert cli(command, "replay-events", out)["derived_recomputed"]


def test_runtime_status_on_stalled_process_is_read_only(recorded_monitor):
    process, _, out, command = recorded_monitor
    process.send_signal(signal.SIGSTOP)
    time.sleep(3.1)
    before = {path.name: path.read_bytes() for path in out.iterdir() if path.is_file()}
    state = cli(command, "status", out)
    assert state["phase"] == "DEGRADED"
    assert state["system_health"]["modules"]["monitor"]["state"] == "STALE"
    assert state["telemetry"]["link"] == "STALE"
    assert not any(contract_from_dict(state["runtime"]["observation"]).validity_mask.values())
    assert not state["runtime"]["cache"]["valid"]
    assert before == {path.name: path.read_bytes() for path in out.iterdir() if path.is_file()}


def test_runtime_module_availability_does_not_follow_target_lost():
    now = 10_000_000_000
    state = dict(phase="RUNNING", vision_health="LIVE",
                 vision=dict(last_received_ns=now, result=dict(state="LOST", kind="none")))
    sample_health(state, now_ns=now, clock_epoch="boot", vision_configured=True,
                  vision_available=True, telemetry_configured=False, telemetry_available=False,
                  status_interval_s=.25, telemetry_ttl_s=.5)
    runtime_health(state, now_ns=now, clock_epoch="boot", configured=True, recording=True)
    modules = state["system_health"]["modules"]
    for name in ("camera", "perception", "tracking", "state_builder", "observation_builder", "runtime_recording"):
        assert modules[name]["state"] == "LIVE"
    assert modules["navigation"]["state"] == modules["policy"]["state"] == "NOT_CONFIGURED"
    assert state["vision"]["result"]["state"] == "LOST"


@pytest.mark.parametrize("failure", ["dead", "foreign_boot"])
def test_runtime_status_invalidates_unavailable_cache(recorded_monitor, failure):
    process, _, out, command = recorded_monitor
    process.kill()
    process.wait(timeout=3)
    if failure == "foreign_boot":
        path = out / "status.json"
        recorded = json.loads(path.read_text())
        recorded["system_health"]["clock_epoch"] = "foreign-host-boot"
        path.write_text(json.dumps(recorded))
    before = {path.name: path.read_bytes() for path in out.iterdir() if path.is_file()}
    state = cli(command, "status", out)
    assert state["phase"] == "FAILED"
    assert not state["runtime"]["cache"]["valid"]
    assert not any(contract_from_dict(state["runtime"]["observation"]).validity_mask.values())
    assert before == {path.name: path.read_bytes() for path in out.iterdir() if path.is_file()}


@pytest.mark.parametrize("recorded_monitor", ["malformed_vio"], indirect=True)
def test_runtime_malformed_vio_is_isolated_from_heartbeat(recorded_monitor):
    process, peer, out, command = recorded_monitor
    state = cli(command, "status", out)
    assert process.poll() is None
    assert state["telemetry"]["link"] == "LIVE"
    assert state["system_health"]["modules"]["monitor"]["state"] == "LIVE"
    assert state["system_health"]["modules"]["vio"]["state"] == "FAILED"
    assert state["vio_input_error"] == "VIO input requires VIOState"
    observed = contract_from_dict(state["runtime"]["observation"])
    assert observed.validity_mask["telemetry"] and not observed.validity_mask["estimator"]
    assert state["telemetry"]["sent"] == 0
    with pytest.raises(socket.timeout):
        peer.recvfrom(2048)
