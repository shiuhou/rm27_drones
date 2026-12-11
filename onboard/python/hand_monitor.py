"""Record incoming PX4 MAVLink traffic and timestamped EKF listener observations."""
import argparse
import json
import time
from pathlib import Path

from simple_hover import Hover, mavutil

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--seconds", type=float, default=180)
parser.add_argument("--config", type=Path, default=Path("simple_hover.json"))
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
cfg = json.loads(args.config.read_text())
with args.output.open("x", buffering=1) as out:
    link = mavutil.mavlink_connection(cfg["device"], baud=cfg["baud"],
                                      source_system=245, source_component=191)
    start = time.monotonic()
    probe = Hover(link, cfg, start, False)
    try:
        while time.monotonic() - start < args.seconds:
            now = time.monotonic()
            probe.query(now)
            msg = link.recv_match(blocking=True, timeout=0.02)
            if msg is None or (msg.get_srcSystem(), msg.get_srcComponent()) != probe.target:
                continue
            now = time.monotonic()
            probe.receive(msg, now)
            record = {"rx_monotonic": now, "message": msg.to_dict()}
            if msg.get_type() == "SERIAL_CONTROL":
                record["flags"] = {key: probe.get(key, now, 1) for key in probe.flag_timestamp_us}
                record["px4_timestamp_us"] = dict(probe.flag_timestamp_us)
            print(json.dumps(record, default=str), file=out)
    finally:
        link.close()
