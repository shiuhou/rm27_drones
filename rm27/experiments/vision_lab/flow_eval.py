"""Compare short- and long-baseline flow against the same duration of recorded motion."""
import argparse
from collections import Counter
from pathlib import Path
import json

import cv2
import numpy as np

from rm27.perception.downward_flow import DownwardFlow
from rm27.perception.flow_window import FlowWindow
from .flight_sensors import FLOW_OFFSET, write
from .scene import Floor, STEP
from .evaluate import distribution, lines


def compare(folder, out):
    cv2.setNumThreads(1)
    result = json.loads((folder/"result.json").read_text())
    if not result.get("t"):
        raise ValueError("closed run required")
    def load(name):
        return list(lines(folder/(name+".jsonl")))
    samples, poses, controls = map(load, ("sensor_packets", "physics", "decisions"))
    if len(poses) != len(samples) or len(samples) != len(controls):
        raise ValueError("broken sensor trace")
    short = DownwardFlow(Floor.camera, 0)
    window = FlowWindow(Floor.camera, 0)
    Q = np.array(json.loads((folder/"offline.json").read_text())["local_to_world"])
    def raw(row):
        return row.get("vio_input", row["estimate"])
    measurements = []
    for i, (s, d) in enumerate(zip(samples, controls)):
        if s["index"] != i or d["index"] != i or s["flow"] != (i % 5 == 0):
            raise ValueError("misaligned camera stream")
        if not s["flow"] or not d["status"]["usable"]:
            continue
        gray = cv2.imread(str(folder/f"camera/down_{i:05d}.png"), cv2.IMREAD_GRAYSCALE)
        attitude = np.asarray(raw(d)["R"])@Floor.R_id
        args = (0, i*STEP, gray, s["range_m"], attitude)
        for k, f in ((5, short.observe(*args)), (20, window.observe(*args).flow)):
            r = dict(t=i*.005, interval_ms=k*5, phase=d["phase"], status=f.status)
            if f.velocity_xy is not None:
                def lever(e):
                    return np.asarray(e["R"])@FLOW_OFFSET
                history = [raw(c) for c in controls[i-k:i+1]]
                if any(e is None for e in history):
                    raise ValueError("velocity unavailable")
                dt = k*STEP*1e-9
                delta = lever(history[-1])-lever(history[0])
                speeds = np.array([e["v"] for e in history])
                velocity = ((speeds[:-1]+speeds[1:])*.5).mean(axis=0)+delta/dt
                r.update(velocity=f.velocity_xy, residual_m_s=np.linalg.norm(f.velocity_xy-velocity[:2]))
            measurements.append((i, k, r))
    # The matching interval reference below does not affect measurement availability.
    points = np.array([p["p"]+np.asarray(p["R"])@FLOW_OFFSET for p in poses])@Q
    out.mkdir()
    with (out/"comparisons.jsonl").open("x") as file:
        for i, k, r in measurements:
            if "velocity" in r:
                speed = (points[i, :2]-points[i-k, :2])/(.005*k)
                r.update(actual=speed, error_m_s=np.linalg.norm(speed-r["velocity"]))
            write(file, r)
    summary = {}
    for phase in ["all", *sorted({r["phase"] for _, _, r in measurements})]:
        entry = {}
        for k in (5, 20):
            g = [r for _, n, r in measurements if k == n and phase in ("all", r["phase"])]
            valid = [r for r in g if r.get("residual_m_s", np.inf) < .28]
            entry[k*5] = dict(samples=len(g), status=dict(Counter(r["status"] for r in g)),
                              raw_m_s=distribution(r.get("error_m_s") for r in g),
                              consistent_m_s=distribution(r["error_m_s"] for r in valid))
        summary[phase] = entry
    (out/"summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False)+"\n")
    print(folder.name, summary.get("TRANSIT", summary["all"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    compare(**vars(p.parse_args()))
