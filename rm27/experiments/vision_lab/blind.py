"""Suppress measurements at the consumer boundary. Not a re-run of the native filter.

For each onset, integrate one trajectory to 3 s without further camera deliveries.
Expired estimates are saved for offline error analysis and never re-admitted.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from .estimate import Inputs, schedule
from .runtime.fusion import Perception
from .evaluate import Align, lines
from .native import probe
from .scene import ORIGIN, Scene

STARTS_MS = (4200, 5150, 6400)
CHECKS_MS = (0, 50, 100, 200, 300, 400, 450, 500, 750, 1000, 2000, 3000)
MODES = ("plate_only", "all_visual", "bias_step", "declared_clip")


def trial(src, rows, onset, mode):
    runtime = Perception(src.rig)
    queue = iter(schedule(rows, src.fps, "recorded"))
    pending = next(queue, None)
    origin = None
    for i, ts in enumerate(src.imu_t):
        t = int(ts)
        if t > onset+3_000_000_000:
            break
        # Bias step in the body frame is a stress input, not a sensor specification.
        reading = src.imu[i].copy()
        if mode == "bias_step" and t >= onset:
            reading += [.008, -.012, .004, .25, -.12, .08]
        clipped = mode == "declared_clip" and t == onset+30_000_000
        if clipped:
            reading[5] = 24.
        runtime.inertial(t, i, reading, saturated=clipped)
        while pending and pending[0] <= t:
            row = pending[1]
            if t < onset or mode == "plate_only":
                if t >= onset:
                    row = {k: v for k, v in row.items() if k != "board"}
                event = runtime.camera(t, row)
                if origin is None and event["status"] == "accepted":
                    origin = row
            pending = next(queue, None)
        dt = t-onset
        if dt >= 0 and dt % 1_000_000 == 0 and dt//1_000_000 in CHECKS_MS:
            yield origin, runtime.state(t)


def run(base, source, out):
    cv2.setNumThreads(1)
    src = Inputs(base/"inputs")
    receipt = json.loads((source/"receipt.json").read_text())
    if (src.hashes != receipt["sources"]
            or probe.digest(source/"observations.jsonl") != receipt["observation_sha256"]):
        raise ValueError("unmatched native stream")
    rows = list(lines(source/"observations.jsonl"))
    if any(r["seq"] != i or r["ts"] != stamp for i, (r, stamp) in enumerate(zip(rows, src.t, strict=True))):
        raise ValueError("inconsistent frame clock")
    config = json.loads((base/"reference.json").read_text())["recipe"]
    config.pop("fps")
    scene = Scene(**config)
    out.mkdir()
    with (out/"errors.jsonl").open("x") as f:
        for start in STARTS_MS:
            onset = ORIGIN+start*1_000_000
            for mode in MODES:
                for origin, state in trial(src, rows, onset, mode):
                    t = state["ts"]
                    record = dict(mode=mode, onset_ms=start, elapsed_ms=(t-onset)//1_000_000,
                                  status="ok" if state["usable"] else state["reasons"][0],
                                  visual_age_ms=state.get("age_ms"), usable=state["usable"],
                                  anchor=state.get("anchor", {}).get("status"))
                    if origin and "p" in state:
                        align = Align(scene, origin)
                        tr = scene.motion(t)
                        for name, field in (("hold", "hold"), ("cv", "constant_velocity"), ("imu", "p")):
                            record[name+"_mm"] = align.position_error(state[field], tr.p)
                        record["deg"] = align.rotation_error(state["R"], tr.R)
                        if record["anchor"] == "projected":
                            p, _ = scene.geometry(t)
                            record["anchor_mm"] = float(1000*np.linalg.norm(state["anchor"]["position"]-p))
                    f.write(json.dumps(record, allow_nan=False)+"\n")
    (out/"receipt.json").write_text(json.dumps(dict(
        source=receipt["observation_sha256"], modes=MODES, starts_ms=STARTS_MS,
        checkpoints_ms=CHECKS_MS, scope="post_filter_exclusion", max_admitted_age_ms=500))+"\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for field in ("base", "source", "out"):
        ap.add_argument(field, type=Path)
    run(**vars(ap.parse_args()))
