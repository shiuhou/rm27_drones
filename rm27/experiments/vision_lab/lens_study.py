"""AR0234 parameter sensitivity on detected corners and hangar visibility. No plant steps."""
import argparse
from collections import Counter
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np

from rm27_tracking.detectors.april_tag import DockTags
from rm27_tracking.geometry import measure_square
from .board import angle_deg
from .evaluate import lines, distribution
from .facility import collisions, place
from .field_camera import Lens, Print, optical
from .flight_sensors import write
from .optics import ar0234, front_camera
from .roof import load_roof, start
from .scale import BLACK_M, tag_image
from .scene import Floor, STEP, ORIGIN, SQUARE


def sheet(file, ident=27):
    """100 mm test coupon. The measured outside black edge is 80 mm at 1:1."""
    pixels = tag_image(ident, n=8)
    tiles = ''.join(f'M{x+1} {y+1}h1v1h-1z' for y, x in np.argwhere(pixels == 0))
    with file.open("x") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" '
                'viewBox="0 0 10 10" shape-rendering="crispEdges">\n'
                f'<title>AprilTag 36h11 / ID {ident} / black edge 80 mm</title>\n'
                '<rect width="10" height="10" fill="white"/>\n'
                f'<path d="{tiles}"/>\n</svg>\n')


def errors(corners, camera, pitch, offset, truth, normal):
    for kind in ("nominal", "h90", "h94", "old_h112", "center10", "size82", "pitch13", "mount5"):
        degrees = {"h90":90., "h94":94., "old_h112":112.}.get(kind, 92.)
        c = front_camera(camera.width, degrees)
        if kind == "center10":
            c = replace(c, cx=c.cx+10.)
        side = .082 if kind == "size82" else BLACK_M
        pose = measure_square(corners, c, side)
        assumed = optical(pitch+int(kind == "pitch13"))
        lever = offset+np.array([.005*int(kind == "mount5"), 0., 0.])
        result = dict(case=kind, status=pose.status, error_mm=None, normal_deg=None)
        if pose.position is not None:
            delta = lever+assumed@pose.position-truth
            result.update(error_mm=float(1000*np.linalg.norm(delta)), along_normal_mm=float(1000*normal@delta))
        if pose.normal is not None:
            result.update(normal_deg=angle_deg(normal, assumed@pose.normal))
        yield result


def flight(folder, out):
    setup = json.loads((folder/"offline.json").read_text())
    profile = json.loads((folder/"registration.json").read_text())
    mount = json.loads((folder/"optics.json").read_text())["mount"]
    camera = ar0234(profile["width"])
    if (profile["profile"] != "AR0234_NOMINAL_H92" or profile["pitch"] != 12.
            or not np.allclose(mount["R_ic"], optical(profile["pitch"]), atol=1e-10, rtol=0.)):
        raise ValueError("expected nominal 12 degree exit log")
    offset = np.asarray(mount["p_ic"])
    fixed = setup["target"]
    records = list(lines(folder/"physics.jsonl"))
    result = json.loads((folder/"result.json").read_text())
    if result["t"] != records[-1]["t"]:
        raise ValueError("unsealed or mismatched archive")
    center = np.array(fixed["armor_surface_center_m"])
    n = np.array(fixed["armor_normal"])
    n /= np.linalg.norm(n)
    values = []
    count = Counter()
    with (out/"sensitivity.jsonl").open("x") as log:
        for row in lines(folder/"observations.jsonl"):
            raw = row["native"]
            i = raw["optical_frame"]
            p = records[i]
            if raw["ts"] != ORIGIN+i*STEP or p["index"] != i:
                raise ValueError("exposure mismatch")
            if p["t"] < 23.:
                continue
            board = raw["board"]
            count[board["status"]] += 1
            if board["corners"] is None:
                continue
            body = np.asarray(p["R"]).T
            v = body@(center-p["p"])
            comparisons = list(errors(board["corners"], camera, profile["pitch"], offset, v, body@n))
            if comparisons[0]["status"] != board["status"]:
                raise ValueError("cannot reproduce nominal pose")
            for r in comparisons:
                r.update(frame=i, t=p["t"], range_m=float(np.linalg.norm(v)))
                write(log, r)
                values.append(r)
    return dict(flight=folder.name, photos_after_23s=count, sensitivity=compare(values))


def compare(values):
    # Always report coverage separately. Pair errors on matching full-pose frames.
    reference = {r["frame"]:r for r in values if r["case"] == "nominal" and r["status"] == "pose"}
    stats = {}
    for case in sorted({r["case"] for r in values}):
        group = [r for r in values if r["case"] == case]
        pairs = [r for r in group if r["frame"] in reference and r["status"] == "pose"]
        stats[case] = dict(counts=Counter(r["status"] for r in group),
                           matched_nominal_mm=distribution([reference[r["frame"]]["error_mm"] for r in pairs]),
                           position_mm=distribution([r["error_mm"] for r in pairs]),
                           normal_mm=distribution([abs(r["along_normal_mm"]) for r in pairs]),
                           normal_deg=distribution([r["normal_deg"] for r in pairs]))
    return stats


# Level camera approach looking along the hangar-to-plate heading. No path is flown.
BEHIND = (0., .10, .20, .30, .40, .50, .60, .80, 1., 1.25, 1.50)
ABOVE = (.06, .10, .16, .22, .32, .42, .50, .60, .80)


def parking(scene, roof, out):
    from .flight import MOUNTS
    m, mapping, _ = load_roof(roof, scene)
    d = mj.MjData(m)
    center, Q, height = start(m, d, mapping)
    cam = ar0234()
    art = Print("27", center, Q@Floor.R_id, tag_image())
    sheet(out/"36h11-27-80mm.svg")
    optical_axis = optical(12.)
    poses = [(0., height)]+[(a, b) for a in BEHIND for b in ABOVE]
    summary = {}
    with closing(Lens(m, cam, [art])) as lens, (out/"visibility.jsonl").open("x") as log:
        for mount, offset in MOUNTS.items():
            detector = DockTags({27: BLACK_M}, camera=cam, refine=True)
            count = Counter()
            for i, (a, b) in enumerate(poses):
                p = center+Q@np.array([-a, 0., b])
                place(m, d, p, Q)
                contact = collisions(m, d)
                origin = p+Q@offset
                bgr, debug = lens.frame(d, origin, Q@optical_axis)
                gray = cv2.cvtColor(cv2.GaussianBlur(bgr, (3, 3), .68), cv2.COLOR_BGR2GRAY)
                obs = detector.detect(gray, epoch=0, stamp_ns=(i+1)*50_000_000)
                tag = obs.observations[27]
                pts = (art.center-origin+BLACK_M*SQUARE@art.R.T)@Q@optical_axis
                uv = cam.pixels(pts) if np.min(pts[:, 2]) > .004 else None
                inside = bool(uv is not None and np.all((uv >= 0) & (uv < [cam.width, cam.height])))
                result = dict(mount=mount, index=i, behind_m=a, above_m=b, decoded=27 in obs.decoded,
                              parked=i == 0, status=tag.status, rendered=debug["27"], contacts=len(contact),
                              inside=inside, nominal_error_mm=None, calibration=None)
                if tag.corners is not None:
                    cases = list(errors(tag.corners, cam, 12., offset, Q.T@(center-p), -Floor.R_id[:, 2]))
                    result.update(calibration=cases, nominal_error_mm=cases[0]["error_mm"])
                if (a in (0., .3, .5, .8) and b in (.16, .32, .5)) or i == 0:
                    if not cv2.imwrite(str(out/f"{mount}-{i:03d}.png"), bgr):
                        raise OSError("write failed")
                if contact:
                    count["fixture_collision"] += 1
                else:
                    count[tag.status] += 1
                write(log, result)
            summary[mount] = count
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--scene", type=Path)
    ap.add_argument("--roof", type=Path)
    ap.add_argument("--flight", type=Path)
    args = ap.parse_args()
    args.out.mkdir()
    cv2.setNumThreads(1)
    result = (flight(args.flight, args.out) if args.flight else parking(args.scene, args.roof, args.out))
    (args.out/"summary.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(result.get("photos_after_23s", result))
