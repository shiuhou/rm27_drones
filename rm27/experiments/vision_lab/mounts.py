"""Camera-only counterfactuals on an exited field trajectory. Zero integration."""
import argparse
from contextlib import closing
import json
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np

from rm27_tracking.detectors.plate import FixedGraphic
from .dock import readout
from .evaluate import lines
from .facility import place
from .field_camera import Lens, optical, prints
from .flight_sensors import write
from .optics import ar0234
from .roof import load_roof
from .scale import BLACK_M
from .scene import graphic

MOUNTS = ((60, 8, 12), (60, 25, 12), (45, 20, 14), (30, 25, 12), (0, 20, 16), (-15, 30, 16))


def study(scene, roof, folder, out):
    cv2.setNumThreads(1)
    end = json.loads((folder/"result.json").read_text())["t"]
    if end < 26.05:
        raise ValueError("missing near-field sequence")
    camera = ar0234()
    m, mapping, _ = load_roof(roof, scene)
    d = mj.MjData(m)
    art, = prints(d, mapping, ids=())
    detector = FixedGraphic(graphic(), BLACK_M, method="aligned")
    rows = list(lines(folder/"physics.jsonl"))
    out.mkdir()
    with closing(Lens(m, camera, [art])) as lens, (out/"measurements.jsonl").open("x") as log:
        for forward, up, pitch in MOUNTS:
            shift = np.array([forward, 0., up])*.001
            name = f"x{forward}_z{up}_d{pitch}"
            dst = out/name
            dst.mkdir()
            rng = np.random.default_rng(302)
            accepted = []
            for i in [0, 1100, 1900, 3000, 4000, 4200, 4400, 4600, *range(4800, 5220, 10)]:
                row = rows[i]
                R, p = np.asarray(row["R"]), np.asarray(row["p"])
                place(m, d, p, R)
                origin = p+R@shift
                view = R@optical(pitch)
                bgr, debug = lens.frame(d, origin, view)
                bgr = cv2.add(cv2.GaussianBlur(bgr, (3, 3), .68), rng.integers(0, 5, bgr.shape, np.uint8))
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                obs = detector.detect(gray, camera)
                if obs.status == "pose":
                    accepted.append(row["t"])
                score = readout(obs, view.T@(art.center-origin), view.T@art.R)
                if not cv2.imwrite(str(dst/f"{i:05d}.png"), bgr):
                    raise OSError("cannot save image")
                write(log, dict(mount=name, tick=i, t=row["t"], measurement=score, rendered=debug,
                                contrast=float(gray.std())))
            log.flush()
            print(name, len(accepted), accepted[-1:] or "-", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("scene", "roof", "folder", "out"):
        p.add_argument(key, type=Path)
    study(**vars(p.parse_args()))
