"""Paced workstation fan-out of one immutable stream. Measured callback completion ages."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from time import monotonic_ns
from types import SimpleNamespace

import cv2
import numpy as np

from rm27_tracking.shared import SharedConfig, run_shared
from rm27_tracking.detectors.april_tag import DockTags
from rm27_tracking.detectors.plate import FixedGraphic
from .green import green_session, measure
from .native import docker, probe
from .replay import Inputs, NativeStream, encode, profile
from .scale import BLACK_M, TAG_IDS
from .scene import SIDE, graphic


class Paced(probe.Scene):
    def __init__(self, src):
        super().__init__(len(src.t), src.fps)
        self.src = src

    def make_images(self):
        def at(i, ts):
            if ts != self.src.t[i]:
                raise ValueError("exposure mismatch")
            return self.src.front[i]
        return at


def run(inputs, out, binary, rgb, every, with_tags, board_method, skip_bad, compare):
    cv2.setNumThreads(1)
    src = Inputs(inputs)
    out.mkdir()
    profile(src, out)
    source = Paced(src)
    config = SharedConfig(source.frames, 45, tracking_every=every)
    tracking, rows = {}, []
    board = FixedGraphic(graphic(), src.rig.get("graphic_side_m", SIDE), method=board_method)
    tags = DockTags({i: BLACK_M for i in TAG_IDS}, camera=src.camera, refine=True) if with_tags else None
    name, cmd = docker(binary, out, "--snapshots")
    args = SimpleNamespace(out=out, threads=2)

    def process(stamp, gray):
        row = stream.process(stamp, gray)
        elapsed = monotonic_ns()-stamp.host_received_monotonic_ns
        row["vio_elapsed_ns"] = elapsed
        # Add a conservative wait for the following 200 Hz sample before processing.
        row["available_ns"] = row["imu_end_ns"]+elapsed
        row["ingress_ns"] = stamp.host_received_monotonic_ns
        rows.append(row)

    def recognize(stamp, image):
        t = stamp.timestamp_ns
        if t != src.t[stamp.sequence] or stamp.sequence in tracking:
            raise ValueError("tracking frame mismatch")
        green = measure(led, stamp, image)
        start = monotonic_ns()
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        detection = board.detect(gray, src.camera)
        recording = dict(green={"chroma": green}, board=encode(detection),
                         board_us=(monotonic_ns()-start)//1000)
        if tags:
            start = monotonic_ns()
            recording["tag_ids"] = tags.detect(gray, epoch=0, stamp_ns=t).decoded
            recording["tag_us"] = (monotonic_ns()-start)//1000
        recording["tracking_elapsed_ns"] = monotonic_ns()-stamp.host_received_monotonic_ns
        tracking[stamp.sequence] = (stamp.host_received_monotonic_ns, recording)

    try:
        with ExitStack() as stack:
            call = stack.enter_context(probe.probe_session(args, cmd, docker_name=name))
            led = stack.enter_context(green_session(rgb, "chroma"))
            stream = NativeStream(src, call, skip_bad=skip_bad)
            result = run_shared(source, config, vio=process, tracking=recognize)
    finally:
        with (out/"observations.jsonl").open("x") as f:
            for r in rows:
                if r["seq"] in tracking:
                    ingress, obs = tracking[r["seq"]]
                    if ingress != r["ingress_ns"]:
                        raise ValueError("branches did not share an exposure")
                    r.update(obs)
                f.write(json.dumps(r, allow_nan=False)+"\n")
    if len(rows) != source.frames or len(tracking) != result["tracking"]["completed"]:
        raise ValueError("incomplete accounting")
    result.update(observation_sha256=probe.digest(out/"observations.jsonl"),
                  scope="workstation_paced_synthetic", missed_slots=source.missed, probe=probe.digest(binary),
                  detector=probe.digest(rgb), sources=src.hashes, sensor_sha256=stream.digest.hexdigest(),
                  include_tags=with_tags, board_method=board_method, skip_bad=skip_bad, image=probe.IMAGE)
    if compare:
        expected = json.loads((compare/"receipt.json").read_text())
        if any(result[k] != expected[k] for k in ("probe", "detector", "sensor_sha256", "sources")):
            raise ValueError("comparison identity mismatch")
        originals = [json.loads(s) for s in (compare/"observations.jsonl").read_text().splitlines()]
        fields = ("seq", "ts", "current_features", "newest_feature_ns", "state", "updated")
        differences = [r["seq"] for r, baseline in zip(rows, originals, strict=True)
                       if any(r[k] != baseline[k] for k in fields)]
        result["state_mismatches"] = differences
        result["board_mismatches"] = [r["seq"] for r, b in zip(rows, originals)
                                      if "board" in r and r["board"] != b.get("board")]
    for key in ("vio_elapsed_ns", "tracking_elapsed_ns"):
        arr = [r[key] for r in rows if key in r]
        result[key] = np.percentile(arr, [50, 95, 100]).tolist()
    (out/"receipt.json").write_text(json.dumps(result, allow_nan=False, indent=2)+"\n")
    print(out.name, len(rows), len(tracking), "missed", source.missed,
          [round(result[k][1]*1e-6, 2) for k in ("vio_elapsed_ns", "tracking_elapsed_ns")],
          "state differences", len(result.get("state_mismatches", [])))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "out", "binary", "rgb"):
        p.add_argument(name, type=Path)
    p.add_argument("--every", type=int, default=1)
    p.add_argument("--board-method", choices=("margin", "aligned"), default="margin")
    p.add_argument("--with-tags", action="store_true")
    p.add_argument("--skip-bad", action="store_true")
    p.add_argument("--compare", type=Path)
    run(**vars(p.parse_args()))
