"""Plane recognition, rotation ambiguity and calibration stress. Synthetic fixtures only."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
from time import perf_counter_ns

import cv2
import numpy as np

from rm27_tracking.geometry import Camera
from rm27_tracking.detectors.plate import FixedGraphic, quadrilaterals
from .scene import SHAPE, SQUARE, SIDE, graphic, rotation, print_square, texture, distortion_map

LENSES = {"standard": (400., (0.,)*4), "wide": (216., (-.054, .006, .001, -.0007))}
STRESSES = ("clear", "dim", "blur", "covered")
NEGATIVES = ("empty", "wrong", "symmetry", "duplicate", "clipped")


def angle_deg(a, b):
    return float(np.degrees(np.arccos(np.clip(np.dot(a, b), -1., 1.))))


def cases(seed):
    rng = np.random.default_rng(seed)
    back = texture(seed, 1280, 960)
    for lens, (fx, d) in LENSES.items():
        camera = Camera(640, 480, fx, fx, 319.5, 239.5, d)
        maps = distortion_map(camera) if any(d) else None
        for distance, tilt, case in product((.4, .75, 1.2, 1.9, 2.5),
                                              (0., 20., 45., 62., 72.), STRESSES):
            # Rectified geometry is defined before lens distortion, using a 2x raster.
            yaw = rng.uniform(-np.pi, np.pi)
            R = rotation(x=np.radians(tilt), z=yaw)
            shift = rng.uniform(-1, 1, 2)*np.array([.21, .14])
            pos = np.array([*shift, 1.])*distance
            xyz = pos + SIDE * SQUARE @ R.T
            pts = xyz[:, :2]/xyz[:, 2:]*fx + [319.5, 239.5]
            gray = back.copy()
            print_square(gray, graphic(), 2*pts+.5)
            gray = cv2.resize(gray, SHAPE[::-1], interpolation=cv2.INTER_AREA)
            if maps:
                gray = cv2.remap(gray, *maps, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            clear = camera.pixels(xyz)
            if case == "covered":
                poly = clear.copy()
                poly[2:4] = .25*clear[2:4]+.75*clear[1::-1]
                cv2.fillConvexPoly(gray, np.rint(poly).astype(np.int32), 89)
            if case == "blur":
                gray = cv2.blur(gray, (7, 3))
            gray = cv2.GaussianBlur(gray, (3, 3), .68)
            if case == "dim":
                gray = cv2.convertScaleAbs(gray, alpha=.34, beta=16)
            gray = cv2.add(gray, rng.integers(0, 12, SHAPE, np.uint8))
            label = dict(lens=lens, distance=distance, tilt=tilt, case=case, seed=seed)
            yield gray, camera, label, (pos, R, camera.pixels([pos])[0])
        for case, size in product(NEGATIVES, (40, 75, 130, 200)):
            gray = cv2.resize(back, SHAPE[::-1])
            square = SQUARE[:, :2]*size
            if case == "wrong":
                print_square(gray, graphic(1), square + [320, 220])
            if case == "symmetry":
                sym = np.maximum(graphic(), np.rot90(graphic(), 2))
                print_square(gray, sym, square + [320, 220])
            if case == "duplicate":
                for center in ((165, 220), (475, 220)):
                    print_square(gray, graphic(), square + center)
            if case == "clipped":
                print_square(gray, graphic(), square + [4, 220])
            gray = cv2.GaussianBlur(gray, (3, 3), .75)
            yield gray, camera, dict(lens=lens, case=case, seed=seed, width=size), None


def stats(rows):
    def quantile(key):
        errors = [r[key] for r in rows if r.get(key) is not None]
        return [round(float(q), 3) for q in np.percentile(errors, (50, 95))] if errors else None
    return dict(n=len(rows), status=dict(Counter(r["status"] for r in rows)),
                centers=sum(r["center"] is not None for r in rows),
                poses=sum(r.get("normal_deg") is not None for r in rows),
                center_px=quantile("center_px"), position_mm=quantile("position_mm"),
                normal_deg=quantile("normal_deg"), orientation_deg=quantile("orientation_deg"),
                wall_us=quantile("wall_us"))


def run(out, seeds, methods):
    cv2.setNumThreads(1)
    cv2.setRNGSeed(71)
    out.mkdir()
    models = {m: FixedGraphic(graphic(), SIDE, method=m) for m in methods if m != "geometry"}
    records = []
    with (out/"trace.jsonl").open("x") as log:
        for seed in seeds:
            for gray, camera, label, truth in cases(seed):
                for method in methods:
                    start = perf_counter_ns()
                    if method == "geometry":
                        # Biggest quadrilateral as a deliberately unverified geometry baseline.
                        try:
                            q = max(quadrilaterals(gray), key=cv2.contourArea, default=None)
                            center = q.mean(0) if q is not None else None
                            status = "unverified" if q is not None else "unseen"
                        except OverflowError:
                            center, status = None, "overload"
                    else:
                        obs = models[method].detect(gray, camera)
                        status, center = obs.status, obs.center
                    row = dict(**label, method=method, status=status,
                               wall_us=(perf_counter_ns()-start)//1000,
                               center=None if center is None else center.tolist())
                    if truth and center is not None:
                        p, R, c = truth
                        row["center_px"] = float(np.linalg.norm(center-c))
                        if method != "geometry" and obs.position is not None:
                            row["position_mm"] = float(1000*np.linalg.norm(obs.position-p))
                            if obs.normal is not None:
                                row["normal_deg"] = angle_deg(obs.normal, -R[:, 2])
                                cos = (np.trace(R.T @ obs.R_cb)-1)/2
                                row["orientation_deg"] = float(np.degrees(np.arccos(np.clip(cos, -1, 1))))
                    log.write(json.dumps(row, allow_nan=False)+"\n")
                    records.append(row)
    result = {}
    for method in methods:
        part = [r for r in records if r["method"] == method]
        result[method] = {}
        for key, group in {"complete": STRESSES[:3], "partial": ["covered"], "negative": NEGATIVES,
                           **{k: [k] for k in STRESSES+NEGATIVES}}.items():
            result[method][key] = stats([r for r in part if r["case"] in group])
        print(method, result[method]["complete"], "negative", result[method]["negative"]["centers"])
    (out/"summary.json").write_text(json.dumps(result, indent=2)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--seeds", nargs="+", type=int, default=[41])
    p.add_argument("--methods", nargs="+", default=["geometry", "features", "quad"])
    run(**vars(p.parse_args()))
