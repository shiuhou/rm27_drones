"""Zero dynamics. Full-field static fixtures for the approach and the return view.

Use these records to separate framing, recognition and planner admission. No
simulator pose, fitted camera or plan is consumed by the dynamic experiment.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import time

import cv2
import numpy as np

from rm27_contact_physics.model import TargetState, VehicleEstimate
from rm27_non_rl.asm2_contact_control import ApproachTracker, Observation, plan_reference
from rm27_non_rl.geometry import _compiled_contact_geometry
from rm27_sim.simulation import asm2
from rm27.perception.planar_target import FixedGraphic
from .dock import readout
from .facility import collisions, place
from .field_camera import FRONT, Lens, optical, prints
from .flight_sensors import write
from .optics import ar0234
from .roof import load_roof, start
from .scale import BLACK_M
from .scene import SQUARE, graphic


def gates(meta, cfg, geometry, obs, R_ic, velocity):
    if obs.status != "pose":
        return None
    state = VehicleEstimate(np.zeros(3), np.asarray(velocity), np.eye(3), np.zeros(3), 1., source="fixture")
    target = TargetState(FRONT+R_ic@obs.position, R_ic@obs.normal,
                         np.eye(3)*obs.depth_sensitivity_m**2, .95, source="measured_print")
    tracker = ApproachTracker(meta, cfg)
    why = []
    before = time.perf_counter_ns()
    ref = plan_reference(Observation(state, target), cfg, geometry, tracker, diagnostics=why)
    elapsed = (time.perf_counter_ns()-before)/1e6
    return dict(ms=elapsed, duration_s=ref.end-1 if ref else None, attempts=why,
                accepted=bool(ref and elapsed <= 1e3*cfg["plan_wall_deadline_s"]))


def survey(scene, roof, out, width):
    cv2.setNumThreads(1)
    out.mkdir()
    m, mapping, _ = load_roof(roof, scene)
    meta = json.loads((asm2.ROOT/"data/shared_aircraft/v1.0.0/models/plant.json").read_text())
    cfg = json.loads((asm2.ROOT/"configs/asm2_integrated.json").read_text())
    cfg["contact_outcome_profile"] = asm2.ContactOutcomePolicy.OUTCOME
    plant = asm2.Plant(m, meta, {})
    geometry = _compiled_contact_geometry(plant, asm2.ContactScorer(plant, mapping, meta, cfg))
    d = plant.data
    _, R, _ = start(m, d, mapping)
    plane, = prints(d, mapping, ids=())
    # x along the parked aircraft heading, z up. The board remains in its CAD orientation.
    camera = ar0234(width)
    methods = {k: FixedGraphic(graphic(), BLACK_M, method=k) for k in ("aligned", "margin")}
    rng = np.random.default_rng(41)
    cases = ((1.25, .48), (.80, .38), (.55, .29), (.42, .21), (.35, .25), (.35, .16),
             (.30, .14), (.25, .12), (.20, .10), (.15, .09), (.1, .06), (.06, .05))
    with closing(Lens(m, camera, [plane])) as lens, (out/"stages.jsonl").open("x") as log:
        for x, z in cases:
            p = plane.center+R@[-x, 0., z]
            place(m, d, p, R)
            for pitch in (12, 16, 20, 24, 30):
                origin = p+R@FRONT
                view = R@optical(pitch)
                bgr, debug = lens.frame(d, origin, view)
                bgr = cv2.add(cv2.GaussianBlur(bgr, (3, 3), .68), rng.integers(0, 5, bgr.shape, np.uint8))
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                pcs = (plane.center-origin+BLACK_M*SQUARE@plane.R.T)@view
                margin = None
                if pcs[:, 2].min() > 0:
                    uv = camera.pixels(pcs)
                    margin = float(min(uv.min(), (np.array([camera.width, camera.height])-1-uv).min()))
                row = dict(x=x, z=z, pitch=pitch, black_margin_px=margin, contacts=len(collisions(m, d)),
                           rendered=debug["plate"], methods={})
                for name, method in methods.items():
                    stamp = time.perf_counter_ns()
                    obs = method.detect(gray, camera)
                    ms = (time.perf_counter_ns()-stamp)/1e6
                    measurement = readout(obs, view.T@(plane.center-origin), view.T@plane.R)
                    row["methods"][name] = dict(**measurement, wall_ms=ms)
                    if name == "aligned":
                        row["still"] = gates(meta, cfg, geometry, obs, optical(pitch), [0., 0., 0.])
                        row["moving"] = gates(meta, cfg, geometry, obs, optical(pitch), [.26, 0., -.07])
                path = f"stage_{round(x*100)}_{round(z*100)}_{pitch}.png"
                if not cv2.imwrite(str(out/path), bgr):
                    raise OSError("cannot store static picture")
                write(log, dict(row, photo=path))
                log.flush()
    print("60 static fixtures, zero dynamics")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("scene", "roof", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--width", type=int, default=1920)
    survey(**vars(p.parse_args()))
