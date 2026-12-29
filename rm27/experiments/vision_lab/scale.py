"""Pixel budget for two separate tasks. The parking tag never labels the contact surface."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import time

import cv2
import numpy as np

from rm27_tracking.detectors.april_tag import DockTags
from rm27_tracking.detectors.plate import FixedGraphic
from .optics import PROFILES, description, registered
from .scene import SQUARE, graphic, print_square, rotation, texture
from .board import angle_deg

TAG_IDS = (27, 28, 29, 30)
BLACK_M = .08   # with a 1-module white margin the rendered footprint is 100 mm


def tag_image(identifier=27, family="36h11", n=192):
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, "DICT_APRILTAG_"+family))
    return cv2.aruco.generateImageMarker(dictionary, identifier, n)


def write_markers(out):
    out.mkdir()
    for i in TAG_IDS:
        image = tag_image(i, n=800)
        # The outer white margin is not part of the measured 80 mm edge.
        cv2.imwrite(str(out/f"36h11_{i}.png"), cv2.copyMakeBorder(
            image, 100, 100, 100, 100, cv2.BORDER_CONSTANT, value=255))
    cv2.imwrite(str(out/"surrogate.png"), graphic())


def run(out, seeds, widths, method, refine=False, optics="ar0234"):
    cameras = {w: registered(w, optics) for w in widths}
    out.mkdir()
    setup = dict(optics=optics, lenses={w: description(cam) for w, cam in cameras.items()})
    (out/"optics.json").write_text(json.dumps(setup, indent=2)+"\n")
    write_markers(out/"markers")
    cv2.setNumThreads(1)
    rows = []
    with (out/"scale.jsonl").open("x") as log:
        for width, camera in cameras.items():
            dock = DockTags({27: BLACK_M}, camera=camera, refine=refine)
            board = FixedGraphic(graphic(), BLACK_M, method=method)
            for seed in seeds:
                rng = np.random.default_rng(seed)
                noise = np.random.default_rng(seed+74)
                base = texture(seed, width, camera.height)
                for target, artwork in (("dock", tag_image()), ("board", graphic())):
                    for distance in (.2, .3, .5, .75, 1., 1.5, 2., 3.):
                        for tilt in (0., 25., 45., 60., 72.):
                            for variant in ("lit", "dim", "motion"):
                                position = distance*np.array([*rng.uniform(-.08, .08, 2), 1.])
                                R = rotation(np.radians(tilt), z=rng.uniform(-np.pi, np.pi))
                                corners = camera.pixels(position+BLACK_M*SQUARE@R.T)
                                c = camera.pixels([position])[0]
                                canvas = cv2.resize(base, None, fx=2, fy=2)
                                print_square(canvas, artwork, 2*corners+.5)
                                gray = cv2.resize(canvas, (width, camera.height), interpolation=cv2.INTER_AREA)
                                gray = cv2.GaussianBlur(gray, (3, 3), .65)
                                if variant == "dim":
                                    gray = cv2.convertScaleAbs(gray, alpha=.4, beta=4)
                                elif variant == "motion":
                                    gray = cv2.blur(gray, (max(3, width//160), 2))
                                gray = cv2.add(gray, noise.integers(0, 8, gray.shape, np.uint8))
                                start = time.perf_counter_ns()
                                if target == "dock":
                                    frame = dock.detect(gray, epoch=0, stamp_ns=len(rows)+1)
                                    obs = frame.observations[27]
                                    decoded = 27 in frame.decoded
                                else:
                                    obs = board.detect(gray, camera)
                                    decoded = obs.center is not None
                                dt = (time.perf_counter_ns()-start)//1000
                                short = np.linalg.norm(np.roll(corners, 1, axis=0)-corners, axis=1).min()
                                r = dict(target=target, seed=seed, width=width, range_m=distance,
                                         refined=bool(target == "dock" and obs.correlation is not None),
                                         tilt_deg=tilt, condition=variant, short_px=float(short), us=dt,
                                         decoded=decoded, status=obs.status, pose=obs.R_cb is not None)
                                if obs.center is not None:
                                    r["center_px"] = float(np.linalg.norm(obs.center-c))
                                if obs.position is not None:
                                    r["position_mm"] = float(1000*np.linalg.norm(obs.position-position))
                                if obs.normal is not None:
                                    r["normal_deg"] = angle_deg(obs.normal, -R[:, 2])
                                rows.append(r)
                                log.write(json.dumps(r, allow_nan=False)+"\n")
    groups = defaultdict(list)
    for r in rows:
        groups[f"{r['target']}-{r['width']}-{r['range_m']}"].append(r)
    stats = {}
    for k, g in groups.items():
        pos = [r["position_mm"] for r in g if "position_mm" in r]
        stats[k] = dict(n=len(g), decoded=sum(r["decoded"] for r in g),
                        positions=len(pos), poses=sum(r["pose"] for r in g),
                        p95_mm=float(np.percentile(pos, 95)) if pos else None)
    (out/"summary.json").write_text(json.dumps(stats, indent=2)+"\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--seeds", nargs="+", type=int, default=[41])
    ap.add_argument("--method", default="margin")
    ap.add_argument("--refine", action="store_true")
    ap.add_argument("--optics", choices=PROFILES, default="ar0234")
    ap.add_argument("--widths", nargs="+", type=int, default=[640, 1280, 1920])
    run(**vars(ap.parse_args()))
