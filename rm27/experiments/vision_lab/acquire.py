"""Create an immutable synthetic input directory plus a separate scoring reference."""
import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from dataclasses import asdict

from .scene import Scene, Floor, ORIGIN, STEP, SIDE


def record(dst, seed, fps, degraded, wide, pitch, side=SIDE, near_field=False):
    if not np.isfinite(pitch) or not -10 <= pitch <= 60:
        raise ValueError("invalid fixture pitch")
    cv2.setNumThreads(1)
    scene = Scene(seed, degraded, wide=wide, pitch=pitch, side=side, near_field=near_field)
    floor = Floor(scene)
    rng = np.random.default_rng(seed+11)
    dst.mkdir()
    inp = dst/"inputs"
    inp.mkdir()
    config = dict(camera=asdict(scene.camera), R_ic=scene.R_ic.tolist(), p_ic=scene.p_ic.tolist(),
                  flow_camera=asdict(floor.camera), R_id=floor.R_id.tolist(),
                  clock="synthetic_ns", graphic_side_m=side, fps=fps, imu_hz=200, flow_hz=40, epoch=0)
    (inp/"rig.json").write_text(json.dumps(config, indent=2)+"\n")
    camera_t = ORIGIN + np.rint(np.arange(fps*10)*1e9/fps).astype(np.int64)
    imu_t = np.arange(ORIGIN-STEP, ORIGIN+10*10**9+STEP, STEP)
    imu = np.array([scene.imu(int(t), rng) for t in imu_t])
    flow_t = np.arange(ORIGIN, ORIGIN+10*10**9, 25_000_000)
    truth = []
    with (inp/"front.bgr").open("xb") as out:
        for t in camera_t:
            bgr, label = scene.render(int(t))
            out.write(bgr)
            truth.append(label)
    ranges, flow_truth = [], []
    with (inp/"down.gray").open("xb") as out:
        for t in flow_t:
            pixels, dist, label = floor.render(int(t))
            out.write(pixels)
            ranges.append(dist)
            flow_truth.append(label)
    np.savez(inp/"timeseries.npz", camera_t=camera_t, imu_t=imu_t, imu=imu,
             flow_t=flow_t, ranges=ranges)
    recipe = dict(seed=seed, degraded=degraded, wide=wide, pitch=pitch, fps=fps, side=side, near_field=near_field)
    (dst/"reference.json").write_text(json.dumps(dict(recipe=recipe, frames=truth, flow=flow_truth),
                                                  allow_nan=False)+"\n")
    digests = {p.name: hashlib.file_digest(p.open("rb"), "sha256").hexdigest() for p in sorted(inp.iterdir())}
    (inp/"sha256.json").write_text(json.dumps(digests, indent=2)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dst", type=Path)
    p.add_argument("--seed", type=int, default=41)
    p.add_argument("--fps", type=int, choices=(20, 30), default=20)
    p.add_argument("--degraded", action="store_true")
    p.add_argument("--wide", action="store_true")
    p.add_argument("--pitch", type=float, default=12.)
    p.add_argument("--side", type=float, default=SIDE)
    p.add_argument("--near-field", action="store_true")
    record(**vars(p.parse_args()))
