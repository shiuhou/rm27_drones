"""Parking fixture, zero-thrust placement and optical checks in the assembled full field."""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import time

import cv2
import mujoco as mj
import numpy as np

from rm27_tracking.detectors.april_tag import DockTags
from rm27_tracking.detectors.plate import FixedGraphic
from .facility import load, parking_pose, place, collisions, SLOT
from .field_camera import FRONT, DOWN, Lens, Print, optical, prints
from .scale import TAG_IDS, BLACK_M, tag_image
from .scene import Floor, graphic
from .optics import PROFILES, description, registered
from .board import angle_deg


def initial(fit, source):
    receipt = json.loads(fit.read_text())
    case = receipt["checks"][0]
    if (receipt["source"] != source or case["slot"] != 1 or case["yaw_in_dock_deg"] != 0):
        raise ValueError("mismatched collision check")
    return case["clear_height_m"]+.0004


def settle(m, data, slot, R, h, out, seconds):
    place(m, data, slot+[0., 0., h], R)
    if collisions(m, data) or np.any(data.ctrl) or np.any(data.act):
        raise ValueError("expected clear placement and zero actuators")
    t0 = time.monotonic()
    n = round(seconds/m.opt.timestep)
    peak, history, first, worst = 0, [], None, None
    with (out/"placement.jsonl").open("x") as f:
        for i in range(n+1):
            if i:
                mj.mj_step(m, data)
            if (not np.isfinite(data.qpos).all() or np.any(data.warning.number)
                    or abs(data.time-i*m.opt.timestep) > 1e-8):
                raise ValueError("invalid motion trace")
            pairs = collisions(m, data)
            if pairs and first is None:
                first = {"collision_step": i, "contacts": pairs[:3]}
            if pairs and (worst is None or pairs[0][2] < worst[2]):
                worst = pairs[0]
            peak = max(peak, len(pairs))
            if i % 10 == 0 or i == n:
                q = data.joint("asm2_free").qpos.copy()
                v = data.joint("asm2_free").qvel
                Ri = np.empty(9)
                mj.mju_quat2Mat(Ri, q[3:])
                row = dict(t=data.time, position=q[:3].tolist(), wxyz=q[3:].tolist(),
                           displacement_mm=((q[:3]-slot)@R*1000).tolist(),
                           tilt_deg=float(np.degrees(np.arccos(np.clip(Ri[8], -1., 1.)))),
                           speed=float(np.linalg.norm(v[:3])), rate=float(np.linalg.norm(v[3:])),
                           contact_count=len(pairs))
                history.append(row)
                f.write(json.dumps(row, allow_nan=False)+"\n")
                if row["tilt_deg"] > 45 or np.linalg.norm(q[:3]-slot) > .18:
                    break
    mj.mj_forward(m, data)
    tail = [r for r in history if r["t"] >= data.time-.1]
    result = dict(physics_steps=i, terminal=history[-1], initial=history[0], first=first,
                  peak_contacts=peak, worst=worst, remaining=collisions(m, data)[:6],
                  last_100ms_max={k: max(r[k] for r in tail) for k in ("speed", "rate", "tilt_deg")},
                  wall_s=time.monotonic()-t0)
    return result


def surveys(data, slot, axes, target):
    # Camera-only fixtures. Repositioning does not count as flight.
    q = data.joint("asm2_free").qpos
    R = data.body("uav").xmat.reshape(3, 3).copy()
    yield "parked", q[:3].copy(), R, (12., 30., 60., 90.)
    for z in (.15, .30, .50, .80):
        yield f"vertical_{round(z*100)}", slot+[0, 0, z], axes, (12., 45., 60., 90.)
    for x, z in ((.3, .22), (.5, .32), (.7, .38), (1., .45)):
        yield f"return_{round(100*x)}", slot+axes@[-x, 0., z], axes, (12., 30.)
    for x, z in ((3., 1.1), (1.5, .5), (1., .4), (.75, .35), (.5, .3), (.35, .25), (.2, .18)):
        p = np.array(target["armor_surface_center_m"])+[-x, 0., z]
        yield f"plate_{round(x*100)}", p, np.eye(3), (12., 30.)


def readout(obs, expected, R):
    result = dict(status=obs.status, center=obs.center.tolist() if obs.center is not None else None,
                  error_mm=None, normal_deg=None, rotation_deg=None, rms_px=obs.rms_px,
                  depth_scale_mm=1000*obs.depth_sensitivity_m if obs.depth_sensitivity_m is not None else None)
    if obs.position is not None:
        result.update(error_mm=float(np.linalg.norm(obs.position-expected)*1000),
                      translation=obs.position.tolist())
    if obs.R_cb is not None:
        result.update(normal_deg=angle_deg(obs.normal, -R[:, 2]),
                      rotation_deg=math.degrees(math.acos(np.clip(.5*(np.trace(obs.R_cb.T@R)-1.), -1., 1.))))
    return result


def survey(m, d, target, out, widths, *, roof_start=None, optics="ar0234"):
    if roof_start is None:
        nominal, R = parking_pose(m, d)
        decals = prints(d, target)
    else:
        nominal, R = roof_start
        decals = [Print("27", nominal, R@Floor.R_id, tag_image())]+prints(d, target, ids=())
    cases = list(surveys(d, nominal, R, target))
    for width in widths:
        camera = registered(width, optics)
        tags = DockTags({tag: BLACK_M for tag in TAG_IDS}, camera=camera, refine=True)
        plate = FixedGraphic(graphic(), BLACK_M, method="margin")
        frame = 0
        with closing(Lens(m, camera, decals)) as lens, (out/f"views-{width}.jsonl").open("x") as log:
            for name, p, axes, pitches in cases:
                place(m, d, p, axes)
                if name == "parked":
                    for index, (pos, angle) in enumerate((([-.28, -.05, .28], 33.), ([.07, .07, .42], 90.))):
                        bgr, _ = lens.frame(d, nominal+R@pos, R@optical(angle))
                        cv2.imwrite(str(out/f"dock_{width}_{index}.png"), bgr)
                for pitch in pitches:
                    frame += 1
                    origin = p+axes@(FRONT if pitch != 90 else DOWN)
                    if name == "parked" and origin[2] <= nominal[2]:
                        continue  # the hypothetical down lens would be inside the deck
                    view = axes@optical(pitch)
                    bgr, debug = lens.frame(d, origin, view)
                    bgr = cv2.GaussianBlur(bgr, (3, 3), .6)
                    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                    markers = tags.detect(gray, epoch=0, stamp_ns=frame*50_000_000)
                    obs = plate.detect(gray, camera)
                    readings = {}
                    for art in decals:
                        found = obs if art.name == "plate" else markers.observations[int(art.name)]
                        readings[art.name] = readout(found, view.T@(art.center-origin), view.T@art.R)
                    path = f"{name}_{int(pitch)}_{width}.png"
                    if not cv2.imwrite(str(out/path), bgr):
                        raise OSError("cannot save survey")
                    record = dict(name=name, pitch=pitch, photo=path, decoded=markers.decoded,
                                  readout=readings, renderer=debug, contacts=len(collisions(m, d)))
                    log.write(json.dumps(record, allow_nan=False)+"\n")
                    log.flush()


def run(scene, fit, out, seconds, widths, roof, optics, saved_pose):
    lenses = {w: description(registered(w, optics)) for w in widths}
    cv2.setNumThreads(1)
    out.mkdir()
    if roof:
        from .roof import load_roof, start
        m, target, receipt = load_roof(roof, scene)
        d = mj.MjData(m)
        p, R, h = start(m, d, target)
    else:
        m, _, target, receipt = load(scene, out)
        d = mj.MjData(m)
        p, R = parking_pose(m, d)
        h = initial(fit, receipt["compiled_sha256"])
    if saved_pose:
        frozen = json.loads(saved_pose.read_text())
        if frozen["scene_sha256"] != receipt["compiled_sha256"]:
            raise ValueError("unmatched parked pose")
        parked = frozen["terminal"]
        q = d.joint("asm2_free").qpos
        q[:] = parked["position"]+parked["wxyz"]
        mj.mj_forward(m, d)
        result = dict(physics_steps=0, terminal=parked, saved_pose=str(saved_pose))
    else:
        result = settle(m, d, p, R, h, out, seconds)
    result.update(optics=optics, lenses=lenses)
    result.update(scene_sha256=receipt["compiled_sha256"], slot="roof_center" if roof else SLOT, motor_input=0,
                  deck_center=p.tolist(), initial_yaw_deg=math.degrees(math.atan2(R[1, 0], R[0, 0])),
                  mode="static_placement_and_separate_camera_fixtures")
    (out/"placement.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print("placement", result["terminal"], result.get("wall_s"), flush=True)
    if widths:
        survey(m, d, target, out, widths, roof_start=(p, R) if roof else None, optics=optics)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("scene", "fit", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--roof", type=Path)
    ap.add_argument("--optics", choices=PROFILES, default="ar0234")
    ap.add_argument("--saved-pose", type=Path)
    ap.add_argument("--seconds", type=float, default=.5)
    ap.add_argument("--widths", type=int, nargs="*", default=[640, 1280])
    run(**vars(ap.parse_args()))
