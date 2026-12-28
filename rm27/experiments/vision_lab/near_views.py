"""Independent 92-degree static fixtures. No integration, planner or control state."""
import argparse
from contextlib import closing
from itertools import product
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np

from .facility import collisions, place
from .field_camera import Lens, optical, prints
from .flight_sensors import write
from .optics import ar0234
from .roof import load_roof, start
from .scene import graphic, rotation


def render(scene, roof, out):
    cv2.setNumThreads(1)
    m, target, _ = load_roof(roof, scene)
    d = mj.MjData(m)
    _, heading, _ = start(m, d, target)
    plate, = prints(d, target, ids=())
    camera = ar0234()
    cases = list(product((60, 90, 120, 160, 230, 300), (-10, 25, 55, 85), (-27.5, -17., -10., 0., 8.)))
    out.mkdir()
    with closing(Lens(m, camera, [plate])) as lens, (out/"fixtures.jsonl").open("x") as log:
        for wrong in (False, True):
            rng = np.random.default_rng(947)
            for i, (x, z, pitch) in enumerate(cases):
                # A same-size decoy with the same margin and some identical corner artwork.
                plate.artwork = graphic(i+1 if wrong else 0)
                p = plate.center+heading@np.array([-x, 0., z])*.001
                R = heading@rotation(y=np.radians(pitch))
                place(m, d, p, R)
                origin = p+R@[.03, 0., .025]
                view = R@optical(12.)
                bgr, debug = lens.frame(d, origin, view)
                bgr = cv2.add(cv2.GaussianBlur(bgr, (3, 3), .68), rng.integers(0, 5, bgr.shape, np.uint8))
                name = f"{'decoy' if wrong else 'known'}_{i:03d}.png"
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                if not cv2.imwrite(str(out/name), gray):
                    raise OSError(name)
                write(log, dict(name=name, wrong=wrong, x_mm=x, z_mm=z, pitch=pitch,
                                intersects=bool(collisions(m, d)), render=debug,
                                p=view.T@(plate.center-origin), R=view.T@plate.R))
                log.flush()
    print("240 static views, no dynamics")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("scene", "roof", "out"):
        parser.add_argument(key, type=Path)
    render(**vars(parser.parse_args()))
