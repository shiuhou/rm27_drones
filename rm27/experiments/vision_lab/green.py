"""Synthetic-only pixel stress test, independent of VIO. One detector per mode."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
TRACKING = ROOT / "components/rm27_tracking_rk3576"
TOOLS = TRACKING / "detector/tools/video_replay"
sys.path.insert(0, str(TOOLS))
from benchmark_shared import pixel_session
from rm27_tracking.pipeline import FrameStamp

FPS = 20
CASES = ("bright", "dim", "clipped", "glare", "blur", "fast", "jitter",
         "near", "small3", "small5", "small7", "ramp", "twin", "cross",
         "white", "yellow", "green_card", "edge", "dark", "identical_decoy",
         "gap50", "gap300", "gap500", "gap1000")


def synthetic_stamp(epoch, seq, ts):
    return FrameStamp(seq, epoch, seq, ts, "synthetic", "render_time",
                      time.monotonic_ns(), None, None)


def green_session(binary, mode, **kwargs):
    cmd = [str(binary), "--config", str(TOOLS / "simulation_green.conf"), f"--pixel-{mode}"]
    return pixel_session(cmd, backend=f"pixel-{mode}", **kwargs)


def measure(request, stamp, bgr):
    t0 = time.perf_counter_ns()
    kind, p = request(stamp, bgr)
    return {"kind": kind, "xy": [p["center"][k] for k in ("x", "y")] if kind == "measured" else None,
            "wall_us": (time.perf_counter_ns() - t0) // 1000}


def background(rng):
    # A mix of shaded, bright and coloured patches with independent sensor noise.
    v = cv2.resize(rng.integers(14, 126, (18, 24), np.uint8), (640, 480))
    rgb = cv2.cvtColor(v, cv2.COLOR_GRAY2BGR)
    return cv2.add(rgb, cv2.resize(rng.integers(0, 30, (13, 15, 3), np.uint8), (640, 480)))


def frames(case, seed):
    rng = np.random.default_rng(seed)
    bg = background(rng)
    phi = rng.uniform(0, 2*np.pi)
    offset = rng.uniform(-40, 40)
    for i in range(48):
        x = round(186 + 5*i + offset)
        y = round(240 + 32*np.sin(i/10 + phi))
        radius = int(7 + seed % 4)
        color = (15, 242, 21)
        image = np.roll(bg, i, axis=1)
        absent = case in ("white", "yellow", "edge", "dark", "green_card", "identical_decoy")
        if case.startswith("gap"):
            absent = 12 <= i < 12 + int(case[3:]) * FPS // 1000
        if case in ("dim", "ramp"):
            image = cv2.convertScaleAbs(image, alpha=.34)
            g = 105 + 23*np.sin(i/8 + phi) if case == "dim" else 160 + 90*np.sin(i/6 + phi)
            color = (15, round(g), 22)
        if case == "fast":
            x = round(320 + 230*np.sin(.157*i + phi))
        if case == "jitter":
            x += round(8*np.sin(i*2.5))
            y += round(7*np.sin(i))
        if case == "near":
            radius = 40
        if case.startswith("small"):
            radius = int(case[-1])//2
        if case == "glare":
            image = cv2.convertScaleAbs(image, alpha=1.35, beta=45)
            cv2.circle(image, (x + radius+6, y), 7, (245, 248, 240), -1)
        if case == "white":
            cv2.circle(image, (x, y), radius, (250, 252, 248), -1)
        if case == "yellow":
            cv2.circle(image, (x, y), radius, (11, 235, 239), -1)
        if case == "green_card":
            cv2.rectangle(image, (x-11, y-11), (x+11, y+11), (15, 155, 22), -1)
        if case == "edge":
            cv2.circle(image, (1, y), radius, color, -1)
        if case == "identical_decoy":
            cv2.circle(image, (x, y), radius, color, -1)
        if case == "twin":
            cv2.circle(image, (x+135, y), radius, color, -1)
        if case == "cross" and i >= 10:
            cv2.circle(image, (x + 10*(28-i), y+7), radius, color, -1)
        if not absent:
            cv2.circle(image, (x, y), radius, color, -1)
            if case == "clipped":
                cv2.circle(image, (x, y), int(radius*.72), (251, 255, 249), -1)
        if case == "blur":
            image = cv2.blur(image, (13, 3))
        else:
            image = cv2.GaussianBlur(image, (3, 3), .67)
        noise = rng.integers(0, 7, image.shape, np.uint8)
        image = cv2.add(image, noise)
        target = None if absent or case == "twin" else (x, y)
        yield image, target


def score(records):
    present = [r for r in records if r["target"] is not None]
    absent = [r for r in records if r["target"] is None]
    errors = [r["error"] for r in present if r["error"] is not None]
    return dict(visible=len(present), hit=sum(e <= 3 for e in errors),
                wrong=sum(e > 3 for e in errors), absent=len(absent),
                false=sum(r["kind"] == "measured" for r in absent),
                predictions=sum(r["kind"] == "predicted" for r in records),
                p95_us=round(float(np.percentile([r["wall_us"] for r in records], 95))),
                p95_px=round(float(np.percentile(errors, 95)), 3) if errors else None)


def run(out, binary, modes, seeds):
    cv2.setNumThreads(1)
    out.mkdir()
    digest = hashlib.sha256()
    records = []
    with ExitStack() as stack, (out/"trace.jsonl").open("x") as log:
        sessions = {m: stack.enter_context(green_session(binary, m)) for m in modes}
        for s, seed in enumerate(seeds):
            for c, case in enumerate(CASES):
                for i, (image, target) in enumerate(frames(case, seed)):
                    stamp = synthetic_stamp(len(CASES)*s+c, i, 10**9+round(i*1e9/FPS))
                    digest.update(image)
                    for name, detect in sessions.items():
                        r = measure(detect, stamp, image)
                        error = (float(np.linalg.norm(np.subtract(target, r["xy"])))
                                 if target is not None and r["xy"] else None)
                        row = dict(seed=seed, case=case, seq=i, target=target,
                                   mode=name, error=error, **r)
                        log.write(json.dumps(row, allow_nan=False)+"\n")
                        records.append(row)
    summary = dict(sensor_sha256=digest.hexdigest(), binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                   fps=FPS, seeds=seeds)
    for mode in modes:
        subset = [r for r in records if r["mode"] == mode]
        metrics = {case: score([r for r in subset if r["case"] == case]) for case in CASES}
        for case in CASES:
            if case.startswith("gap"):
                start = 12 + int(case[3:])*FPS//1000
                metrics[case]["reacquire_ms"] = [
                    next(((r["seq"]-start)*1000//FPS for r in subset if r["case"] == case
                          and r["seed"] == seed and r["seq"] >= start and r["error"] is not None
                          and r["error"] <= 3), None) for seed in seeds]
        summary[mode] = dict(all=score(subset), cases=metrics)
        print(mode, summary[mode]["all"])
    (out/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("binary", type=Path)
    ap.add_argument("--seeds", type=int, nargs="+", default=[41])
    ap.add_argument("--modes", nargs="+", default=["led", "chroma"])
    args = ap.parse_args()
    run(args.out, args.binary, args.modes, args.seeds)
