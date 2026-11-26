"""Local MAVLink wire/PTY tests. No physical UART, firmware or actuator is opened."""

from dataclasses import replace
import json
import os
from pathlib import Path
import pty
import socket
import struct
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "onboard/python"))

from first_flight import Settings
from first_flight_identity import IdentityAdmission, mission_hash, runner_source_hashes, validate_profile
from first_flight_mavlink import FlightLink, operate
from telemetry import mav


def settings():
    return Settings(initial_reference_height_m=.04, min_battery_voltage_v=7.)


def profile():
    return {"profile_id": "synthetic-PC-wire-test", "timeout_s": .15,
            "firmware": {"flight_sw_version": 17891583,
                         "flight_custom_version_hex": "0001020304050607", "vendor_id": 0, "product_id": 0},
            "parameters": {"TEST_INT": {"type": mav.MAV_PARAM_TYPE_INT32, "value": 7},
                           "TEST_REAL": {"type": mav.MAV_PARAM_TYPE_REAL32, "value": .3}},
            "source_sha256": runner_source_hashes(), "mission_sha256": mission_hash(settings())}


def heartbeat():
    return mav.MAVLink_heartbeat_message(mav.MAV_TYPE_QUADROTOR, mav.MAV_AUTOPILOT_PX4,
                                         0, 3 << 16, mav.MAV_STATE_STANDBY, 3)


def firmware(*, capabilities=mav.MAV_PROTOCOL_CAPABILITY_PARAM_ENCODE_BYTEWISE, version=17891583):
    return mav.MAVLink_autopilot_version_message(capabilities, version, 0, 0, 0,
                                               list(range(8)), [0] * 8, [0] * 8, 0, 0, 0)


def wire(message, system=1):
    return message.pack(mav.MAVLink(None, srcSystem=system, srcComponent=1))


def integer_wire(value, *, kind=mav.MAV_PARAM_TYPE_INT32, bytewise=True):
    packet = bytearray(wire(mav.MAVLink_param_value_message(b"TEST_INT", float(value), kind, 2, 0)))
    if bytewise:
        packet[10:14] = struct.pack("<i", value)
        crc = mav.x25crc(bytes(packet[1:-2]))
        crc.accumulate(bytes([mav.MAVLink_param_value_message.crc_extra]))
        packet[-2:] = struct.pack("<H", crc.crc)
    return bytes(packet)


def identity_frames(**firmware_options):
    return [wire(heartbeat()), wire(firmware(**firmware_options)), integer_wire(7),
            wire(mav.MAVLink_param_value_message(b"TEST_REAL", .3, mav.MAV_PARAM_TYPE_REAL32, 2, 1))]


@pytest.fixture
def udp_link():
    peer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    peer.bind(("127.0.0.1", 0))
    peer.settimeout(.05)
    reserve = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    reserve.bind(("127.0.0.1", 0))
    bind = reserve.getsockname()
    reserve.close()
    config = dict(bind=bind, peer=peer.getsockname(), system=1, component=1)
    yield config, peer
    peer.close()


@pytest.fixture
def virtual_uart(tmp_path):
    master, slave = pty.openpty()
    os.set_blocking(master, False)
    device = tmp_path / "uart"
    device.symlink_to(os.ttyname(slave))
    fds = [master, slave]
    yield dict(transport="serial", device=str(device), baud=115200, system=1, component=1,
               reconnect_s=.05), fds
    for fd in fds:
        try:
            os.close(fd)
        except OSError:
            pass


def test_identity_profile_binds_reviewed_script_mission_and_typed_subset():
    expected = profile()
    assert validate_profile(expected, settings()) == expected
    for field, value in [("source_sha256", {}), ("mission_sha256", "0" * 64),
                         ("parameters", {}), ("timeout_s", float("nan")), ("profile_id", "")]:
        with pytest.raises(ValueError):
            validate_profile({**expected, field: value}, settings())
    with pytest.raises(ValueError, match="Mission"):
        validate_profile(expected, replace(settings(), distance_m=2.))


def test_missing_execution_identity_does_not_open_transport_or_create_output(tmp_path):
    output = tmp_path / "not-created"
    with pytest.raises(ValueError, match="identity admission"):
        operate(dict(execution_enabled=True, link=None), settings(), execute=True, output=output)
    assert not output.exists()


def test_identity_expiry_source_change_and_profile_mutation_cannot_preserve_admission(monkeypatch):
    import first_flight_identity as identity_module

    expected = profile()
    admission = IdentityAdmission(expected)
    now = time.monotonic()
    for packet in identity_frames()[1:]:
        admission.observe(mav.MAVLink(None).parse_char(packet), now)
    assert admission.status(now, heartbeat_fresh=True)["status"] == "PASS"
    expected["firmware"]["flight_sw_version"] = 1
    assert admission.profile["firmware"]["flight_sw_version"] == 17891583
    assert "heartbeat_not_fresh" in admission.status(now, heartbeat_fresh=False)["errors"]
    expired = admission.status(now + .2, heartbeat_fresh=True)
    assert expired["status"] == "BLOCKED" and "firmware_evidence_stale" in expired["errors"]
    assert "parameter_evidence_stale:TEST_INT" in expired["errors"]
    monkeypatch.setattr(identity_module, "runner_source_hashes", lambda: {})
    changed = admission.status(now + 2, heartbeat_fresh=True)
    assert "runner_source_changed" in changed["errors"]


def test_source_read_failure_is_blocked_and_still_produces_failure_evidence(udp_link, tmp_path, monkeypatch):
    import first_flight_identity as identity_module
    import first_flight_mavlink as bridge

    config, _ = udp_link
    expected = profile()
    link = FlightLink(config, settings(), admission=expected)

    def inaccessible():
        raise FileNotFoundError("injected missing source")

    def poll():
        monkeypatch.setattr(identity_module, "runner_source_hashes", inaccessible)

    monkeypatch.setattr(link, "poll", poll)
    monkeypatch.setattr(bridge, "FlightLink", lambda *args, **kwargs: link)
    result = operate(dict(execution_enabled=False, link=config, admission=expected), settings(),
                     seconds=.01, output=tmp_path / "missing-source")
    assert not result["passed"] and not result["sources_unchanged"]
    assert result["identity_admission"]["status"] == "BLOCKED"
    assert "runner_source_changed" in result["identity_admission"]["errors"]
    assert result["run_type"] == "read_request_identity_check"
    assert json.loads((tmp_path / "missing-source/summary.json").read_text())["reason"] == "source_changed_during_run"


def test_wire_identity_read_requests_and_exact_parameter_decoding(udp_link):
    config, peer = udp_link
    with FlightLink(config, settings(), admission=profile()) as link:
        for packet in identity_frames():
            peer.sendto(packet, link.sock.getsockname())
        link.poll()
        status = link.identity_status(time.monotonic())
        assert status["status"] == "PASS" and status["parameters"]["TEST_INT"]["value"] == 7
        assert status["parameters"]["TEST_REAL"]["value"] == pytest.approx(.3)
        link.request_identity(time.monotonic())
        messages = [mav.MAVLink(None).parse_char(peer.recvfrom(2048)[0]) for _ in range(3)]
        assert {m.get_type() for m in messages} == {"COMMAND_LONG", "PARAM_REQUEST_READ"}
        assert messages[0].command == mav.MAV_CMD_REQUEST_MESSAGE
        assert messages[0].param1 == mav.MAVLINK_MSG_ID_AUTOPILOT_VERSION
        assert not link.send(mav.MAVLink_param_request_read_message(1, 1, b"UNREVIEWED", -1))
        assert not link.send(mav.MAVLink_param_set_message(1, 1, b"TEST_INT", 9., mav.MAV_PARAM_TYPE_INT32))
        assert not link.send(mav.MAVLink_command_long_message(1, 1, mav.MAV_CMD_COMPONENT_ARM_DISARM,
                                                            0, 1, 0, 0, 0, 0, 0, 0))
        assert link.sent == 3


@pytest.mark.parametrize("capabilities,bytewise,value", [
    (mav.MAV_PROTOCOL_CAPABILITY_PARAM_ENCODE_BYTEWISE, True, -7),
    (mav.MAV_PROTOCOL_CAPABILITY_PARAM_ENCODE_C_CAST, False, 7),
])
def test_integer_encoding_is_declared_and_raw_negative_bits_survive(capabilities, bytewise, value):
    expected = profile()
    expected["parameters"]["TEST_INT"]["value"] = value
    admission = IdentityAdmission(expected)
    packets = [wire(firmware(capabilities=capabilities)), integer_wire(value, bytewise=bytewise),
               identity_frames()[-1]]
    for packet in packets:
        admission.observe(mav.MAVLink(None).parse_char(packet), time.monotonic())
    result = admission.status(time.monotonic(), heartbeat_fresh=True)
    assert result["status"] == "PASS" and result["parameters"]["TEST_INT"]["value"] == value


@pytest.mark.parametrize("fault,reason", [
    ("firmware", "firmware_identity_mismatch"), ("value", "parameter_mismatch:TEST_INT"),
    ("type", "parameter_mismatch:TEST_INT"), ("missing", "parameter_missing:TEST_INT"),
    ("encoding", "ambiguous_integer_encoding:TEST_INT"), ("peer", "firmware_not_received"),
])
def test_mismatched_or_unproven_identity_is_blocked(udp_link, fault, reason):
    config, peer = udp_link
    packets = identity_frames(version=1) if fault == "firmware" else identity_frames()
    if fault == "value":
        packets[2] = integer_wire(8)
    elif fault == "type":
        packets[2] = integer_wire(7, kind=mav.MAV_PARAM_TYPE_UINT32)
    elif fault == "missing":
        del packets[2]
    elif fault == "encoding":
        packets[1] = wire(firmware(capabilities=0))
    elif fault == "peer":
        packets[1] = wire(firmware(), system=2)
    with FlightLink(config, settings(), admission=profile()) as link:
        for packet in packets:
            peer.sendto(packet, link.sock.getsockname())
        link.poll()
        result = link.identity_status(time.monotonic())
        assert result["status"] == "BLOCKED" and reason in result["errors"]
        link.reset_epoch()
        reset = link.identity_status(time.monotonic())
        assert reset["epoch"] == 1 and reset["firmware"] is None and reset["parameters"] == {}


def test_real_runner_records_mismatch_and_never_sends_mode_or_arm(udp_link, tmp_path):
    config, peer = udp_link
    stop = threading.Event()
    commands = []

    def fixture_fc():
        while not stop.is_set():
            for packet in identity_frames(version=1):
                peer.sendto(packet, config["bind"])
            try:
                packet = peer.recvfrom(2048)[0]
                message = mav.MAVLink(None).parse_char(packet)
                if message.get_type() == "COMMAND_LONG":
                    commands.append(message.command)
            except socket.timeout:
                pass

    worker = threading.Thread(target=fixture_fc)
    worker.start()
    try:
        result = operate(dict(execution_enabled=True, link=config, admission=profile()), settings(),
                         execute=True, output=tmp_path / "evidence")
    finally:
        stop.set()
        worker.join(1)
    assert not result["passed"] and result["identity_admission"]["status"] == "BLOCKED"
    assert "firmware_identity_mismatch" in result["reason"]
    assert all(command == mav.MAV_CMD_REQUEST_MESSAGE for command in commands)
    saved = json.loads((tmp_path / "evidence/summary.json").read_text())
    assert saved["firmware_identity"]["flight_sw_version"] == 1
    assert saved["source_sha256"] == runner_source_hashes()
    assert saved["parameter_snapshot"]["TEST_INT"]["value"] == 7
    assert saved["identity_admission"]["profile_id"] == "synthetic-PC-wire-test"
    trace = [json.loads(line) for line in (tmp_path / "evidence/trace.jsonl").read_text().splitlines()]
    assert trace
    assert all(row["evaluated_monotonic_s"] == pytest.approx(
        saved["started_monotonic_s"] + row["elapsed_s"], abs=1e-8) for row in trace)
    assert all(row["settle_started_monotonic_s"] is None for row in trace)


def test_runner_failure_summary_cannot_retain_pre_disconnect_identity_pass(udp_link, tmp_path, monkeypatch):
    import first_flight_mavlink as bridge

    config, _ = udp_link
    expected = profile()
    link = FlightLink(config, settings(), execute=True, admission=expected)
    polls = []

    def poll():
        polls.append(1)
        for packet in identity_frames():
            link.observe(mav.MAVLink(None).parse_char(packet), time.monotonic_ns())

    def request(now):
        if len(polls) > 1:
            assert link.identity_status(now)["status"] == "PASS"
            link.disconnect()
            raise OSError("injected transport write failure")

    monkeypatch.setattr(link, "poll", poll)
    monkeypatch.setattr(link, "request_identity", request)
    monkeypatch.setattr(bridge, "FlightLink", lambda *args, **kwargs: link)
    result = operate(dict(execution_enabled=True, link=config, admission=expected), settings(),
                     execute=True, output=tmp_path / "interrupted")
    assert not result["passed"] and result["phase"] == "FAILED"
    assert result["identity_admission"]["status"] == "BLOCKED"
    assert result["identity_admission"]["epoch"] == 1 and result["firmware_identity"] is None
    assert result["transport_disconnects"] == 1


@pytest.mark.parametrize("kind", ["LOCAL_POSITION_NED", "ATTITUDE", "ESTIMATOR_STATUS", "RC_CHANNELS"])
def test_monotonically_increasing_backlog_is_not_refreshed_by_recent_receipt(udp_link, kind):
    config, _ = udp_link
    link = FlightLink(config, settings())
    channel = {"LOCAL_POSITION_NED": "position", "ATTITUDE": "attitude",
               "ESTIMATOR_STATUS": "estimator", "RC_CHANNELS": "rc"}[kind]
    limit = link.settings.rc_ttl_s if channel == "rc" else (
        link.settings.estimator_ttl_s if channel == "estimator" else link.settings.state_ttl_s)

    def observation(timestamp, received):
        if kind == "LOCAL_POSITION_NED":
            message = mav.MAVLink_local_position_ned_message(timestamp, 0, 0, -1, 0, 0, 0)
        elif kind == "ATTITUDE":
            message = mav.MAVLink_attitude_message(timestamp, 0, 0, 0, 0, 0, 0)
        elif kind == "RC_CHANNELS":
            message = mav.MAVLink_rc_channels_message(timestamp, 8, *([1500] * 18), 100)
        else:
            message = mav.MAVLink_estimator_status_message(timestamp * 1000, 1023, 0, 0, 0, 0, 0, 0, .1, .1)
        link.observe(mav.MAVLink(None).parse_char(wire(message)), int(received * 1e9))

    link.observe(mav.MAVLink(None).parse_char(wire(heartbeat())), 100_000_000_000)
    observation(1000, 100.)
    observation(1100, 100.1)
    stamp = link.state().receipts[channel]
    observation(1100, 100.2)  # Exact replay cannot refresh receive freshness.
    assert link.state().receipts[channel] == stamp
    observation(1200, 100.3 + limit)
    assert channel not in link.state().receipts and link.timing_rejections == 1
    observation(1300, 100.4 + limit)
    assert channel not in link.state().receipts and link.timing_rejections == 2
    observation(round((.5 + limit) * 1000 + 1000), 100.5 + limit)
    assert channel in link.state().receipts  # Current data can return, but Mission never resumes after abort.


@pytest.mark.parametrize("initial,timestamp", [(1000, 10), (1000, 1000000), (2**32 - 10, 20)])
def test_source_clock_reset_forward_jump_and_wrap_invalidate_epoch(udp_link, initial, timestamp):
    config, _ = udp_link
    link = FlightLink(config, settings(), admission=profile())
    for packet in identity_frames():
        link.observe(mav.MAVLink(None).parse_char(packet), 100_000_000_000)
    for source, received in [(initial, 100.), (timestamp, 100.1)]:
        packet = wire(mav.MAVLink_local_position_ned_message(source, 0, 0, -1, 0, 0, 0))
        link.observe(mav.MAVLink(None).parse_char(packet), int(received * 1e9))
    assert link.epoch == 1
    assert link.identity_status(100.1)["status"] == "BLOCKED"
    assert link.identity_status(100.1)["firmware"] is None


def test_uart_fragmented_concatenated_frames_crc_and_tx_gate(virtual_uart):
    config, fds = virtual_uart
    with FlightLink(config, settings(), admission=profile()) as link:
        packet = b"".join(identity_frames())
        for cut in (packet[:3], packet[3:19], packet[19:45], packet[45:]):
            os.write(fds[0], cut)
            link.poll()
        assert link.identity_status(time.monotonic())["status"] == "PASS"
        position = wire(mav.MAVLink_local_position_ned_message(10, 1, 2, -3, 0, 0, 0))
        damaged = bytearray(position)
        damaged[-1] ^= 1
        os.write(fds[0], damaged + position)
        link.poll()
        assert link.state().position == (1, 2, -3) and link.rejected > 0
        link.request_identity(time.monotonic())
        messages = mav.MAVLink(None).parse_buffer(os.read(fds[0], 4096))
        assert len(messages) == 3 and messages[0].command == mav.MAV_CMD_REQUEST_MESSAGE
        assert not link.send(mav.MAVLink_param_set_message(1, 1, b"TEST_INT", 0., mav.MAV_PARAM_TYPE_INT32))


def test_uart_disconnect_reconnect_discards_old_parser_state_heartbeat_and_identity(virtual_uart):
    config, fds = virtual_uart
    with FlightLink(config, settings(), admission=profile()) as link:
        os.write(fds[0], b"".join(identity_frames()))
        link.poll()
        assert link.identity_status(time.monotonic())["status"] == "PASS"
        os.write(fds[0], wire(heartbeat())[:5])
        link.poll()
        os.close(fds.pop(0))
        link.poll()
        assert link.sock is None and link.heartbeat is None and link.epoch == 1
        assert not link.state().receipts and link.identity_status(time.monotonic())["status"] == "BLOCKED"
        master, slave = pty.openpty()
        os.set_blocking(master, False)
        fds.extend((master, slave))
        Path(config["device"]).unlink()
        Path(config["device"]).symlink_to(os.ttyname(slave))
        link.last_reconnect_s -= 1
        link.poll()
        assert link.reconnects == 1 and link.epoch == 1
        os.write(master, wire(mav.MAVLink_local_position_ned_message(100, 9, 9, 9, 0, 0, 0)))
        link.poll()
        assert not link.state().receipts  # Data cannot re-enter without a new identified heartbeat.
        os.write(master, b"".join(identity_frames()))
        link.poll()
        assert link.identity_status(time.monotonic())["status"] == "PASS"
        assert link.identity_status(time.monotonic())["epoch"] == 1
        with pytest.raises(BlockingIOError):
            os.read(master, 4096)  # No command queue is replayed on reconnection.


def test_uart_partial_write_fails_and_invalidates_epoch_without_retransmission(virtual_uart, monkeypatch):
    config, fds = virtual_uart
    with FlightLink(config, settings(), admission=profile()) as link:
        os.write(fds[0], b"".join(identity_frames()))
        link.poll()
        actual_write = os.write
        writes = []

        def partial(fd, data):
            writes.append(bytes(data))
            return actual_write(fd, data[:3])

        monkeypatch.setattr(os, "write", partial)
        with pytest.raises(OSError, match="Partial serial write"):
            link.request_identity(time.monotonic())
        assert len(writes) == 1 and link.sock is None and link.epoch == 1 and link.sent == 0
        assert link.identity_status(time.monotonic())["status"] == "BLOCKED"
