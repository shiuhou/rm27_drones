"""Local MAVLink wire/PTY tests. No physical UART, firmware or actuator is opened."""

from dataclasses import replace
import json
import os
from pathlib import Path
import pty
import select
import socket
import struct
import subprocess
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "onboard/python"))

from first_flight import Settings
from first_flight_identity import IdentityAdmission, digest_json, mission_hash, runner_source_hashes, sources_match, validate_profile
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
    yield dict(transport="serial", device=str(device), baud=921600, system=1, component=1,
               reconnect_s=.05), fds
    for fd in fds:
        try:
            os.close(fd)
        except OSError:
            pass


def deliver_uart(link, master, packet):
    # PTY delivery can lag a successful write. Keep FlightLink.poll nonblocking.
    assert os.write(master, packet) == len(packet)
    assert select.select([link.sock.fd], [], [], 1)[0]
    link.poll()


def test_identity_profile_binds_reviewed_script_mission_and_typed_subset():
    expected = profile()
    assert validate_profile(expected, settings()) == expected
    for field, value in [("source_sha256", {}), ("mission_sha256", "0" * 64),
                         ("parameters", {}), ("timeout_s", float("nan")), ("profile_id", "")]:
        with pytest.raises(ValueError):
            validate_profile({**expected, field: value}, settings())
    with pytest.raises(ValueError, match="Mission"):
        validate_profile(expected, replace(settings(), distance_m=2.))


def test_complete_model_identity_reads_remain_bounded_and_changed_filter_is_blocked():
    expected = profile()
    expected['parameters'] = {f'CHECK_{index}': dict(type=mav.MAV_PARAM_TYPE_REAL32, value=0.)
                              for index in range(80)}
    expected['parameters']['IMU_GYRO_CUTOFF'] = dict(type=mav.MAV_PARAM_TYPE_REAL32, value=40.)
    assert validate_profile(expected, settings()) == expected
    admission = IdentityAdmission(expected)
    admission.observe(firmware(), 100.)
    for index, (name, parameter) in enumerate(expected['parameters'].items()):
        message = mav.MAVLink_param_value_message(name.encode(), parameter['value'], parameter['type'], 81, index)
        admission.observe(mav.MAVLink(None).parse_char(wire(message)), 100.)
    assert admission.status(100., heartbeat_fresh=True)['status'] == 'PASS'
    requests = admission.requests(1, 1, 100.)
    assert len(requests) == 82
    assert all(message.get_type() == 'PARAM_REQUEST_READ' for message in requests[1:])
    assert requests[0].command == mav.MAV_CMD_REQUEST_MESSAGE
    changed = mav.MAVLink_param_value_message(b'IMU_GYRO_CUTOFF', 30., mav.MAV_PARAM_TYPE_REAL32, 81, 80)
    admission.observe(mav.MAVLink(None).parse_char(wire(changed)), 100.)
    result = admission.status(100., heartbeat_fresh=True)
    assert result['status'] == 'BLOCKED'
    assert 'parameter_mismatch:IMU_GYRO_CUTOFF' in result['errors']
    assert admission.profile['parameters']['IMU_GYRO_CUTOFF']['value'] == 40.
    expected['parameters'].update({f'EXTRA_{index}': dict(type=mav.MAV_PARAM_TYPE_REAL32, value=0.)
                                   for index in range(16)})
    with pytest.raises(ValueError, match='1..96'):
        validate_profile(expected, settings())


def test_reference_model_dependencies_cannot_be_omitted_or_redeclared_in_admission():
    from reference_tracking import (DEFAULT_CANDIDATE, RATE_ADAPTER_PROFILE, load_candidate,
                                    rate_adapter_model_identity)

    if not (DEFAULT_CANDIDATE / "trace.jsonl.gz").is_file():
        pytest.skip("The original local Non-RL candidate recording is unavailable")

    model = rate_adapter_model_identity(load_candidate())
    reference = dict(rate_adapter=dict(profile=RATE_ADAPTER_PROFILE, model_identity=model,
                                      model_sha256=digest_json(model)))
    config = replace(settings(), rate_hz=50.)
    expected = profile()
    expected['firmware']['flight_custom_version_hex'] = (
        int(model['firmware_commit'][:16], 16) & 0xFFFFFFFFFF000000).to_bytes(8, 'little').hex()
    expected.update(parameters=json.loads(json.dumps(model['parameters'])),
        source_sha256=runner_source_hashes(reference=True), mission_sha256=mission_hash(config, reference=reference))
    # Decimal source literals and their exact REAL32 representations agree.
    expected['parameters']['MC_ROLLRATE_P']['value'] = .014
    assert validate_profile(expected, config, reference=reference) == expected
    for fault in ('missing_filter', 'changed_filter', 'firmware'):
        changed = json.loads(json.dumps(expected))
        if fault == 'missing_filter':
            del changed['parameters']['IMU_GYRO_CUTOFF']
        elif fault == 'changed_filter':
            changed['parameters']['IMU_GYRO_CUTOFF']['value'] = 30.
        else:
            changed['firmware']['flight_custom_version_hex'] = '0'*16
        with pytest.raises(ValueError, match='Reference adapter'):
            validate_profile(changed, config, reference=reference)


def test_visual_identity_pins_extension_map_and_input_configuration():
    expected = profile()
    visual = {"target_map": {"position_ned_m": [3., 0., -1.]}, "input": {"source_id": "selected-camera-run"}}
    # A normal four-source mission profile cannot authorize the visual extension.
    with pytest.raises(ValueError, match="Runner source"):
        validate_profile(expected, settings(), visual=visual)
    expected.update(source_sha256=runner_source_hashes(visual=True), mission_sha256=mission_hash(settings(), visual=visual))
    assert validate_profile(expected, settings(), visual=visual) == expected
    assert sources_match(expected["source_sha256"])
    for replacement in ({**visual, "input": {"source_id": "another-run"}},
                        {**visual, "target_map": {"position_ned_m": [2., 0., -1.]}}):
        with pytest.raises(ValueError, match="Mission configuration"):
            validate_profile(expected, settings(), visual=replacement)
    expected["source_sha256"]["visual_mission.py"] = "0" * 64
    assert not sources_match(expected["source_sha256"])


def test_missing_execution_identity_does_not_open_transport_or_create_output(tmp_path):
    output = tmp_path / "not-created"
    with pytest.raises(ValueError, match="identity admission"):
        operate(dict(execution_enabled=True, link=None), settings(), execute=True, output=output)
    assert not output.exists()


def test_heartbeat_base_mode_preserves_received_controller_status_and_clears_on_epoch_reset(udp_link):
    config, _ = udp_link
    link = FlightLink(config, settings())
    assert link.state().heartbeat_base_mode is None
    for tick, stabilized in enumerate((True, False)):
        base_mode = mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED | mav.MAV_MODE_FLAG_SAFETY_ARMED
        if stabilized:
            base_mode |= mav.MAV_MODE_FLAG_STABILIZE_ENABLED
        message = mav.MAVLink_heartbeat_message(mav.MAV_TYPE_QUADROTOR, mav.MAV_AUTOPILOT_PX4,
            base_mode, 6 << 16, mav.MAV_STATE_ACTIVE, 3)
        link.observe(mav.MAVLink(None).parse_char(wire(message)), 100_000_000_000 + tick * 200_000_000)
        state = link.state()
        assert state.heartbeat_base_mode == base_mode and state.mode == 'OFFBOARD' and state.armed
        assert state.receipts['heartbeat'] == 100. + tick * .2
    link.reset_epoch()
    assert link.state().heartbeat_base_mode is None and not link.state().receipts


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


@pytest.mark.parametrize("visual_enabled", [False, True])
def test_real_runner_records_mismatch_and_never_sends_mode_or_arm(udp_link, tmp_path, visual_enabled):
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
    expected = profile()
    run_config = dict(execution_enabled=True, link=config, admission=expected)
    hooks = {}
    if visual_enabled:
        from visual_mission import TargetMap, VisualMission
        visual = {"target_map": {"position_ned_m": [3., 0., -1.]}, "input": {"source_id": "synthetic-input"}}
        mission = VisualMission(settings(), TargetMap())
        run_config["visual"] = visual
        expected.update(source_sha256=runner_source_hashes(visual=True), mission_sha256=mission_hash(settings(), visual=visual))
        hooks = dict(mission=mission, before_step=lambda: {"source_id": "synthetic-input",
                     "observation": mission.observation_status(time.monotonic())})
    try:
        result = operate(run_config, settings(), execute=True, output=tmp_path / "evidence", **hooks)
    finally:
        stop.set()
        worker.join(1)
    assert not result["passed"] and result["identity_admission"]["status"] == "BLOCKED"
    assert "firmware_identity_mismatch" in result["reason"]
    assert all(command == mav.MAV_CMD_REQUEST_MESSAGE for command in commands)
    saved = json.loads((tmp_path / "evidence/summary.json").read_text())
    assert saved["firmware_identity"]["flight_sw_version"] == 1
    assert saved["source_sha256"] == runner_source_hashes(visual=visual_enabled)
    assert saved["parameter_snapshot"]["TEST_INT"]["value"] == 7
    assert saved["identity_admission"]["profile_id"] == "synthetic-PC-wire-test"
    trace = [json.loads(line) for line in (tmp_path / "evidence/trace.jsonl").read_text().splitlines()]
    assert trace
    assert all(row["evaluated_monotonic_s"] == pytest.approx(
        saved["started_monotonic_s"] + row["elapsed_s"], abs=1e-8) for row in trace)
    assert all(row["settle_started_monotonic_s"] is None for row in trace)
    if visual_enabled:
        assert all(row["visual_input"]["source_id"] == "synthetic-input" for row in trace)
        assert all(row["visual_observation"]["bearing_rad"] is None for row in trace)
        assert all("yaw_setpoint_rad" in row and "goal_ned_m" in row and "reference_ned_m" in row for row in trace)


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


def test_native_odometry_collector_does_not_add_a_second_flight_epoch_reset(udp_link):
    config, _ = udp_link
    link = FlightLink(config, settings())
    link.observe(mav.MAVLink(None).parse_char(wire(heartbeat())), 100_000_000_000)

    def odometry(timestamp, counter, received):
        message = mav.MAVLink_odometry_message(timestamp, mav.MAV_FRAME_LOCAL_NED, mav.MAV_FRAME_LOCAL_NED,
            0., 0., -1., [1., 0., 0., 0.], 0., 0., 0., .1, .2, .3,
            [float("nan")] * 21, [float("nan")] * 21, counter, mav.MAV_ESTIMATOR_TYPE_AUTOPILOT, 0)
        link.observe(mav.MAVLink(None).parse_char(wire(message)), received)

    odometry(1_000_000, 0, 100_000_000_000)
    assert link.epoch == 0
    odometry(1_100_000, 1, 100_100_000_000)
    assert link.epoch == 1 and link.fields["ODOMETRY"]["epoch"] == 1
    odometry(10_000, 1, 100_200_000_000)
    assert link.epoch == 2 and link.fields["ODOMETRY"]["epoch"] == 2
    attitude = mav.MAVLink_attitude_message(10, 0., 0., 0., 0., 0., 0.)
    link.observe(mav.MAVLink(None).parse_char(wire(attitude)), 100_250_000_000)
    assert "attitude" in link.state().receipts
    odometry(5_000, 2, 100_300_000_000)
    assert link.epoch == 3 and link.fields["ODOMETRY"]["epoch"] == 3
    assert set(link.samples) == {"ODOMETRY"}
    link.observe(mav.MAVLink(None).parse_char(wire(attitude)), 100_350_000_000)
    odometry(5_000, 3, 100_400_000_000)
    assert link.epoch == 4 and link.fields["ODOMETRY"]["epoch"] == 4
    assert set(link.samples) == {"ODOMETRY"}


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


@pytest.mark.parametrize("read_size", [4096, 7])
def test_uart_fragmented_concatenated_frames_crc_and_tx_gate(virtual_uart, read_size):
    config, fds = virtual_uart
    with FlightLink(config, settings(), admission=profile()) as link:
        packet = b"".join(identity_frames())
        for cut in (packet[:3], packet[3:19], packet[19:45], packet[45:]):
            deliver_uart(link, fds[0], cut)
        assert link.identity_status(time.monotonic())["status"] == "PASS"
        position = wire(mav.MAVLink_local_position_ned_message(10, 1, 2, -3, 0, 0, 0))
        damaged = bytearray(position)
        damaged[-1] ^= 1
        deliver_uart(link, fds[0], damaged + position)
        assert link.state().position == (1, 2, -3) and link.rejected > 0
        link.request_identity(time.monotonic())
        # A PTY is a byte stream. A single read can split even one MAVLink frame.
        parser, messages = mav.MAVLink(None), []
        deadline = time.monotonic() + 1
        while len(messages) < 3:
            remaining = deadline - time.monotonic()
            assert remaining > 0 and select.select([fds[0]], [], [], remaining)[0]
            messages.extend(parser.parse_buffer(os.read(fds[0], read_size)) or [])
        assert [m.get_type() for m in messages] == ["COMMAND_LONG", "PARAM_REQUEST_READ", "PARAM_REQUEST_READ"]
        assert messages[0].command == mav.MAV_CMD_REQUEST_MESSAGE
        assert messages[0].param1 == mav.MAVLINK_MSG_ID_AUTOPILOT_VERSION
        assert [m.param_id for m in messages[1:]] == ["TEST_INT", "TEST_REAL"]
        assert not link.send(mav.MAVLink_param_set_message(1, 1, b"TEST_INT", 0., mav.MAV_PARAM_TYPE_INT32))
        assert not select.select([fds[0]], [], [], 0)[0]


def test_uart_disconnect_reconnect_discards_old_parser_state_heartbeat_and_identity(virtual_uart):
    config, fds = virtual_uart
    with FlightLink(config, settings(), admission=profile()) as link:
        deliver_uart(link, fds[0], b"".join(identity_frames()))
        assert link.identity_status(time.monotonic())["status"] == "PASS"
        deliver_uart(link, fds[0], wire(heartbeat())[:5])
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
        deliver_uart(link, master, wire(mav.MAVLink_local_position_ned_message(100, 9, 9, 9, 0, 0, 0)))
        assert not link.state().receipts  # Data cannot re-enter without a new identified heartbeat.
        deliver_uart(link, master, b"".join(identity_frames()))
        assert link.identity_status(time.monotonic())["status"] == "PASS"
        assert link.identity_status(time.monotonic())["epoch"] == 1
        with pytest.raises(BlockingIOError):
            os.read(master, 4096)  # No command queue is replayed on reconnection.


def test_uart_partial_write_fails_and_invalidates_epoch_without_retransmission(virtual_uart, monkeypatch):
    config, fds = virtual_uart
    with FlightLink(config, settings(), admission=profile()) as link:
        deliver_uart(link, fds[0], b"".join(identity_frames()))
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


def rate_packet():
    return dict(time_boot_ms=1234, target_system=1, target_component=1, type_mask=128,
                q=[1., 0., 0., 0.], body_roll_rate=.25, body_pitch_rate=-.5, body_yaw_rate=.75, thrust=.4)


def test_rate_control_requires_explicit_loopback_execution(udp_link, virtual_uart):
    config, _ = udp_link
    serial, _ = virtual_uart
    for link, execute in ((config, False), (serial, True),
                          ({**config, "peer": ("192.0.2.1", 12001)}, True),
                          ({**config, "bind": ("0.0.0.0", 12000)}, True)):
        with pytest.raises(ValueError, match="loopback UDP"):
            FlightLink(link, settings(), execute=execute, rate_thrust_limit_rad_s=2.)
    for limit in (0, -1, True, float("inf"), float("nan")):
        with pytest.raises(ValueError, match="finite positive"):
            FlightLink(config, settings(), execute=True, rate_thrust_limit_rad_s=limit)
    for execute in (False, True):
        with FlightLink(config, settings(), execute=execute) as link:
            assert not link.send(mav.MAVLink_set_attitude_target_message(**rate_packet()))
            assert "SET_ATTITUDE_TARGET" not in link.allow_tx
            assert link.clock_sync is None and "TIMESYNC" not in link.allow_tx


def test_rate_packet_gate_checks_wire_fields_norm_and_action_expiry(udp_link):
    config, peer = udp_link
    with FlightLink(config, settings(), execute=True, rate_thrust_limit_rad_s=2.) as link:
        packet = rate_packet()
        action = dict(kind="body_rates", packet=packet, issued_s=1., expires_s=1.1)
        link.dispatch(action, 1.05)
        message = mav.MAVLink(None).parse_char(peer.recvfrom(2048)[0])
        assert message.get_type() == "SET_ATTITUDE_TARGET"
        assert (message.target_system, message.target_component, message.time_boot_ms, message.type_mask) == (1, 1, 1234, 128)
        assert message.q == pytest.approx([1., 0., 0., 0.])
        assert (message.body_roll_rate, message.body_pitch_rate, message.body_yaw_rate, message.thrust) == pytest.approx((.25, -.5, .75, .4))
        for change in ({"type_mask": 7}, {"target_system": 2}, {"target_component": 2},
                       {"q": [0., 1., 0., 0.]}, {"body_roll_rate": float("nan")},
                       {"body_roll_rate": 1.5, "body_pitch_rate": 1.5, "body_yaw_rate": 0.},
                       {"thrust": -0.1}, {"thrust": 1.1}, {"time_boot_ms": -1}, {"time_boot_ms": 2**32}):
            bad = {**packet, **change}
            with pytest.raises(ValueError, match="body-rate packet"):
                link.dispatch({**action, "packet": bad}, 1.05)
            assert not link.send(mav.MAVLink_set_attitude_target_message(**bad))
        for bad in (None, {**packet, "other": 1}, {key: value for key, value in packet.items() if key != "thrust"}):
            with pytest.raises(ValueError, match="body-rate packet"):
                link.dispatch({**action, "packet": bad}, 1.05)
        for now in (.99, 1.11):
            with pytest.raises(ValueError, match="expired"):
                link.dispatch(action, now)

        class UnregisteredMessage(mav.MAVLink_set_attitude_target_message):
            pass

        assert not link.send(UnregisteredMessage(**packet))
        extension = mav.MAVLink_set_attitude_target_message(**packet)
        extension.thrust_body = [0., 0., .1]
        assert not link.send(extension)
        assert link.sent == 1
        with pytest.raises(socket.timeout):
            peer.recvfrom(2048)


def test_explicit_flightlink_timesync_uses_shared_exchange_without_flight_authority(udp_link, monkeypatch):
    config, peer = udp_link
    now = [10_000_000_000]
    monkeypatch.setattr("telemetry.time.monotonic_ns", lambda: now[0])
    policy = dict(request_interval_s=.2, max_rtt_s=.01, valid_for_s=.5,
                  source_quantum_ns=1000, max_rate_error_ppm=100)
    with FlightLink(config, settings(), timesync=policy) as link:
        peer.sendto(wire(heartbeat()), config["bind"])
        link.poll()
        request = mav.MAVLink(None).parse_char(peer.recvfrom(2048)[0])
        assert request.get_type() == "TIMESYNC" and request.tc1 == 0 and request.ts1 == now[0]
        now[0] += 2_000_000
        peer.sendto(wire(mav.MAVLink_timesync_message(5_001_000_000, request.ts1)), config["bind"])
        link.poll()
        assert link.status()["clock_sync"]["accepted_samples"] == 1
        assert not link.execute and link.allow_tx == {"TIMESYNC"}
        assert not link.send(mav.MAVLink_set_attitude_target_message(**rate_packet()))
        link.reset_epoch()
        assert link.status()["clock_sync"]["source_epoch"] == 1
        assert link.status()["clock_sync"]["accepted_samples"] == 0


def test_native_px4_adapter_rate_packet_roundtrips_through_guarded_udp(udp_link):
    pytest.importorskip("mujoco", reason="native PX4Adapter module imports the SITL backend")
    config, peer = udp_link
    component = ROOT / "components/rm27_drone_px4"
    code = """
import json, sys
sys.path.insert(0, sys.argv[1])
import numpy as np
from rm27.autopilot.px4.control import PX4Adapter, ForceMapping
from rm27.experiments.aggressive_contact.teacher_interface import RateThrust
action = RateThrust(np.array([.25, .5, .75]), 1.7658)
print(json.dumps(PX4Adapter(ForceMapping(4.4145)).packet(action, 1.234)))
"""
    packet = json.loads(subprocess.check_output([sys.executable, "-c", code, str(component)], text=True))
    with FlightLink(config, settings(), execute=True, rate_thrust_limit_rad_s=2.) as link:
        link.dispatch(dict(kind="body_rates", packet=packet, issued_s=1., expires_s=1.1), 1.05)
        message = mav.MAVLink(None).parse_char(peer.recvfrom(2048)[0])
        assert (message.body_roll_rate, message.body_pitch_rate, message.body_yaw_rate, message.thrust) == pytest.approx((.25, -.5, -.75, .4))
        assert message.type_mask == 128 and message.q == pytest.approx([1., 0., 0., 0.])
