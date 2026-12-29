"""Causal, sensor-only replay of native snapshots under a specified delivery schedule.

Uses the VIO owner's actual propagation/validity implementation. Time provenance
is verified only within this synthetic clock. No controller consumes these rows.
"""
import argparse
import json
from pathlib import Path

import cv2
from .native import ARCHIVE, probe
from .replay import Inputs
from .runtime.fusion import (
    DELIVERY_NS, POLICY, Perception, admission as admission, as_graphic as as_graphic,
    camera_pose as camera_pose, clock as clock, correction as correction, rotation_wxyz as rotation_wxyz,
)


def schedule(rows, fps, delay):
    if delay == "recorded":
        path = ARCHIVE/f"board01/results/{fps}-1-rows-C/frames.jsonl"
        historical = [json.loads(s) for s in path.read_text().splitlines()]
        if len(rows) != len(historical) or any(
                a["ts"] != b["ts"] or a["seq"] != b["seq"] for a, b in zip(rows, historical)):
            raise ValueError("wrong delay trace")
        lags = [r["age_us"]*1000 for r in historical]
    elif delay == "measured":
        # Join only same-exposure results. A missing or expired latest-only
        # colour result cannot delay or invalidate an ordered VIO correction.
        lags = []
        for row in rows:
            if row["available_ns"] != row["imu_end_ns"]+row["vio_elapsed_ns"]:
                raise ValueError("bad measured completion time")
            lag = row["available_ns"]-row["ts"]
            if "board" in row:
                branch = row["tracking_elapsed_ns"]
                if not 0 <= branch <= DELIVERY_NS:
                    row.pop("board")
                else:
                    lag = max(lag, branch)
            lags.append(lag)
    else:
        lags = [int(delay)*1_000_000]*len(rows)
    last = -1
    for row, lag in zip(rows, lags):
        if lag < 0:
            raise ValueError("negative lag")
        # Preserve producer ordering. Never use the state until the last IMU
        # bracketing its camera stamp and the recorded processing time have passed.
        last = max(last, row["ts"]+lag, row["imu_end_ns"])
        yield last, row


def estimate(inputs, run, out, delay="recorded", flow=True):
    cv2.setNumThreads(1)
    src = Inputs(inputs)
    receipt = json.loads((run/"receipt.json").read_text())
    if receipt["sources"] != src.hashes or receipt.get("observation_sha256") != probe.digest(run/"observations.jsonl"):
        raise ValueError("observation sources differ")
    rows = [json.loads(s) for s in (run/"observations.jsonl").read_text().splitlines()]
    if (len(rows) != len(src.t) or any(
            r["seq"] != i or r["ts"] != src.t[i] or r["imu_end_ns"] != src.imu_t[r["imu"]-1]
            or "newest_feature_ns" not in r for i, r in enumerate(rows))):
        raise ValueError("missing or misaligned snapshot")
    queue = iter(schedule(rows, src.fps, delay))
    pending = next(queue, None)
    runtime = Perception(src.rig)
    out.mkdir()
    j = 0
    with (out/"events.jsonl").open("x") as events, (out/"state.jsonl").open("x") as states, \
            (out/"flow.jsonl").open("x") as flows:
        for i, sensor_time in enumerate(src.imu_t):
            t = int(sensor_time)
            runtime.inertial(t, i, src.imu[i])
            while pending and pending[0] <= t:
                event = runtime.camera(t, pending[1])
                events.write(json.dumps(event, allow_nan=False)+"\n")
                pending = next(queue, None)
            output = (t-probe.ORIGIN_NS) % 10_000_000 == 0
            frame = flow and j < len(src.flow_t) and src.flow_t[j] == t
            if output or frame:
                state = runtime.state(t)
                if output:
                    states.write(json.dumps(state, allow_nan=False)+"\n")
                if frame:
                    row = runtime.downward(state, src.floor[j], src.ranges[j])
                    flows.write(json.dumps(row, allow_nan=False)+"\n")
                    j += 1
        if pending:
            for _, r in [pending, *queue]:
                events.write(json.dumps(dict(seq=r["seq"], ts=r["ts"], status="outside_window"))+"\n")
    if flow and j != len(src.flow_t):
        raise ValueError("missing flow exposure")
    (out/"schedule.json").write_text(json.dumps(dict(synthetic=True, delay=delay,
        sensor_sha256=receipt["sensor_sha256"], observation_sha256=receipt["observation_sha256"],
        delivery_limit_ns=DELIVERY_NS,
        visual_age_limit_ns=POLICY.max_visual_age_ns))+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("inputs", "run", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--delay", default="recorded")
    p.add_argument("--no-flow", dest="flow", action="store_false")
    estimate(**vars(p.parse_args()))
