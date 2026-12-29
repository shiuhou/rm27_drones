"""Compare individual AprilTags and optional calibrated multi-print layout in saved images."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from rm27_tracking.detectors.april_tag import DockTags
from .scale import TAG_IDS, BLACK_M
from .scene import Floor
from .dock import readout
from .optics import description, registered

# Tag right = -dock Y. Tag down = -dock X. Each print points towards dock +X.
HALF = .07375
LAYOUT = {27: [HALF, HALF], 28: [-HALF, HALF], 29: [HALF, -HALF], 30: [-HALF, -HALF]}


def recorded_lenses(record, legacy112=False):
    """The first synthetic surveys pre-date recording the lens. Never guess."""
    if legacy112:
        if "optics" in record or "lenses" in record:
            raise ValueError("legacy override only applies to unlabelled historical surveys")
        return {w: registered(w, "legacy112") for w in (640, 1280)}
    if not record.get("lenses") or not record.get("optics"):
        raise ValueError("missing lens registration, check the original survey")
    cameras = {}
    for key, info in record["lenses"].items():
        width = int(key)
        camera = registered(width, record["optics"])
        expected = description(camera)
        expected["profile"]["radtan"] = list(camera.radtan)
        if info.get("profile") != expected["profile"] or info.get("horizontal_deg") != expected["horizontal_deg"]:
            raise ValueError("survey intrinsics differ from the registered lens")
        cameras[width] = camera
    return cameras


def inspect(directory, out, legacy112=False):
    cv2.setNumThreads(1)
    record = json.loads((directory/"placement.json").read_text())
    old = record["slot"] != "roof_center"
    profile = {i: BLACK_M for i in TAG_IDS} if old else {27: BLACK_M}
    cameras = recorded_lenses(record, legacy112)
    out.mkdir()
    rows = []
    for width, cam in cameras.items():
        decoders = {key: DockTags(profile, camera=cam, refine=(key == "refined"))
                    for key in ("raw", "refined")}
        with (directory/f"views-{width}.jsonl").open() as log:
            for seq, r in enumerate(map(json.loads, log)):
                gray = cv2.imread(str(directory/r["photo"]), cv2.IMREAD_GRAYSCALE)
                for key, tags in decoders.items():
                    f = tags.detect(gray, epoch=0, stamp_ns=seq*50_000_000)
                    row = dict(width=width, decoder=key, role=r["name"], pitch=int(r["pitch"]), seen=f.decoded,
                               slot=f.observations[27].status, coast=False)
                    if old:
                        joint = tags.localise(f, LAYOUT)
                        row["layout"] = joint.status
                    # Optical validation at a known synthetic offset. No image is labelled from the decoded ID.
                    if r["name"].startswith("vertical_") and r["pitch"] == 90:
                        h = int(r["name"].split("_")[1])*.01-.029
                        exp = np.array([0., 0., h])
                        row["direct"] = readout(f.observations[27], exp, np.eye(3))
                        if old:
                            row["joint"] = readout(joint, exp-np.r_[LAYOUT[27], 0.], np.eye(3))
                    rows.append(row)
            if old:
                # One parked aircraft blocks its tag, check the deck estimate separately.
                frame = cv2.imread(str(directory/f"dock_{width}_1.png"), cv2.IMREAD_GRAYSCALE)
                for key, tags in decoders.items():
                    f = tags.detect(frame, epoch=0, stamp_ns=100*50_000_000)
                    joint = tags.localise(f, LAYOUT)
                    exp = Floor.R_id.T @ np.array([HALF-.07, HALF-.07, -.42])
                    rows.append(dict(width=width, decoder=key, role="external_occlusion", pitch=90,
                                     seen=f.decoded, slot=f.observations[27].status, layout=joint.status,
                                     joint=readout(joint, exp, np.eye(3))))
    (out/"slots.json").write_text(json.dumps(rows, allow_nan=False, indent=2)+"\n")
    for w in cameras:
        g = [r for r in rows if r["decoder"] == "refined" and r["width"] == w]
        print(w, "parked", [r["seen"] for r in g if r["role"]=="parked"], "up",
              [(r["role"], r["seen"]) for r in g if r["role"].startswith("vertical") and r["pitch"]==90],
              "occlusion", [r["joint"]["error_mm"] for r in g if r["role"]=="external_occlusion"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--legacy112", action="store_true", help="unlabelled historical synthetic surveys only")
    inspect(**vars(ap.parse_args()))
