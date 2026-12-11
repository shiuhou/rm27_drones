"""Passive MAVLink telemetry snapshot for the RK3576 hover bench."""
import argparse
import json
import math
import time
from pathlib import Path

from pymavlink import mavutil


def observe(link, seconds, config):
    end = time.monotonic() + seconds
    samples = {}
    while time.monotonic() < end:
        msg = link.recv_match(blocking=True, timeout=max(0, end - time.monotonic()))
        if msg is None or (msg.get_srcSystem(), msg.get_srcComponent()) != (
            config["system_id"], config["component_id"]
        ):
            continue
        kind = msg.get_type()
        now = time.monotonic()
        if kind == "HEARTBEAT":
            samples["mode"] = now, mavutil.mode_string_v10(msg)
            samples["armed"] = now, bool(msg.base_mode & 128)
        elif kind == "ATTITUDE":
            cosine = math.cos(msg.roll) * math.cos(msg.pitch)
            if math.isfinite(cosine):
                samples["tilt_deg"] = now, math.degrees(math.acos(max(-1, min(1, cosine))))
        elif kind == "DISTANCE_SENSOR" and msg.orientation == 25:
            if 0 < msg.min_distance <= msg.current_distance <= msg.max_distance:
                samples["dist_m"] = now, msg.current_distance / 100
            else:
                samples.pop("dist_m", None)
        elif kind == "SYS_STATUS":
            samples["batt_v"] = now, msg.voltage_battery / 1000 if 0 < msg.voltage_battery < 65535 else None
    now = time.monotonic()
    result = {key: value if now - stamp <= 2 else None for key, (stamp, value) in samples.items()}
    for key in ("mode", "armed", "tilt_deg", "dist_m", "batt_v", "cs_opt_flow", "xy_valid"):
        result.setdefault(key, None)
    result["heartbeat_fresh"] = result["armed"] is not None
    result["preflight"] = (
        result["armed"] is False and result["tilt_deg"] is not None
        and result["dist_m"] is not None and result["batt_v"] is not None
        and result["batt_v"] >= config["min_battery_voltage_v"]
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check"])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=5)
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be positive and finite")
    config = json.loads(args.config.read_text())
    link = mavutil.mavlink_connection(config["device"], baud=config["baud"])
    try:
        result = observe(link, args.seconds, config)
        print(json.dumps(result, indent=2, allow_nan=False))
        raise SystemExit(0 if result["preflight"] else 1)
    finally:
        link.close()
