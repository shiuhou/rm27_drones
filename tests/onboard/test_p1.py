"""Behavior checks for the monitor's real UDP boundary and detector adapter."""
from copy import deepcopy
from dataclasses import asdict
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "onboard/python"),
                str(ROOT / "components/rm27_tracking_rk3576/src")]
from rm27_tracking.pipeline import Frame
from telemetry import Telemetry, mav
from monitor import module_health, refresh_health, sample_health
from vision import Detector


def heartbeat():
    return mav.MAVLink_heartbeat_message(2, mav.MAV_AUTOPILOT_PX4, 0, 0, 0, 3)


def unused_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()


def test_actual_udp_egress_is_allowlisted():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
        peer.bind(("127.0.0.1", 0))
        peer.settimeout(.03)
        command = mav.MAVLink_command_long_message(22, 1, 400, 0, 1, 0, 0, 0, 0, 0, 0)
        with Telemetry(bind=unused_port(), peer=peer.getsockname(), system=22) as monitor:
            assert not monitor.send(heartbeat())
            assert not monitor.send(command)
            with pytest.raises(socket.timeout):
                peer.recvfrom(2048)
        with Telemetry(bind=unused_port(), peer=peer.getsockname(), system=22,
                       allow_tx=["HEARTBEAT", "TIMESYNC"]) as monitor:
            assert not monitor.send(command)
            assert not monitor.send(b"arbitrary")
            with pytest.raises(socket.timeout):
                peer.recvfrom(2048)
            assert monitor.send(heartbeat())
            wire, _ = peer.recvfrom(2048)
            assert [msg.get_type() for msg in mav.MAVLink(None).parse_buffer(wire)] == ["HEARTBEAT"]
            assert monitor.send(mav.MAVLink_timesync_message(0, 1))
            wire, _ = peer.recvfrom(2048)
            assert [msg.get_type() for msg in mav.MAVLink(None).parse_buffer(wire)] == ["TIMESYNC"]
            with pytest.raises(socket.timeout):
                peer.recvfrom(2048)


def test_real_udp_peer_filter_and_freshness():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
        peer.bind(("127.0.0.1", 0))
        address = unused_port()
        with Telemetry(bind=address, peer=peer.getsockname(), system=22, ttl_s=.08) as monitor:
            encoder = mav.MAVLink(None, srcSystem=22, srcComponent=1)
            attitude = mav.MAVLink_attitude_message(1024, .1, .2, .3, 0, 0, 0)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as stray:
                stray.sendto(heartbeat().pack(encoder), address)
            monitor.poll()
            assert monitor.status()["received"] == 0
            peer.sendto(heartbeat().pack(encoder), address)
            peer.sendto(attitude.pack(encoder), address)
            monitor.poll()
            assert monitor.status()["fields"]["ATTITUDE"]["valid"]
            assert not monitor.status()["fields"]["LOCAL_POSITION_NED"]["valid"]
            time.sleep(.1)
            assert monitor.status()["link"] == "STALE"
            assert monitor.status()["fields"]["ATTITUDE"]["values"] is None
            peer.sendto(heartbeat().pack(encoder), address)
            monitor.poll()
            assert monitor.status()["epoch"] == 1
            assert not monitor.status()["fields"]["ATTITUDE"]["valid"]


@pytest.mark.skipif("RM27_TEST_DETECTOR" not in os.environ, reason="requires built detector")
def test_green_worker_observation_lost_and_reacquired():
    binary = Path(os.environ["RM27_TEST_DETECTOR"])
    image = np.zeros((1080, 1920, 3), dtype=np.uint8)
    kinds, states = [], []
    with Detector(binary, ROOT / "configs/rk3576/green.conf", 2) as detector:
        for sequence in range(24):
            image.fill(0)
            if sequence < 8 or sequence >= 16:
                cv2.circle(image, (950 if sequence < 8 else 1000, 540), 7, (3, 255, 3), -1)
            stamp = (sequence + 1) * 33_333_000
            frame = Frame(sequence, image, stamp, "fixture", "test", stamp)
            result = detector(frame, image)
            kinds.append(result["kind"])
            states.append(result["state"])
            if result["kind"] == "measured":
                assert result["center_px"] == [950 if sequence < 8 else 1000, 540]
        assert "measured" in kinds[:8]
        assert "LOST" in states[8:16]
        assert "measured" in kinds[16:]


@pytest.mark.skipif("RM27_TEST_DETECTOR" not in os.environ, reason="requires built detector")
def test_detector_timeout_reaps_stalled_worker():
    binary = Path(os.environ["RM27_TEST_DETECTOR"])
    image = np.zeros((1080, 1920, 3), dtype=np.uint8)
    with Detector(binary, ROOT / "configs/rk3576/green.conf", .1) as detector:
        detector.process.send_signal(signal.SIGSTOP)
        with pytest.raises(TimeoutError, match="green detector"):
            detector(Frame(0, image, 1000, "fixture", "test", 1000), image)
    assert detector.process.returncode == -signal.SIGKILL


# Passive health diagnostics use explicit local time and loopback traffic only.
def health_state(now_ns=10_000_000_000):
    state = {
        "phase": "RUNNING", "vision_health": "LIVE",
        "vision": {"last_received_ns": now_ns, "sequence": 7,
                   "stream_epoch": "fixture", "result": {"kind": "missing"}},
        "telemetry": {"link": "LIVE", "heartbeat_received_monotonic_ns": now_ns,
                      "heartbeat_age_s": 0.0,
                      "fields": {"ATTITUDE": {"valid": True, "values": {"roll": 0.1},
                                              "received_monotonic_ns": now_ns}}},
    }
    sample_health(state, now_ns=now_ns, clock_epoch="boot-a", vision_configured=True,
                  vision_available=True, telemetry_configured=True, telemetry_available=True,
                  status_interval_s=0.25, telemetry_ttl_s=3.0)
    return state


@pytest.mark.parametrize("updates, expected", [
    ({"configured": False, "available": False, "last_update_ns": None}, "NOT_CONFIGURED"),
    ({"last_update_ns": None}, "STARTING"),
    ({}, "LIVE"),
    ({"now_ns": 13_000_000_000}, "STALE"),
    ({"available": False}, "STALE"),
    ({"stopped": True, "available": False}, "STOPPED"),
    ({"error": "worker exited 1", "available": False}, "FAILED"),
    ({"last_update_ns": 11_000_000_000}, "FAILED"),
    ({"update_clock_epoch": "another-boot"}, "FAILED"),
])
def test_passive_module_health_states(updates, expected):
    values = dict(now_ns=10_000_000_000, configured=True, available=True,
                  last_update_ns=10_000_000_000, semantics="input_frame_receipt",
                  ttl_s=3.0, clock_epoch="boot-a")
    values.update(updates)
    health = module_health(**values)
    assert health.state == expected
    json.dumps(asdict(health), allow_nan=False)
    if expected == "FAILED" and "error" not in updates:
        assert health.age_s is None
        assert health.error


@pytest.mark.parametrize("key, value", [
    ("now_ns", -1), ("now_ns", True), ("now_ns", 1.5),
    ("last_update_ns", -1), ("last_update_ns", True),
    ("ttl_s", 0), ("ttl_s", float("nan")), ("ttl_s", float("inf")), ("ttl_s", True),
])
def test_passive_health_rejects_invalid_time_values(key, value):
    values = dict(now_ns=10, configured=True, available=True, last_update_ns=9,
                  semantics="input_frame_receipt", ttl_s=3, clock_epoch="boot-a")
    values[key] = value
    with pytest.raises(ValueError):
        module_health(**values)


def test_passive_health_schema_and_deterministic_snapshot_reevaluation():
    original = health_state()
    snapshot = original["system_health"]
    assert snapshot["schema_version"] == 1
    assert snapshot["clock_domain"] == "linux_monotonic"
    assert snapshot["modules"]["vision"]["state"] == "LIVE"
    assert snapshot["modules"]["vision"]["update_semantics"] == "input_frame_receipt"
    decoded = json.loads(json.dumps(original, allow_nan=False))
    first, second = deepcopy(decoded), deepcopy(decoded)
    for state in (first, second):
        refresh_health(state, now_ns=11_000_000_000, clock_epoch="boot-a", runtime_available=True)
    assert first == second
    for key in ("last_received_ns", "sequence", "stream_epoch", "result"):
        assert first["vision"][key] == original["vision"][key]
    assert first["vision"]["age_s"] == 1
    assert first["system_health"]["modules"]["vision"]["age_s"] == 1
    assert original["system_health"]["evaluated_monotonic_ns"] == 10_000_000_000


def test_passive_health_expired_publication_invalidates_cached_data():
    state = health_state()
    refresh_health(state, now_ns=13_000_000_000, clock_epoch="boot-a", runtime_available=True)
    assert state["phase"] == "DEGRADED"
    assert state["system_health"]["modules"]["monitor"]["state"] == "STALE"
    assert state["vision"]["result"] is None
    assert state["telemetry"]["link"] == "STALE"
    assert not state["telemetry"]["fields"]["ATTITUDE"]["valid"]


def test_passive_health_field_age_is_independent_of_heartbeat():
    state = health_state()
    state["telemetry"]["fields"]["ATTITUDE"]["received_monotonic_ns"] = 7_500_000_000
    refresh_health(state, now_ns=11_000_000_000, clock_epoch="boot-a", runtime_available=True)
    assert state["telemetry"]["link"] == "LIVE"
    assert state["telemetry"]["heartbeat_age_s"] == 1
    field = state["telemetry"]["fields"]["ATTITUDE"]
    assert field["age_s"] == 3.5
    assert not field["valid"] and field["values"] is None


def test_passive_health_rejects_different_boot_without_subtracting_clocks():
    state = health_state()
    refresh_health(state, now_ns=20_000_000_000, clock_epoch="boot-b", runtime_available=True)
    assert state["phase"] == "FAILED"
    assert "different host boot" in state["error"]
    for module in state["system_health"]["modules"].values():
        assert module["state"] == "FAILED"
        assert module["age_s"] is None
        assert module["update_clock_epoch"] == "boot-a"


def test_passive_health_schema_mismatch_and_legacy_snapshot():
    state = health_state()
    state["system_health"]["schema_version"] = 2
    with pytest.raises(ValueError, match="unsupported"):
        refresh_health(state, now_ns=11_000_000_000, clock_epoch="boot-a", runtime_available=True)
    legacy = {"phase": "STOPPED"}
    refresh_health(legacy, now_ns=11_000_000_000, clock_epoch="boot-a", runtime_available=False)
    assert legacy == {"phase": "STOPPED"}


@pytest.fixture
def passive_monitor(tmp_path):
    """Run the production supervisor using a local fixture peer and no camera."""
    config = json.loads((ROOT / "configs/rk3576/monitor.json").read_text())
    peer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    peer.bind(("127.0.0.1", 0))
    peer.settimeout(0.03)
    bind = unused_port()
    config.update(duration_s=20, status_interval_s=0.25, camera=None,
                  telemetry={"bind": bind, "peer": peer.getsockname(), "system": 22, "ttl_s": 0.5})
    config_path = tmp_path / "monitor.json"
    config_path.write_text(json.dumps(config))
    out = tmp_path / "run"
    installed_cli = os.environ.get("RM27_TEST_MONITOR")
    command = [installed_cli] if installed_cli else [
        sys.executable, "-IB", str(ROOT / "onboard/python/monitor.py")]
    process = subprocess.Popen(command + ["run", "--config", str(config_path), "--out", str(out)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    encoder = mav.MAVLink(None, srcSystem=22, srcComponent=1)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            peer.sendto(heartbeat().pack(encoder), bind)
            path = out / "status.json"
            if path.exists() and json.loads(path.read_text())["phase"] == "RUNNING":
                break
            assert process.poll() is None, process.stderr.read()
            time.sleep(0.025)
        else:
            pytest.fail("passive monitor did not receive loopback heartbeat within 5 seconds")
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
        peer.close()


def test_passive_runtime_status_stop_and_receive_only(passive_monitor):
    process, peer, out, command = passive_monitor
    result = subprocess.run(command + ["status", "--out", str(out)], check=True,
                            capture_output=True, text=True)
    state = json.loads(result.stdout)
    assert state["system_health"]["modules"]["monitor"]["state"] == "LIVE"
    assert state["system_health"]["modules"]["vision"]["state"] == "NOT_CONFIGURED"
    assert state["telemetry"]["heartbeat_received_monotonic_ns"] is not None
    assert state["telemetry"]["sent"] == 0
    with pytest.raises(socket.timeout):
        peer.recvfrom(2048)
    subprocess.run(command + ["stop", "--out", str(out)], check=True, capture_output=True)
    process.wait(timeout=4)
    assert process.returncode == 0
    stopped = subprocess.run(command + ["status", "--out", str(out)], check=True,
                             capture_output=True, text=True)
    state = json.loads(stopped.stdout)
    assert state["phase"] == "STOPPED" and state["passed"]
    assert state["system_health"]["modules"]["monitor"]["state"] == "STOPPED"
    assert state["system_health"]["modules"]["telemetry"]["state"] == "STOPPED"
    samples = [json.loads(line) for line in (out / "samples.jsonl").read_text().splitlines()]
    assert 1 <= len(samples) <= 81
    assert all(b["elapsed_s"] - a["elapsed_s"] >= 0.25 for a, b in zip(samples, samples[1:]))
    assert all(item["system_health"]["schema_version"] == 1 for item in samples)


def test_passive_runtime_detects_alive_but_stalled_parent(passive_monitor):
    process, _, out, command = passive_monitor
    process.send_signal(signal.SIGSTOP)
    # Wait for the actual publication TTL, without changing persisted timestamps.
    time.sleep(3.1)
    status_before = (out / "status.json").read_bytes()
    samples_before = (out / "samples.jsonl").read_bytes()
    result = subprocess.run(command + ["status", "--out", str(out)], check=True,
                            capture_output=True, text=True)
    state = json.loads(result.stdout)
    assert process.poll() is None
    assert state["phase"] == "DEGRADED"
    assert state["system_health"]["modules"]["monitor"]["state"] == "STALE"
    assert state["telemetry"]["link"] == "STALE"
    assert (out / "status.json").read_bytes() == status_before
    assert (out / "samples.jsonl").read_bytes() == samples_before


def test_passive_runtime_invalidates_crashed_parent_without_rewriting_evidence(passive_monitor):
    process, _, out, command = passive_monitor
    process.kill()
    process.wait(timeout=3)
    status_before = (out / "status.json").read_bytes()
    samples_before = (out / "samples.jsonl").read_bytes()
    result = subprocess.run(command + ["status", "--out", str(out)], check=True,
                            capture_output=True, text=True)
    state = json.loads(result.stdout)
    assert state["phase"] == "FAILED"
    assert state["system_health"]["modules"]["monitor"]["state"] == "FAILED"
    assert state["telemetry"]["link"] == "STALE"
    assert (out / "status.json").read_bytes() == status_before
    assert (out / "samples.jsonl").read_bytes() == samples_before


@pytest.mark.parametrize("identity_change", ["boot", "pid_start"])
def test_passive_runtime_rejects_foreign_process_identity(passive_monitor, tmp_path, identity_change):
    process, _, out, command = passive_monitor
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    state = json.loads((out / "status.json").read_text())
    if identity_change == "boot":
        state["system_health"]["clock_epoch"] = "foreign-boot"
        for module in state["system_health"]["modules"].values():
            module["update_clock_epoch"] = "foreign-boot"
    else:
        state["pid_start_ticks"] += 1
    (foreign / "status.json").write_text(json.dumps(state))
    stopped = subprocess.run(command + ["stop", "--out", str(foreign)], capture_output=True, text=True)
    assert stopped.returncode != 0
    assert process.poll() is None
    result = subprocess.run(command + ["status", "--out", str(foreign)], check=True,
                            capture_output=True, text=True)
    view = json.loads(result.stdout)
    assert view["phase"] == "FAILED"
    assert view["system_health"]["modules"]["monitor"]["state"] == "FAILED"



def test_passive_health_source_expiration_degrades_fresh_parent():
    state = health_state()
    state["system_health"]["modules"]["telemetry"]["freshness_limit_s"] = 0.5
    refresh_health(state, now_ns=10_600_000_000, clock_epoch="boot-a", runtime_available=True)
    assert state["system_health"]["modules"]["monitor"]["state"] == "LIVE"
    assert state["system_health"]["modules"]["vision"]["state"] == "LIVE"
    assert state["system_health"]["modules"]["telemetry"]["state"] == "STALE"
    assert state["phase"] == "DEGRADED"
    assert state["telemetry"]["link"] == "STALE"
    assert state["vision"]["result"] is not None


def test_passive_telemetry_rejects_future_receipts(monkeypatch):
    receiver = Telemetry(bind=("127.0.0.1", 12000), peer=("127.0.0.1", 12001), system=22)
    encoder = mav.MAVLink(None, srcSystem=22, srcComponent=1)
    decoded = mav.MAVLink(None).parse_buffer(heartbeat().pack(encoder))[0]
    receiver.observe(decoded, 11_000_000_000)
    monkeypatch.setattr("telemetry.time.monotonic_ns", lambda: 10_000_000_000)
    status = receiver.status()
    assert status["heartbeat_received_monotonic_ns"] == 11_000_000_000
    assert status["link"] == "STALE"
    assert all(not field["valid"] for field in status["fields"].values())


def timesync_policy():
    return dict(request_interval_s=.2, max_rtt_s=.01, valid_for_s=.5,
                source_quantum_ns=1000, max_rate_error_ppm=100)


def test_timesync_matches_real_udp_peer_and_preserves_exchange_bound(monkeypatch):
    now = [10_000_000_000]
    monkeypatch.setattr("telemetry.time.monotonic_ns", lambda: now[0])
    encoder = mav.MAVLink(None, srcSystem=22, srcComponent=1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
        peer.bind(("127.0.0.1", 0))
        peer.settimeout(.02)
        address = unused_port()
        with Telemetry(bind=address, peer=peer.getsockname(), system=22,
                       allow_tx=["TIMESYNC"], timesync=timesync_policy()) as monitor:
            peer.sendto(heartbeat().pack(encoder), address)
            for sample in range(3):
                h0 = 10_000_000_000 + sample * 200_000_000
                now[0] = h0
                monitor.poll()
                packet, _ = peer.recvfrom(2048)
                request = mav.MAVLink(None).parse_buffer(packet)[0]
                assert request.get_type() == "TIMESYNC"
                assert (request.tc1, request.ts1) == (0, h0)
                monitor.poll()
                with pytest.raises(socket.timeout):
                    peer.recvfrom(2048)
                now[0] += 2_000_000
                reply = mav.MAVLink_timesync_message(h0 + 1_000_000 - 5_000_000_000, h0)
                if sample == 0:
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as stray:
                        stray.sendto(reply.pack(encoder), address)
                    other = mav.MAVLink(None, srcSystem=23, srcComponent=1)
                    peer.sendto(reply.pack(other), address)
                    peer.sendto(mav.MAVLink_timesync_message(reply.tc1, h0 + 1).pack(encoder), address)
                    monitor.poll()
                    assert monitor.status()["clock_sync"]["pending_h0_ns"] == h0
                    assert monitor.rejected == 2
                peer.sendto(reply.pack(encoder), address)
                monitor.poll()
                state = monitor.status()["clock_sync"]
                assert state["accepted_samples"] == sample + 1
                assert state["state"] == ("VALID" if sample == 2 else "NOT_INITIALIZED")
            assert state["revision"] == 3
            assert (state["h0_ns"], state["fc_ns"], state["h2_ns"]) == (h0, reply.tc1, now[0])
            assert state["offset_lower_ns"] == 5_000_000_000 - 1_000_000 - 1000
            assert state["offset_upper_ns"] == 5_000_000_000 + 1_000_000 + 1000
            assert monitor.sent == state["request_count"] == 3
            assert state["pending_h0_ns"] is None
            peer.sendto(reply.pack(encoder), address)
            monitor.poll()
            assert monitor.status()["clock_sync"]["revision"] == 3
            assert monitor.status()["clock_sync"]["rejected_samples"] == 2
            now[0] = state["expires_host_ns"]
            assert monitor.status()["clock_sync"]["state"] == "STALE"
            monitor.reset_epoch()
            state = monitor.status()["clock_sync"]
            assert state["source_epoch"] == 1 and state["accepted_samples"] == 0
            assert "fc_ns" not in state and state["pending_h0_ns"] is None


def test_timesync_bounded_timeout_inconsistency_and_clock_reset():
    from timesync import ClockSync

    sync = ClockSync(timesync_policy())
    sent = []

    def send(stamp):
        sent.append(stamp)
        return True

    sync.poll(1_000_000_000, False, send)
    assert sent == []
    sync.poll(1_000_000_000, True, send)
    sync.poll(1_011_000_000, True, send)
    assert sync.pending is None and sent == [1_000_000_000]
    assert not sync.observe(500_000_000, 1_000_000_000, 1_011_000_000)
    for h0 in (1_200_000_000, 1_400_000_000, 1_600_000_000):
        sync.poll(h0, True, send)
        assert sync.observe(h0 - 500_000_000, h0, h0 + 1_000_000)
    assert sync.status(h0 + 1_000_000, True)["state"] == "VALID"
    sync.poll(1_800_000_000, True, send)
    assert not sync.observe(1_600_000_000, 1_800_000_000, 1_801_000_000)
    assert sync.status(1_801_000_000, True)["reason"] == "offset_interval_inconsistent"
    assert sync.proof is None and sync.accepted_samples == 0
    for h0 in (2_000_000_000, 2_200_000_000, 2_400_000_000):
        sync.poll(h0, True, send)
        assert sync.observe(h0 - 500_000_000, h0, h0 + 1_000_000)
    sync.poll(2_600_000_000, True, send)
    assert not sync.observe(1_000_000_000, 2_600_000_000, 2_601_000_000)
    assert sync.status(2_601_000_000, True)["reason"] == "source_clock_reversed"
    sync.reset(1)
    sync.poll(2_000_000_000, True, send)
    assert sync.status(2_000_000_000, True)["reason"] == "host_clock_reversed"
    assert sync.pending is None  # No reuse of an old request token after reset.
    # Adjacent overlap alone is insufficient: all three exchanges must have
    # one feasible offset history under the declared rate-error allowance.
    sync = ClockSync({**timesync_policy(), "source_quantum_ns": 0, "max_rate_error_ppm": 0})
    for index, lower in enumerate((500_000_000, 509_000_000, 518_000_000)):
        h0 = 3_000_000_000 + index * 200_000_000
        sync.poll(h0, True, send)
        assert sync.observe(h0 - lower, h0, h0 + 10_000_000) is (index < 2)
    assert sync.status(h0 + 10_000_000, True)["reason"] == "offset_interval_inconsistent"

    # Expiry revokes qualification without forgetting the continuity anchor.
    # Resuming the same clock needs three new replies, not just one.
    sync = ClockSync(timesync_policy())
    for h0 in (3_000_000_000, 3_200_000_000, 3_400_000_000):
        sync.poll(h0, True, send)
        assert sync.observe(h0 - 500_000_000, h0, h0 + 1_000_000)
    previous = dict(sync.proof)
    sync.poll(5_000_000_000, True, send)
    assert sync.state == "STALE" and sync.accepted_samples == 0 and sync.proof == previous
    assert sync.observe(4_500_000_000, 5_000_000_000, 5_001_000_000)
    assert sync.state == "NOT_INITIALIZED" and sync.accepted_samples == 1
    for count, h0 in enumerate((5_200_000_000, 5_400_000_000), start=2):
        sync.poll(h0, True, send)
        assert sync.observe(h0 - 500_000_000, h0, h0 + 1_000_000)
        assert sync.accepted_samples == count
    assert sync.state == "VALID" and sync.source_epoch == 0


def test_timesync_policy_requires_explicit_tx_and_complete_assumptions():
    settings = dict(bind=("127.0.0.1", 12000), peer=("127.0.0.1", 12001), system=22)
    with pytest.raises(ValueError, match="transmit permission"):
        Telemetry(**settings, timesync=timesync_policy())
    for policy in ({}, {**timesync_policy(), "max_rate_error_ppm": float("nan")},
                   {**timesync_policy(), "max_rtt_s": .3},
                   {**timesync_policy(), "source_quantum_ns": 1.5}):
        with pytest.raises(ValueError):
            Telemetry(**settings, allow_tx=["TIMESYNC"], timesync=policy)
    receiver = Telemetry(**settings, allow_tx=["TIMESYNC"])
    assert receiver.clock_sync is None
    assert receiver.status()["clock_sync"] is None


@pytest.mark.parametrize("discontinuous_fc_ns,new_offset_ns", [
    (2_200_000_000, 8_400_000_000),
    (2_500_000_000, 8_100_000_000),
], ids=["source-clock-reversed", "offset-history-inconsistent"])
@pytest.mark.parametrize("gap_ns", [0, 1_000_000_000], ids=["live-proof", "expired-proof"])
def test_timesync_discontinuity_cannot_rebind_cached_native_odometry(
        monkeypatch, discontinuous_fc_ns, new_offset_ns, gap_ns):
    from runtime_adapters import vehicle_from_monitor
    from runtime_contracts import Status, Timestamp
    from runtime_state import StateBuilder

    now = [10_000_000_000]
    monkeypatch.setattr("telemetry.time.monotonic_ns", lambda: now[0])
    receiver = Telemetry(bind=("127.0.0.1", 12000), peer=("127.0.0.1", 12001), system=22,
                         allow_tx=["TIMESYNC"], timesync={**timesync_policy(),
                             "valid_for_s": 1., "source_quantum_ns": 0, "max_rate_error_ppm": 0})
    encoder = mav.MAVLink(None, srcSystem=22, srcComponent=1)

    def receive(message):
        receiver.observe(mav.MAVLink(None).parse_buffer(message.pack(encoder))[0], now[0])

    def exchange(h0, fc):
        receiver.clock_sync.poll(h0, True, lambda stamp: True)
        now[0] = h0 + 2_000_000
        receive(mav.MAVLink_timesync_message(fc, h0))

    def native_state(sample_us):
        receive(mav.MAVLink_odometry_message(
            sample_us, mav.MAV_FRAME_LOCAL_NED, mav.MAV_FRAME_LOCAL_NED,
            0., 0., 0., [1., 0., 0., 0.], 0., 0., 0., 0., 0., 0.,
            [float("nan")] * 21, [float("nan")] * 21, 0, mav.MAV_ESTIMATOR_TYPE_AUTOPILOT, 0))
        flags = (mav.ESTIMATOR_ATTITUDE | mav.ESTIMATOR_VELOCITY_HORIZ |
                 mav.ESTIMATOR_VELOCITY_VERT | mav.ESTIMATOR_POS_HORIZ_REL |
                 mav.ESTIMATOR_POS_VERT_ABS | mav.ESTIMATOR_PRED_POS_HORIZ_REL)
        receive(mav.MAVLink_estimator_status_message(sample_us, flags, 0., 0., 0., 0., 0., 0., .1, .1))

    def vehicle():
        return vehicle_from_monitor(receiver.status(), host_clock_epoch="host-fixture")

    builder = StateBuilder({name: .75 for name in ("vehicle", "vio", "perception", "telemetry")})
    receive(heartbeat())
    for h0 in (10_000_000_000, 10_200_000_000, 10_400_000_000):
        exchange(h0, h0 - 8_000_000_000)
    native_state(2_400_000)
    original_receipt = now[0]
    assert builder.update("vehicle", vehicle()).accepted
    assert builder.snapshot(Timestamp(now[0], "linux_monotonic", "host-fixture", "evaluation")).vehicle.validity is Status.VALID

    exchange(10_600_000_000 + gap_ns, discontinuous_fc_ns)
    assert receiver.epoch == 1
    assert not receiver.fields
    assert receiver.clock_sync.proof is None
    # A repeated/unmatched response must not advance the new epoch again.
    receive(mav.MAVLink_timesync_message(discontinuous_fc_ns, 10_600_000_000 + gap_ns))
    assert receiver.epoch == 1

    new_offset_ns += gap_ns
    for h0 in (10_800_000_000 + gap_ns, 11_000_000_000 + gap_ns, 11_200_000_000 + gap_ns):
        exchange(h0, h0 - new_offset_ns)
    assert receiver.status()["clock_sync"]["state"] == "VALID"
    assert now[0] - original_receipt == 800_000_000 + gap_ns  # Older than the 750 ms vehicle TTL.
    # Without clearing the old epoch, the shifted mapping makes that unchanged
    # sample appear only 402/702 ms old and silently restores VALID.
    assert vehicle() is None
    native_state((h0 - new_offset_ns) // 1000)
    restored = vehicle()
    assert restored.source.epoch == 1
    assert builder.update("vehicle", restored).accepted
    assert builder.snapshot(Timestamp(now[0], "linux_monotonic", "host-fixture", "evaluation")).vehicle.validity is Status.VALID
