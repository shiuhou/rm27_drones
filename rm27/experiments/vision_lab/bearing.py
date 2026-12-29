"""Static AR0234 views with an independently moving lamp and fixed print.

Place the vehicle without advancing physics. The detector takes only pixels,
a synthetic exposure stamp and an explicit crop policy. Score afterwards.
"""
import argparse
from contextlib import closing, ExitStack
from itertools import product
import json
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np
from rm27_tracking.detectors.chroma_probe import chroma_probe

from rm27_tracking.detectors.plate import FixedGraphic
from .dock import readout
from .evaluate import distribution, lines
from .facility import collisions, place
from .field_camera import Lens, optical, Print, prints
from .flight_sensors import write
from .green import synthetic_stamp
from .green_fov import measure_full_sensor
from .native import probe
from .optics import ar0234
from .replay import encode
from .roof import load_roof, start
from .scale import BLACK_M, tag_image
from .scene import Floor, graphic, rotation


VIEWS = ("full", "crop", "scaled")
YAW = (0, -12, 12, -22, 22, -32, 32, -42, 42, -48, 48)


def build(scene, roof, output, preview=False, alternate=False):
    cv2.setNumThreads(1)
    m, mapping, receipt = load_roof(roof, scene)
    d = mj.MjData(m)
    deck, heading, height = start(m, d, mapping)
    art, = prints(d, mapping, ids=())
    marks = [Print("27", deck, heading@Floor.R_id, tag_image()), art]
    led = m.geom("visual_116")
    original = led.rgba.copy()
    rail = mapping["marker_motion"]
    axis = np.array(rail["world_axis"])
    if (led.bodyid[0] != m.body(rail["body"]).id or min(abs(m.joint(rail["joint"]).range)) < .30
            or not np.allclose(axis, [0., -1., 0.])):
        raise ValueError("unregistered light geometry")
    points = {"parked": deck+[0., 0., height], "lift": deck+[0., 0., height+.45],
              "six": art.center+heading@[-6., 0., .30], "one": art.center+heading@[-1., 0., .30]}
    camera = ar0234()
    output.mkdir()
    (output/"registration.json").write_text(json.dumps(dict(scene=receipt["compiled_sha256"], width=camera.width,
        pitch=12., positions="static", repeat=5, release=None, physics_steps=0, preview=preview, alternate=alternate,
        brightness="CAD color only", image="uncalibrated synthetic", seed=945018), indent=2)+"\n")
    query = list(product(points, YAW, (-.30, 0., .30, None)))
    if alternate:
        query = list(product(points, (-38, -27, -17, -6, 6, 17, 27, 38), (-.18, .18, None)))
    if preview:
        query = [("parked",0,0.), ("lift",0,0.), ("lift",0,None), ("lift",32,.30),
                 ("six",22,-.30), ("one",0,-.30), ("one",0,.30), ("one",0,None)]
    with closing(Lens(m, camera, marks)) as lens, (output/"reference.jsonl").open("x") as f:
        for i, (key, yaw, setting) in enumerate(query):
            p = points[key]
            R = heading@rotation(z=np.radians(yaw))
            camera_pos, view = p+R@[.030, 0., .025], R@optical(12.)
            q = setting or 0.
            d.joint(rail["joint"]).qpos[0] = q
            led.rgba[:] = original if setting is not None else [.075, .075, .075, 1.]
            place(m, d, p, R)
            if collisions(m, d):
                raise ValueError("intersecting static fixture")
            if not np.allclose(d.xaxis[m.joint(rail["joint"]).id], axis):
                raise ValueError("wrong motion basis")
            image, _ = lens.frame(d, camera_pos, view)
            image = cv2.GaussianBlur(image, (3, 3), .68)
            if not cv2.imwrite(str(output/f"{i:03d}.png"), image):
                raise OSError("image write failed")
            delta = view.T@(mapping["marker_center_m"]+axis*q-camera_pos)
            uv = camera.pixels(delta[None])[0]
            in_frame = bool(delta[2] > 0 and 0 <= uv[0] < camera.width and 0 <= uv[1] < camera.height)
            write(f, dict(i=i, position=key, yaw=yaw, slide_m=setting, lamp_uv=uv,
                          in_frame=in_frame, z=delta[2], plate=view.T@(art.center-camera_pos), R=view.T@art.R))
    print(len(query), "placements")


def observe(folder, library, *, angular=False, images=None):
    cv2.setNumThreads(1)
    model = FixedGraphic(graphic(), BLACK_M, method="filtered")
    with ExitStack() as stack, (folder/"pixels.jsonl").open("x") as f:
        readers = {m:stack.enter_context(chroma_probe(library)) for m in VIEWS}
        if angular:
            readers["angular"] = stack.enter_context(chroma_probe(library, rectified=ar0234()))
        for i, path in enumerate(sorted((images or folder).glob("*.png"))):
            if path.stem != f"{i:03d}":
                raise ValueError("non-contiguous image fixture")
            src = cv2.imread(str(path))
            # Static exposures, independent small quantization noise. Reuse
            # the same noise per setting at each fix, never the tracking state.
            seen = {m:[] for m in readers}
            for j in range(5):
                noise = np.random.default_rng(945018+j).integers(0, 5, src.shape, np.uint8)
                frame = cv2.add(src, noise)
                stamp = synthetic_stamp(i, j, 10**9+j*50_000_000)
                for mode, call in readers.items():
                    status, xy, us = measure_full_sensor(call, stamp, frame, "full" if mode == "angular" else mode)
                    seen[mode].append(dict(status=status, xy=xy, us=us))
            pose = model.detect(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), ar0234())
            write(f, dict(i=i, tracker=seen, board=encode(pose)))
    print("recorded", probe.digest(library))


def score(folder):
    from .runtime.fusion import as_graphic
    reg = json.loads((folder/"registration.json").read_text())
    expected = 8 if reg["preview"] else (96 if reg.get("alternate") else 176)
    observations = lines(folder/"pixels.jsonl")
    reference = lines(folder/"reference.jsonl")
    data = []
    with (folder/"paired.jsonl").open("x") as f:
        for obs, ref in zip(observations, reference, strict=True):
            if obs["i"] != ref["i"] or ref["i"] != len(data):
                raise ValueError("image mismatch")
            if not data:
                modes = tuple(obs["tracker"])
            if (tuple(obs["tracker"]) != modes or not set(VIEWS).issubset(modes)
                    or any(len(v) != reg["repeat"] for v in obs["tracker"].values())):
                raise ValueError("missing detector or incomplete confirmation sequence")
            row = dict(ref, board=readout(as_graphic(obs["board"]), np.array(ref["plate"]), np.array(ref["R"])))
            for mode, values in obs["tracker"].items():
                xy = values[-1]["xy"]
                dist = float(np.linalg.norm(np.subtract(xy, ref["lamp_uv"]))) if xy is not None else None
                ok = ref["slide_m"] is not None and ref["in_frame"]
                result = ("correct" if ok and dist is not None and dist <= 3 else
                          "off_center" if ok and xy is not None else
                          "wrong" if xy is not None else "missing" if ok else "silent")
                yaw_error = None
                if ok and xy is not None:
                    x = np.array([xy[0], ref["lamp_uv"][0]])-ar0234().cx
                    yaw_error = float(abs(np.degrees(np.diff(np.arctan2(x, ar0234().fx))[0])))
                row[mode] = dict(result=result, xy=xy, error_px=dist, yaw_error_deg=yaw_error)
            data.append(row)
            write(f, row)
    out = {}
    if len(data) != expected:
        raise ValueError("incomplete image set")
    for mode in modes:
        out[mode] = dict()
        for kind in ("parked", "lift", "six", "one", "all"):
            group = [r for r in data if r["position"] == kind or kind == "all"]
            visible = [r for r in group if r["in_frame"] and r["slide_m"] is not None]
            measured = [r[mode]["error_px"] for r in visible if r[mode]["result"] == "correct"]
            out[mode][kind] = dict(total=len(group), in_frame=len(visible), correct=len(measured),
                off_center=sum(r[mode]["result"] == "off_center" for r in group),
                yaw_error_deg=distribution(r[mode]["yaw_error_deg"] for r in visible if r[mode]["xy"] is not None),
                wrong=sum(r[mode]["result"] == "wrong" for r in group),
                confirmed_board=sum(r["board"]["status"] == "pose" for r in group),
                error_px=distribution(measured))
        print(mode, out[mode]["all"])
    (folder/"summary.json").write_text(json.dumps(out, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("scene", "roof", "library", "output"):
        p.add_argument(key, type=Path)
    poses = p.add_mutually_exclusive_group()
    poses.add_argument("--preview", action="store_true")
    poses.add_argument("--alternate", action="store_true")
    p.add_argument("--angular", action="store_true")
    a = p.parse_args()
    build(a.scene, a.roof, a.output, a.preview, a.alternate)
    observe(a.output, a.library, angular=a.angular)
    score(a.output)
