"""Print PX4 optical-flow bench observations as JSON lines."""
import argparse
import json
import re
import time

from pymavlink import mavutil

M = mavutil.mavlink
QUERIES = (
    ("estimator_status_flags", "cs_opt_flow"),
    ("estimator_aid_src_optical_flow", "time_last_fuse"),
    ("vehicle_local_position", "xy_valid"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--height-cm", type=float, required=True)
    parser.add_argument("--seconds", type=int, default=25)
    args = parser.parse_args()
    link = mavutil.mavlink_connection("/dev/ttyS6", baud=921600,
                                      source_system=245, source_component=191)
    start = time.monotonic()
    armed = None
    heartbeat_at = -float("inf")
    next_query = next_print = start
    index = 0
    pending = None
    buffer = b""
    readings = {}
    try:
        while (now := time.monotonic()) < start + args.seconds:
            msg = link.recv_match(blocking=True, timeout=0.05)
            now = time.monotonic()
            if msg and (msg.get_srcSystem(), msg.get_srcComponent()) == (1, 1):
                kind = msg.get_type()
                if kind == "HEARTBEAT":
                    armed = bool(msg.base_mode & M.MAV_MODE_FLAG_SAFETY_ARMED)
                    heartbeat_at = now
                    if armed:
                        raise SystemExit("PX4 is armed; ending static capture.")
                elif kind == "DISTANCE_SENSOR" and msg.orientation == M.MAV_SENSOR_ROTATION_PITCH_270:
                    readings["tof_m"] = msg.current_distance / 100, now
                elif kind == "OPTICAL_FLOW_RAD":
                    readings["flow_quality"] = msg.quality, now
                elif (kind == "SERIAL_CONTROL" and pending
                      and msg.device == M.SERIAL_CONTROL_DEV_SHELL
                      and msg.flags & M.SERIAL_CONTROL_FLAG_REPLY):
                    topic, field = pending
                    buffer = (buffer + bytes(msg.data[:msg.count])).replace(b"\r", b"")[-8192:]
                    body = buffer.partition(f"TOPIC: {topic}\n".encode())[2]
                    match = re.search(rb"(?m)^\s+" + field.encode() + rb": (True|False|\d+)\n", body)
                    stamp = re.search(rb"(?m)^\s+timestamp: (\d+)", body)
                    if match and stamp:
                        token = match[1]
                        readings[field] = (token == b"True" if token in (b"True", b"False")
                                           else int(token)), now
                        readings[field + "_px4_us"] = int(stamp[1]), now
                        pending = None
            fresh_heartbeat = now - heartbeat_at <= 2
            if now >= next_query and armed is False and fresh_heartbeat:
                pending = QUERIES[index % len(QUERIES)]
                index += 1
                buffer = b""
                command = f"\nlistener {pending[0]} -n 1\n".encode()
                link.mav.serial_control_send(M.SERIAL_CONTROL_DEV_SHELL,
                                             M.SERIAL_CONTROL_FLAG_RESPOND, 0, 0,
                                             len(command), command.ljust(70, b"\0"))
                next_query = now + 0.45
            if now >= next_print:
                row = {"t_s": round(now - start, 2), "height_cm": args.height_cm,
                       "armed": armed if fresh_heartbeat else None}
                for field in ("tof_m", "flow_quality", *(pair[1] for pair in QUERIES)):
                    value, stamp = readings.get(field, (None, 0))
                    row[field] = value if now - stamp <= 2 else None
                    if field in dict(QUERIES).values():
                        row[field + "_px4_us"] = readings.get(field + "_px4_us", (None, 0))[0] if row[field] is not None else None
                print(json.dumps(row), flush=True)
                next_print = now + 1
    finally:
        link.close()


if __name__ == "__main__":
    main()
