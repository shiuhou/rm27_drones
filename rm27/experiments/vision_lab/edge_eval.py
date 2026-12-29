"""Score full-template and clipped-edge observations after image production exits."""
import argparse
import json
from collections import Counter
from pathlib import Path
from time import perf_counter_ns

import cv2
import numpy as np

from rm27_tracking.detectors.partial import PrintedEdge
from rm27_tracking.detectors.plate import FixedGraphic
from .dock import readout
from .evaluate import lines, distribution
from .field_camera import prints
from .flight_sensors import write
from .optics import ar0234
from .scale import BLACK_M
from .scene import graphic


def frames(folder):
    fixtures = folder/"fixtures.jsonl"
    if fixtures.exists():
        for r in lines(fixtures):
            yield dict(name=r["name"], path=folder/r["name"], wrong=r["wrong"],
                       intersects=r["intersects"], p=np.asarray(r["p"]), R=np.asarray(r["R"]))
        return
    reg = json.loads((folder/"registration.json").read_text())
    optics = json.loads((folder/"optics.json").read_text())["mount"]
    target = json.loads((folder/"offline.json").read_text())["target"]
    if reg["profile"] != "AR0234_NOMINAL_H92" or reg["width"] != 1920:
        raise ValueError("wrong lens")
    art, = prints(None, target, ids=())
    for b in lines(folder/"physics.jsonl"):
        tick = b["index"]
        if tick % 10 != 0:
            continue
        body = np.asarray(b["R"])
        origin = np.asarray(b["p"])+body@optics["p_ic"]
        view = body@optics["R_ic"]
        yield dict(name=str(tick), path=folder/f"camera/front_{tick:05d}.png",
                   wrong=False, intersects=None, p=view.T@(art.center-origin), R=view.T@art.R)


def run(folder, out):
    cv2.setNumThreads(1)
    out.mkdir()
    camera = ar0234()
    full = FixedGraphic(graphic(), BLACK_M, method="aligned")
    edge = PrintedEdge(graphic(), BLACK_M, .01)
    result = []
    with (out/"edges.jsonl").open("x") as log:
        for r in frames(folder):
            bgr = cv2.imread(str(r["path"]))
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            start = perf_counter_ns()
            obs = edge.detect(gray, camera)
            dt = (perf_counter_ns()-start)*1e-6
            standard = full.detect(gray, camera)
            result.append(dict(name=r["name"], wrong=r["wrong"], intersects=r["intersects"],
                               full=readout(standard, r["p"], r["R"]),
                               edge=readout(obs, r["p"], r["R"]), elapsed_ms=dt,
                               correspondences=0 if obs.corners is None else len(obs.corners),
                               correlation=obs.correlation))
            write(log, result[-1])
    stats = {}
    for key, group in (("positive", [r for r in result if not r["wrong"]]),
                       ("decoy", [r for r in result if r["wrong"]])):
        extra = [r for r in group if r["full"]["status"] != "pose" and r["edge"]["status"] == "pose"]
        stats[key] = dict(rows=len(group), overlaps=sum(bool(r["intersects"]) for r in group),
                          full=Counter(r["full"]["status"] for r in group),
                          edge=Counter(r["edge"]["status"] for r in group), additional=len(extra),
                          additional_mm=distribution(r["edge"]["error_mm"] for r in extra),
                          additional_deg=distribution(r["edge"]["normal_deg"] for r in extra),
                          edge_ms=distribution(r["elapsed_ms"] for r in group))
    (out/"summary.json").write_text(json.dumps(stats, indent=2, allow_nan=False)+"\n")
    print(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    run(**vars(parser.parse_args()))
