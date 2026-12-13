"""Passive MAVLink telemetry snapshot for the RK3576 hover bench."""
import argparse
import json
import math
import time
from pathlib import Path

from pymavlink import mavutil


try:
    from .simple_hover import Hover
except ImportError:
    from simple_hover import Hover


def observe(link, seconds, config):
    """Compatibility entry point for the same passive check as simple_hover."""
    flight = Hover(link, config, time.monotonic(), execute=False)
    end = flight.start + seconds
    while time.monotonic() < end:
        msg = link.recv_match(blocking=True, timeout=max(0, end - time.monotonic()))
        if msg is None:
            break
        flight.receive(msg, time.monotonic())
    result = flight.summary(time.monotonic())
    result["heartbeat_fresh"] = result["armed"] is not None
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
        raise SystemExit(0 if result["telemetry_ready"] else 1)
    finally:
        link.close()
