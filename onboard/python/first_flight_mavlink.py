"""Explicit flight-candidate bridge; the existing P0/P1 Telemetry gate is unchanged."""

from dataclasses import asdict
import json
import math
import os
import re
from pathlib import Path
import termios
import time

from first_flight import FlightState, Mission, health_errors
from first_flight_identity import IdentityAdmission, runner_source_hashes, sources_match, validate_profile
from telemetry import Telemetry, mav


POSITION_MASK = (mav.POSITION_TARGET_TYPEMASK_VX_IGNORE | mav.POSITION_TARGET_TYPEMASK_VY_IGNORE |
                 mav.POSITION_TARGET_TYPEMASK_VZ_IGNORE | mav.POSITION_TARGET_TYPEMASK_AX_IGNORE |
                 mav.POSITION_TARGET_TYPEMASK_AY_IGNORE | mav.POSITION_TARGET_TYPEMASK_AZ_IGNORE |
                 mav.POSITION_TARGET_TYPEMASK_YAW_RATE_IGNORE)
NAVIGATION_FLAGS = (mav.ESTIMATOR_ATTITUDE | mav.ESTIMATOR_VELOCITY_HORIZ |
                    mav.ESTIMATOR_VELOCITY_VERT | mav.ESTIMATOR_POS_HORIZ_REL |
                    mav.ESTIMATOR_POS_VERT_ABS | mav.ESTIMATOR_PRED_POS_HORIZ_REL)


def px4_mode(custom_mode):
    main_mode, sub_mode = (custom_mode >> 16) & 255, (custom_mode >> 24) & 255
    if main_mode == 4 and sub_mode == 6:
        return "LAND"
    return {2: "ALTCTL", 3: "POSCTL", 6: "OFFBOARD"}.get(main_mode, "OTHER")


class SerialPort:
    """Small Linux byte transport; no queued commands survive a partial write or reconnect."""

    def __init__(self, device, baud):
        self.fd = os.open(device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            attrs = termios.tcgetattr(self.fd)
            attrs[0] = attrs[1] = attrs[3] = 0
            attrs[2] = termios.CLOCAL | termios.CREAD | termios.CS8
            attrs[4] = attrs[5] = getattr(termios, "B" + str(baud))
            attrs[6][termios.VMIN], attrs[6][termios.VTIME] = 1, 0
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
        except BaseException:
            os.close(self.fd)
            raise

    def sendto(self, data, _peer):
        if os.write(self.fd, data) != len(data):
            raise OSError("Partial serial write; command was not retried")

    def close(self):
        os.close(self.fd)


def rest_observation(report, requested_at, now, ttl, boot_offset):
    """Return the conservative expiry of an explicit stationary PX4 sample."""
    if report.count(b"TOPIC: estimator_status_flags") != 1:
        return None
    body = report.split(b"TOPIC: estimator_status_flags", 1)[1]
    stamp = re.findall(rb"(?m)^ +timestamp: (\d+) \(([0-9.]+) seconds ago\)\s*$", body)
    sample = re.findall(rb"(?m)^ +timestamp_sample: (\d+) \(\d+ us before timestamp\)\s*$", body)
    rest = re.findall(rb"(?m)^ +cs_vehicle_at_rest: (True|False)\s*$", body)
    if len(stamp) != 1 or len(sample) != 1 or rest != [b"True"]:
        return None
    published, age = stamp[0]
    try:
        lag = (int(published) - int(sample[0])) / 1e6
        expiry = requested_at + ttl - float(age) - lag
    except (ValueError, OverflowError):
        return None
    expiry = min(expiry, boot_offset + int(sample[0]) / 1e6 + ttl)
    return expiry if lag >= 0 and requested_at <= now <= expiry else None


REST_QUERY = b"\nlistener estimator_status_flags -n 1\n"


FLOW_TOPICS = (("estimator_status_flags", "cs_opt_flow"), ("vehicle_local_position", "xy_valid"))
FLOW_QUERIES = tuple(f"\nlistener {topic} -n 1\n".encode() for topic, _ in FLOW_TOPICS)


class FlightLink(Telemetry):
    allowed = {**Telemetry.allowed, "SERIAL_CONTROL": mav.MAVLink_serial_control_message, "COMMAND_LONG": mav.MAVLink_command_long_message,
               "SET_POSITION_TARGET_LOCAL_NED": mav.MAVLink_set_position_target_local_ned_message,
               "SET_ATTITUDE_TARGET": mav.MAVLink_set_attitude_target_message,
               "PARAM_REQUEST_READ": mav.MAVLink_param_request_read_message}
    observed = frozenset(("HEARTBEAT", "LOCAL_POSITION_NED", "ATTITUDE", "ESTIMATOR_STATUS",
                          "EXTENDED_SYS_STATE", "SYS_STATUS", "RC_CHANNELS", "ODOMETRY",
                          "DISTANCE_SENSOR"))
    rate_packet_fields = ("time_boot_ms", "target_system", "target_component", "type_mask", "q",
                          "body_roll_rate", "body_pitch_rate", "body_yaw_rate", "thrust")

    def __init__(self, link, settings, *, execute=False, admission=None, timesync=None,
                 rate_thrust_limit_rad_s=None):
        if not isinstance(link, dict) or type(execute) is not bool:
            raise ValueError("Explicit transport configuration is required")
        self.serial = link.get("transport") == "serial"
        if self.serial:
            if (set(link) - {"transport", "device", "baud", "system", "component", "reconnect_s"} or
                    not {"device", "baud", "system", "component"} <= set(link) or
                    not isinstance(link["device"], str) or not Path(link["device"]).is_absolute() or
                    type(link["baud"]) is not int or link["baud"] not in
                    (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)):
                raise ValueError("Serial requires explicit absolute device, supported baud and FC identity")
            self.device, self.baud = link["device"], link["baud"]
            self.reconnect_s = link.get("reconnect_s", .5)
            if (type(self.reconnect_s) not in (float, int) or not math.isfinite(self.reconnect_s) or
                    not .05 <= self.reconnect_s <= 5):
                raise ValueError("Serial reconnect interval must be in [0.05,5] seconds")
            endpoint = dict(bind=("127.0.0.1", 1), peer=("127.0.0.1", 1),
                            system=link["system"], component=link["component"])
        else:
            if set(link) != {"bind", "peer", "system", "component"}:
                raise ValueError("UDP requires explicit bind, peer, system and component")
            endpoint = link
        if rate_thrust_limit_rad_s is not None:
            if (type(rate_thrust_limit_rad_s) not in (int, float) or
                    not math.isfinite(rate_thrust_limit_rad_s) or rate_thrust_limit_rad_s <= 0):
                raise ValueError("Simulated body-rate control requires a finite positive norm limit")
            if (not execute or self.serial or
                    any(self.endpoint(endpoint[key])[0] != "127.0.0.1" for key in ("bind", "peer"))):
                raise ValueError("Simulated body-rate control requires execute and loopback UDP")
        self.rate_thrust_limit_rad_s = rate_thrust_limit_rad_s
        self.execute, self.settings = execute, settings
        self.samples = {}
        self.rest_query_at = None
        self.rest_expiry = None
        self.rest_buffer = bytearray()
        self.flow_fields = {}
        self.flow_index = -1
        self.clock_offsets = {}
        self.timing_rejections = 0
        self.identity = IdentityAdmission(admission) if admission is not None else None
        self.last_reconnect_s = 0.
        self.disconnects = self.reconnects = 0
        self.parser = None
        allowed = {"HEARTBEAT", "COMMAND_LONG", "SET_POSITION_TARGET_LOCAL_NED"} if execute else set()
        if self.identity:
            allowed.update(("COMMAND_LONG", "PARAM_REQUEST_READ"))
        loopback_query = (not self.serial and settings.flow_transition_enabled and
                          all(self.endpoint(link[key])[0] == "127.0.0.1" for key in ("bind", "peer")))
        if (self.serial or loopback_query) and self.identity and settings.near_ground_gate_enabled:
            allowed.add("SERIAL_CONTROL")
        if timesync is not None:
            allowed.add("TIMESYNC")
        if rate_thrust_limit_rad_s is not None:
            allowed.add("SET_ATTITUDE_TARGET")
        super().__init__(**endpoint, ttl_s=settings.heartbeat_ttl_s, allow_tx=tuple(allowed), timesync=timesync)

    def __enter__(self):
        if not self.serial:
            return super().__enter__()
        self.sock = SerialPort(self.device, self.baud)
        self.parser = mav.MAVLink(None)
        self.parser.robust_parsing = True
        return self

    def __exit__(self, *_):
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    def disconnect(self):
        if self.sock is not None:
            self.sock.close()
        self.sock = self.parser = self.heartbeat = None
        self.reset_epoch()
        self.disconnects += 1
        self.last_reconnect_s = time.monotonic()

    def poll(self):
        if not self.serial:
            return super().poll()
        now_s = time.monotonic()
        if self.sock is None:
            if now_s - self.last_reconnect_s < self.reconnect_s:
                return
            self.last_reconnect_s = now_s
            try:
                self.__enter__()
                self.reconnects += 1
            except OSError:
                return
        for _ in range(32):
            try:
                data = os.read(self.sock.fd, 2048)
                if not data:
                    raise OSError("Serial EOF")
            except BlockingIOError:
                break
            except OSError:
                self.disconnect()
                return
            for message in self.parser.parse_buffer(data) or []:
                if message.get_type() == "BAD_DATA":
                    self.rejected += 1
                else:
                    self.observe(message, time.monotonic_ns())
        now = time.monotonic_ns()
        if ("HEARTBEAT" in self.allow_tx and self.heartbeat is not None and
                now - self.heartbeat < self.ttl and now - self.last_heartbeat_sent >= 10**9):
            self.send(mav.MAVLink_heartbeat_message(mav.MAV_TYPE_ONBOARD_CONTROLLER,
                      mav.MAV_AUTOPILOT_INVALID, 0, 0, mav.MAV_STATE_ACTIVE, 3))
            self.last_heartbeat_sent = now
        if self.clock_sync is not None:
            live = self.heartbeat is not None and 0 <= now - self.heartbeat < self.ttl
            self.clock_sync.poll(now, live, lambda stamp: self.send(mav.MAVLink_timesync_message(0, stamp)))

    def identity_status(self, now_s):
        if self.identity is None:
            return {"status": "NOT_CONFIGURED", "errors": ["identity_profile_missing"]}
        fresh = self.heartbeat is not None and 0 <= now_s * 1e9 - self.heartbeat < self.ttl
        return self.identity.status(now_s, heartbeat_fresh=fresh)

    def request_identity(self, now_s):
        if (self.identity is not None and self.sock is not None and self.heartbeat is not None and
                0 <= now_s * 1e9 - self.heartbeat < self.ttl):
            for message in self.identity.requests(self.system, self.component, now_s):
                self.send(message)

    def request_rest(self, now):
        if ("SERIAL_CONTROL" not in self.allow_tx or self.sock is None or self.heartbeat is None
                or not 0 <= now * 1e9 - self.heartbeat < self.ttl):
            return
        if self.rest_query_at is not None and now - self.rest_query_at < (.18 if self.settings.flow_transition_enabled else .5):
            return
        self.rest_buffer.clear()
        query = REST_QUERY
        if self.settings.flow_transition_enabled:
            self.flow_index = (self.flow_index + 1) % len(FLOW_TOPICS)
            query = FLOW_QUERIES[self.flow_index]
        packet = mav.MAVLink_serial_control_message(
            mav.SERIAL_CONTROL_DEV_SHELL, mav.SERIAL_CONTROL_FLAG_RESPOND, 0, 0,
            len(query), query.ljust(70, b"\0"))
        if self.send(packet):
            self.rest_query_at = now

    def reset_epoch(self):
        super().reset_epoch()
        self.samples.clear()
        self.clock_offsets.clear()
        self.flow_fields.clear()
        self.rest_query_at = self.rest_expiry = None
        self.rest_buffer.clear()
        if self.identity:
            self.identity.reset(self.epoch)

    def observe(self, message, now):
        kind = message.get_type()
        identified = (message.get_srcSystem(), message.get_srcComponent()) == (self.system, self.component)
        if kind == "SERIAL_CONTROL" and identified and self.rest_query_at is not None:
            if (message.device == mav.SERIAL_CONTROL_DEV_SHELL and 0 < message.count <= 70 and
                    message.flags & mav.SERIAL_CONTROL_FLAG_REPLY and len(self.rest_buffer) < 8192):
                self.rest_buffer.extend(bytes(message.data[:message.count]))
                offset = self.clock_offsets.get("LOCAL_POSITION_NED")
                if self.settings.flow_transition_enabled and offset is not None and self.flow_index >= 0:
                    topic, field = FLOW_TOPICS[self.flow_index]
                    header = b"TOPIC: " + topic.encode() + b"\n"
                    body = bytes(self.rest_buffer).partition(header)[2]
                    stamp = re.search(rb"(?m)^ +timestamp: (\d+) ", body)
                    value = re.search(rb"(?m)^ +" + field.encode() + rb": (True|False)\r?\n", body)
                    if stamp and value:
                        sample_time = int(stamp[1]) / 1e6 + offset
                        if sample_time <= now / 1e9:
                            self.flow_fields[field] = value[1] == b"True", sample_time
                    return
                if offset is not None and re.search(rb"\n +cs_vehicle_at_rest: (True|False)\r?\n", self.rest_buffer):
                    self.rest_expiry = rest_observation(bytes(self.rest_buffer), self.rest_query_at,
                                                        now / 1e9, self.settings.estimator_ttl_s, offset)
            return
        if kind == "DISTANCE_SENSOR" and self.settings.flow_transition_enabled and message.orientation != mav.MAV_SENSOR_ROTATION_PITCH_270:
            return
        previous = self.samples.get(kind) if identified else None
        timestamp = getattr(message, "time_boot_ms", getattr(message, "time_usec", None))
        reset_required = bool(previous and kind == "ODOMETRY" and
                              message.reset_counter != previous[0].reset_counter)
        if previous and timestamp is not None:
            old = getattr(previous[0], "time_boot_ms", getattr(previous[0], "time_usec", None))
            if timestamp == old and not reset_required:
                return
            reset_required |= timestamp < old
        if reset_required:
            self.reset_epoch()
        if previous and kind == "LOCAL_POSITION_NED" and timestamp > previous[0].time_boot_ms:
            elapsed = (timestamp - previous[0].time_boot_ms) / 1000
            expected = tuple(getattr(previous[0], axis) + getattr(previous[0], "v" + axis) * elapsed
                             for axis in ("x", "y", "z"))
            if math.dist(expected, (message.x, message.y, message.z)) > self.settings.max_tracking_error_m:
                self.reset_epoch()
        if (identified and kind in self.observed and timestamp is not None and
                self.heartbeat is not None and 0 <= now - self.heartbeat < self.ttl):
            scale = 1000 if hasattr(message, "time_boot_ms") else 1000000
            offset = now / 1e9 - timestamp / scale
            baseline = self.clock_offsets.get(kind)
            limit = (self.settings.rc_ttl_s if kind == "RC_CHANNELS" else
                     self.settings.estimator_ttl_s if kind == "ESTIMATOR_STATUS" else self.settings.state_ttl_s)
            # A per-topic lower-bound receive offset detects growing backlog or a
            # clock jump. It does not establish absolute one-way transport delay.
            if baseline is not None and abs(offset - baseline) > limit:
                self.rejected += 1
                self.timing_rejections += 1
                if offset < baseline:
                    self.reset_epoch()
                else:
                    self.samples.pop(kind, None)
                return
            self.clock_offsets[kind] = offset if baseline is None else min(offset, baseline)
        received = self.received
        super().observe(message, now)
        if self.received != received and identified and self.identity:
            self.identity.observe(message, now / 1e9)
        if self.received != received and identified and kind in self.observed:
            self.samples[kind] = message, now / 1e9

    def state(self):
        state = FlightState(epoch=self.epoch, at_rest=self.rest_expiry is not None and time.monotonic() <= self.rest_expiry)
        for field, (value, stamp) in self.flow_fields.items():
            setattr(state, field, value)
            state.receipts[field] = stamp
        names = {"HEARTBEAT": "heartbeat", "LOCAL_POSITION_NED": "position", "ATTITUDE": "attitude",
                 "ESTIMATOR_STATUS": "estimator", "EXTENDED_SYS_STATE": "landed",
                 "SYS_STATUS": "battery", "RC_CHANNELS": "rc", "DISTANCE_SENSOR": "distance"}
        for kind, (message, received) in self.samples.items():
            if kind in names:
                state.receipts[names[kind]] = received
            if kind == "HEARTBEAT":
                state.mode = px4_mode(message.custom_mode)
                state.heartbeat_base_mode = message.base_mode
                state.armed = bool(message.base_mode & mav.MAV_MODE_FLAG_SAFETY_ARMED)
                state.system_ok = message.system_status in (mav.MAV_STATE_STANDBY, mav.MAV_STATE_ACTIVE)
            elif kind == "LOCAL_POSITION_NED":
                state.position = message.x, message.y, message.z
                state.velocity = message.vx, message.vy, message.vz
            elif kind == "ATTITUDE":
                state.yaw = message.yaw
                cosine = (math.cos(message.roll) * math.cos(message.pitch)
                          if all(math.isfinite(value) for value in (message.roll, message.pitch)) else float("nan"))
                state.tilt = math.acos(max(-1., min(1., cosine))) if math.isfinite(cosine) else float("nan")
            elif kind == "ESTIMATOR_STATUS":
                state.estimator_flags = message.flags
                state.pred_pos_horiz_rel = bool(message.flags & mav.ESTIMATOR_PRED_POS_HORIZ_REL)
                # CONST_POS_MODE also covers synthetic position aiding. Keep rest unconfirmed.
                state.navigation_valid = (message.flags & NAVIGATION_FLAGS == NAVIGATION_FLAGS and
                                          not message.flags & (mav.ESTIMATOR_GPS_GLITCH | mav.ESTIMATOR_ACCEL_ERROR))
            elif kind == "EXTENDED_SYS_STATE":
                state.landed = message.landed_state == mav.MAV_LANDED_STATE_ON_GROUND
            elif kind == "SYS_STATUS":
                state.battery_v = message.voltage_battery / 1000 if message.voltage_battery != 65535 else 0.
                prearm = mav.MAV_SYS_STATUS_PREARM_CHECK
                # PX4 reports can_arm_mode_flags through health only, not enabled.
                state.prearm_ok = bool(message.onboard_control_sensors_health & prearm)
            elif kind == "DISTANCE_SENSOR":
                state.distance_m = message.current_distance / 100.
                state.distance_valid = (math.isfinite(state.distance_m) and
                                        message.current_distance >= message.min_distance and
                                        message.current_distance <= message.max_distance)
        status, rc = self.samples.get("SYS_STATUS"), self.samples.get("RC_CHANNELS")
        if status and rc:
            flag = mav.MAV_SYS_STATUS_SENSOR_RC_RECEIVER
            state.rc_ok = bool(status[0].onboard_control_sensors_enabled & flag and
                               status[0].onboard_control_sensors_health & flag and
                               rc[0].chancount > 0 and rc[0].rssi != 0)
        return state

    def send(self, message):
        if type(message) is mav.MAVLink_serial_control_message:
            if (message.device != mav.SERIAL_CONTROL_DEV_SHELL or message.flags != mav.SERIAL_CONTROL_FLAG_RESPOND
                    or message.baudrate or message.timeout or not any(message.count == len(q) and bytes(message.data) == q.ljust(70, b"\0")
                               for q in (REST_QUERY, *FLOW_QUERIES))):
                self.blocked += 1
                return False
        if type(message) is mav.MAVLink_set_attitude_target_message:
            packet = {name: getattr(message, name) for name in self.rate_packet_fields}
            thrust_body = getattr(message, "thrust_body", (0., 0., 0.))
            if (not self._valid_rate_packet(packet) or not isinstance(thrust_body, (tuple, list)) or
                    len(thrust_body) != 3 or any(type(value) not in (int, float) or value != 0 for value in thrust_body)):
                self.blocked += 1
                return False
        if type(message) is mav.MAVLink_command_long_message:
            unused = (message.param3, message.param4, message.param5, message.param6, message.param7)
            read_identity = (self.identity is not None and message.command == mav.MAV_CMD_REQUEST_MESSAGE and
                             message.param1 == mav.MAVLINK_MSG_ID_AUTOPILOT_VERSION and
                             message.param2 == 0 and all(value == 0 for value in unused))
            permitted = read_identity or (self.execute and ((message.command == mav.MAV_CMD_COMPONENT_ARM_DISARM and
                          message.param1 == 1 and message.param2 == 0 and all(value == 0 for value in unused)) or
                         (message.command == mav.MAV_CMD_DO_SET_MODE and
                          message.param1 == mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED and message.param2 == 6 and
                          all(value == 0 for value in unused)) or
                         (message.command == mav.MAV_CMD_NAV_LAND and
                          message.param1 == message.param2 == message.param3 == 0 and
                          all(math.isnan(value) for value in (message.param4, message.param5,
                                                             message.param6, message.param7)))))
            if not permitted:
                self.blocked += 1
                return False
        if type(message) in (mav.MAVLink_command_long_message, mav.MAVLink_set_position_target_local_ned_message,
                             mav.MAVLink_param_request_read_message):
            if (message.target_system, message.target_component) != (self.system, self.component):
                self.blocked += 1
                return False
        if type(message) is mav.MAVLink_param_request_read_message:
            name = message.param_id
            if isinstance(name, bytes):
                name = name.decode("ascii", errors="replace")
            if self.identity is None or name not in self.identity.profile["parameters"] or message.param_index != -1:
                self.blocked += 1
                return False
        if type(message) is mav.MAVLink_set_position_target_local_ned_message:
            if (message.coordinate_frame != mav.MAV_FRAME_LOCAL_NED or message.type_mask != POSITION_MASK or
                    not all(math.isfinite(value) for value in (message.x, message.y, message.z, message.yaw))):
                self.blocked += 1
                return False
        if self.sock is None:
            self.blocked += 1
            return False
        try:
            return super().send(message)
        except OSError:
            if self.serial:
                self.disconnect()
            raise

    def _valid_rate_packet(self, packet):
        """Accept only the existing PX4Adapter rate/thrust packet, in body FRD."""
        if (not self.execute or self.rate_thrust_limit_rad_s is None or
                not isinstance(packet, dict) or set(packet) != set(self.rate_packet_fields)):
            return False
        if (type(packet["time_boot_ms"]) is not int or not 0 <= packet["time_boot_ms"] < 2 ** 32 or
                any(type(packet[name]) is not int for name in ("target_system", "target_component", "type_mask")) or
                (packet["target_system"], packet["target_component"], packet["type_mask"]) !=
                (self.system, self.component, 128)):
            return False
        q = packet["q"]
        if not isinstance(q, (list, tuple)) or len(q) != 4:
            return False
        rates = tuple(packet[name] for name in ("body_roll_rate", "body_pitch_rate", "body_yaw_rate"))
        if any(type(value) not in (int, float) or not math.isfinite(value)
               for value in (*q, *rates, packet["thrust"])):
            return False
        return (tuple(q) == (1., 0., 0., 0.) and math.hypot(*rates) <= self.rate_thrust_limit_rad_s and
                all(abs(value) <= float.fromhex("0x1.fffffep+127") for value in rates) and
                0 <= packet["thrust"] <= 1)

    def dispatch(self, action, now):
        if not self.execute or not action["issued_s"] <= now <= action["expires_s"]:
            raise ValueError("Flight output disabled or action expired")
        if action["kind"] == "position":
            message = mav.MAVLink_set_position_target_local_ned_message(
                0, self.system, self.component, mav.MAV_FRAME_LOCAL_NED, POSITION_MASK,
                *action["position_ned_m"], 0, 0, 0, 0, 0, 0, action["yaw_rad"], 0)
        elif action["kind"] == "body_rates":
            if not self._valid_rate_packet(action.get("packet")):
                raise ValueError("Invalid or disabled simulated body-rate packet")
            message = mav.MAVLink_set_attitude_target_message(**action["packet"])
        else:
            parameters = [0.] * 7
            if action["kind"] == "offboard":
                command = mav.MAV_CMD_DO_SET_MODE
                parameters[:2] = [mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, 6]
            elif action["kind"] == "arm":
                command = mav.MAV_CMD_COMPONENT_ARM_DISARM
                parameters[0] = 1.
            elif action["kind"] == "land":
                command = mav.MAV_CMD_NAV_LAND
                parameters[3:] = [float("nan")] * 4
            else:
                raise ValueError("Unsupported mission action")
            message = mav.MAVLink_command_long_message(self.system, self.component, command, 0, *parameters)
        if not self.send(message):
            raise ValueError("Mission message rejected by flight output gate")


def json_state(state):
    def sanitize(value):
        if isinstance(value, dict):
            return {key: sanitize(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [sanitize(item) for item in value]
        return None if isinstance(value, float) and not math.isfinite(value) else value

    return sanitize(asdict(state))


def operate(config, settings, *, execute=False, seconds=5., output=None, mission=None, before_step=None):
    """Run the shared flight lifecycle with one explicitly pinned route extension."""
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or not 0 < seconds <= 30:
        raise ValueError("Read-only check duration must be in (0,30] seconds")
    if execute and (not config["execution_enabled"] or output is None):
        raise ValueError("Execution requires enabled configuration and a new --output directory")
    if execute and (settings.initial_reference_height_m is None or settings.min_battery_voltage_v is None):
        raise ValueError("Ground reference and battery limit must be configured")
    if output is not None and Path(output).exists():
        raise FileExistsError(output)
    visual = config.get("visual")
    reference = config.get("reference")
    rate_response = config.get("rate_response")
    if sum(value is not None for value in (visual, reference, rate_response)) > 1:
        raise ValueError("Only one mission route extension may be selected")
    if visual is not None:
        if (not execute or not isinstance(mission, Mission) or mission.config != settings
                or not callable(before_step)):
            raise ValueError("Visual execution requires its mission and input hook")
    elif reference is not None:
        if (not execute or not isinstance(mission, Mission) or mission.config != settings
                or before_step is not None or not callable(getattr(mission, "observe", None))):
            raise ValueError("Reference execution requires its pinned mission and native state input")
    elif rate_response is not None:
        if (not execute or not isinstance(mission, Mission) or mission.config != settings or
                before_step is not None or not callable(getattr(mission, "diagnostic", None))):
            raise ValueError("Rate response execution requires its explicit diagnostic mission")
    elif mission is not None or before_step is not None:
        raise ValueError("Custom mission hooks require an explicit route configuration")
    profile = config.get("admission")
    if execute or profile is not None:
        if rate_response is not None:
            validate_profile(profile, settings, rate_response=rate_response)
        elif reference is not None:
            validate_profile(profile, settings, reference=reference)
        elif visual is not None:
            validate_profile(profile, settings, visual=visual)
        else:
            validate_profile(profile, settings)
    if output is not None:
        output = Path(output)
        output.mkdir(parents=True, exist_ok=False)
    if mission is None and execute:
        mission = Mission(settings)
    source_hashes = (runner_source_hashes(rate_response=True) if rate_response is not None else
                     runner_source_hashes(reference=True) if reference is not None else
                     runner_source_hashes(visual=True) if visual is not None else runner_source_hashes())
    started, samples = time.monotonic(), 0
    trace = (output / "trace.jsonl").open("x") if output else None
    recorded_bytes = 0
    result, interrupted, admitted = {}, False, False
    input_status = None
    identity = {"status": "NOT_CONFIGURED", "errors": ["identity_profile_missing"]}
    try:
        reference_link = ({} if reference is None else dict(timesync=reference["timesync"],
                          rate_thrust_limit_rad_s=mission.rate_thrust_limit_rad_s))
        if rate_response is not None:
            reference_link = dict(rate_thrust_limit_rad_s=mission.rate_thrust_limit_rad_s)
        with FlightLink(config["link"], settings, execute=execute, admission=profile, **reference_link) as link:
            while True:
                try:
                    cycle = time.monotonic()
                    link.poll()
                    state = link.state()
                    if reference is not None:
                        mission.observe(link.status(), time.monotonic_ns())
                    if before_step is not None:
                        input_status = before_step()
                    now = time.monotonic()
                    stable_since = mission.stable_since if mission else None
                    if settings.flow_transition_enabled:
                        link.request_rest(now)
                    link.request_identity(now)
                    identity = link.identity_status(now)
                    if execute and identity["status"] != "PASS" and not admitted:
                        if now - started > profile["timeout_s"]:
                            raise ValueError("Identity admission blocked: " + ",".join(identity["errors"]))
                        actions = []
                    elif execute:
                        admitted = True
                        if identity["status"] != "PASS" and mission.phase not in ("ABORT_LAND", *mission.terminal):
                            actions = mission.abort("identity_invalidated:" + ",".join(identity["errors"]), state, now)
                        else:
                            actions = mission.step(state, now)
                    else:
                        actions = []
                    for action in actions:
                        link.dispatch(action, time.monotonic())
                    if trace:
                        sample = {"elapsed_s": now - started, "evaluated_monotonic_s": now,
                                  "settle_started_monotonic_s": stable_since,
                                  "phase": mission.phase if mission else "CHECK",
                                  "state": json_state(state), "actions": actions,
                                  "identity_status": identity["status"]}
                        if before_step is not None:
                            sample.update(visual_observation=input_status["observation"],
                                          visual_input={key: value for key, value in input_status.items() if key != "observation"},
                                          yaw_setpoint_rad=mission.yaw, reference_ned_m=mission.reference,
                                          goal_ned_m=mission.goal)
                        if reference is not None:
                            sample.update(reference_observation=mission.diagnostic(),
                                          reference_ned_m=mission.reference, goal_ned_m=mission.goal)
                        if rate_response is not None:
                            sample.update(rate_response_observation=mission.diagnostic(),
                                          reference_ned_m=mission.reference, goal_ned_m=mission.goal)
                        record = json.dumps(sample, allow_nan=False) + "\n"
                        recorded_bytes += len(record.encode())
                        if recorded_bytes > 8 * 1024 * 1024:
                            raise ValueError("Trace capacity exceeded")
                        trace.write(record)
                    samples += 1
                    if (execute and mission.phase in mission.terminal) or (not execute and now - started >= seconds):
                        break
                    time.sleep(max(0., 1 / settings.rate_hz - (time.monotonic() - cycle)))
                except KeyboardInterrupt:
                    if not execute or interrupted:
                        raise
                    interrupted = True
                    for action in mission.abort("operator_interrupt", link.state(), time.monotonic()):
                        link.dispatch(action, time.monotonic())
                except (OSError, ValueError) as error:
                    if execute:
                        try:
                            for action in mission.abort(f"runtime_error:{error}", link.state(), time.monotonic()):
                                link.dispatch(action, time.monotonic())
                        except (OSError, ValueError):
                            pass
                    raise
            errors = health_errors(state, time.monotonic(), settings, preflight=True) if not execute else []
            if not execute and profile is not None and identity["status"] != "PASS":
                errors += identity["errors"]
            result = {"passed": mission.phase == "COMPLETE" if execute else not errors,
                      "phase": mission.phase if execute else "CHECK", "reason": mission.reason if execute else errors,
                      "sent": link.sent, "blocked": link.blocked, "received": link.received,
                      "transport_disconnects": link.disconnects, "transport_reconnects": link.reconnects,
                      "final_state": json_state(state), "transitions": mission.transitions if execute else []}
    except (OSError, ValueError, KeyboardInterrupt) as error:
        result = {"passed": False, "phase": "FAILED", "reason": f"{type(error).__name__}: {error}",
                  "landing_confirmation": "NOT_CONFIRMED", "sent": link.sent if "link" in locals() else 0,
                  "transitions": mission.transitions if execute else []}
    finally:
        if trace:
            trace.close()
        if "link" in locals():
            # A write failure may reset admission after the last normal loop sample.
            identity = link.identity_status(time.monotonic())
            result.update(transport_disconnects=link.disconnects, transport_reconnects=link.reconnects,
                          timing_rejections=link.timing_rejections)
    unchanged = sources_match(source_hashes)
    if not unchanged:
        result["passed"] = False
        result["reason"] = "source_changed_during_run"
    result.update(run_type=("explicit_MAVLink_mission_candidate" if execute else
                            "read_request_identity_check" if profile is not None else "receive_only_check"),
                  qualification="NOT_QUALIFIED", samples=samples, config=config,
                  elapsed_s=time.monotonic() - started,
                  started_monotonic_s=started,
                  source_sha256=source_hashes, sources_unchanged=unchanged,
                  identity_admission=identity,
                  firmware_identity=identity.get("firmware", "NOT_CAPTURED"),
                  parameter_snapshot=identity.get("parameters", "NOT_CAPTURED"))
    if before_step is not None:
        result["visual"] = input_status
    if reference is not None:
        result["reference"] = mission.summary()
        if not result["reference"]["sources_unchanged"]:
            result.update(passed=False, reason="reference_source_changed_during_run")
    if rate_response is not None:
        result["rate_response"] = mission.summary()
        if not result["rate_response"]["sources_unchanged"]:
            result.update(passed=False, reason="rate_response_source_changed_during_run")
    if output:
        (output / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    return result
