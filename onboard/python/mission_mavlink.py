"""Shared PX4 wire conventions. The caller owns the link, clocks and authority."""
import math
import re

from pymavlink import mavutil

M = mavutil.mavlink


def px4_mode(heartbeat):
    """pymavlink can label PX4 main mode 6 UNKNOWN depending on the base flags."""
    main = (heartbeat.custom_mode >> 16) & 0xff
    return "OFFBOARD" if main == 6 else mavutil.mode_string_v10(heartbeat)


def heartbeat(link):
    link.mav.heartbeat_send(M.MAV_TYPE_ONBOARD_CONTROLLER, M.MAV_AUTOPILOT_INVALID, 0, 0, 0)


def query_topic(link, topic):
    data = f"\nlistener {topic} -n 1\n".encode()
    link.mav.serial_control_send(M.SERIAL_CONTROL_DEV_SHELL, M.SERIAL_CONTROL_FLAG_RESPOND,
                                 0, 0, len(data), data.ljust(70, b"\0"))


def topic_fields(buffer, topic):
    """Parse only complete, typed lines of one PX4 shell response, never a later topic."""
    body = buffer.replace(b"\r", b"").partition(f"TOPIC: {topic}\n".encode())[2].partition(b"TOPIC:")[0]
    age = re.search(rb"(?m)^ +timestamp: (\d{1,20}) \((\d+(?:\.\d+)?) seconds ago\)", body)
    if not age or not math.isfinite(float(age[2])):
        return None
    fields = {}
    for key, token in re.findall(rb"(?m)^ +([a-z_]+): (True|False|\d{1,20})\n", body):
        if key in (b"time_last_fuse", b"xy_reset_counter") and token.isdigit():
            fields[key.decode()] = int(token)
        elif key in (b"cs_opt_flow", b"xy_valid", b"local_position_invalid",
                     b"offboard_control_signal_lost") and not token.isdigit():
            fields[key.decode()] = token == b"True"
    return int(age[1]), float(age[2]), fields


def position(link, target, stamp_ms, goal, yaw, climb=0.0):
    """Yaw in radians, climb positive up. PX4 expects down-positive NED velocity."""
    link.mav.set_position_target_local_ned_send(
        stamp_ms, *target, M.MAV_FRAME_LOCAL_NED, 0x9D8 if climb else 0x9F8,
        *goal, 0, 0, -climb, 0, 0, 0, yaw, 0)


def request_land(link, target):
    link.mav.command_long_send(*target, M.MAV_CMD_NAV_LAND, 0, 0, 0, 0,
                               math.nan, math.nan, math.nan, math.nan)


class LandingEvidence:
    """Track one NAV_LAND request. Physical touchdown is checked separately."""

    def __init__(self, component):
        self.component = component
        self.ack = None
        self.interrupted = False

    def observe(self, mode, armed):
        if armed and mode not in ("OFFBOARD", "LAND", "AUTO LAND"):
            self.interrupted = True

    def acknowledge(self, msg):
        if (msg.command != M.MAV_CMD_NAV_LAND or getattr(msg, "target_system", 0) not in (0, 245)
                or getattr(msg, "target_component", 0) not in (0, self.component)):
            return
        # A rejection is final, even if another ACK arrives in the same batch.
        if self.ack in (None, M.MAV_RESULT_IN_PROGRESS) or (
                self.ack == M.MAV_RESULT_ACCEPTED and msg.result != M.MAV_RESULT_IN_PROGRESS):
            self.ack = int(msg.result)

    @property
    def error(self):
        if self.interrupted:
            return "control changed during landing"
        if self.ack in (None, M.MAV_RESULT_IN_PROGRESS):
            return "landing command unconfirmed"
        if self.ack != M.MAV_RESULT_ACCEPTED:
            return f"landing rejected (MAV_RESULT {self.ack})"
        return None
