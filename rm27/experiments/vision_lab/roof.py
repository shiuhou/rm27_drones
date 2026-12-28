"""Temporary flush cover spanning the whole hangar, in a private COPY of the full field.

The native slot diagnostics keep their own source and result. No Sim assets change.
A passive IMU at the model's COM is added for workstation sensor experiments.
"""
import argparse
import json
from pathlib import Path
import time
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np

from rm27_sim.simulation import asm2
from .facility import DOCK, rig_bounds
from .scene import rotation

LID = "vision_lab_roof"
THICKNESS = .002


def build(scene, out):
    out.mkdir()
    base = scene/"scene.xml"
    root = ET.parse(base)
    world = root.getroot().find("worldbody")
    deck = world.find(f"body[@name='{DOCK}']")
    if deck is None or root.find("sensor") is not None:
        raise ValueError("unexpected base model")
    boxes = deck.findall("geom[@type='box']")
    mid = np.array([np.fromstring(elem.get("pos"), sep=" ") for elem in boxes])
    half = np.array([np.fromstring(elem.get("size"), sep=" ") for elem in boxes])
    bounds = np.array([(mid-half).min(axis=0), (mid+half).max(axis=0)])
    if not np.allclose(bounds, [[-.15, -.15, 0.], [.15, .15, .2]]):
        raise ValueError("new CAD requires measurement")
    # This is a rigid fixture. The original slot bottoms, walls and mesh remain.
    ET.SubElement(deck, "geom", name=LID, type="box", pos=f"0 0 {bounds[1, 2]+THICKNESS/2}",
                  size=f".15 .15 {THICKNESS/2}", rgba=".40 .46 .50 1", group="2",
                  contype="1", conaffinity="1", friction=".8 .01 .001", solref=boxes[0].get("solref"),
                  solimp=boxes[0].get("solimp"))
    body = world.find("body[@name='uav']")
    if body is None or body.find("inertial").get("pos") != "0 0 0":
        raise ValueError("unexpected ASM2 origin")
    ET.SubElement(body, "site", name="lab_imu", pos="0 0 0", size=".001", rgba="0 0 0 0")
    sensors = ET.SubElement(root.getroot(), "sensor")
    for name in ("gyro", "accelerometer"):
        ET.SubElement(sensors, name, name="lab_"+name, site="lab_imu")
    xml = out/"roof.xml"
    root.write(xml, encoding="unicode")
    identities = dict(base_xml_sha256=asm2.digest(base), xml_sha256=asm2.digest(xml),
                      version=mj.__version__, mode="TEMPORARY_ROOF_AND_IMU",
                      width_m=.30, length_m=.30, thickness_m=THICKNESS)
    asm2.write_json(out/"configuration.json", identities)
    started = time.monotonic()
    m = mj.MjModel.from_xml_path(str(xml))
    binary = out/"roof.mjb"
    mj.mj_saveModel(m, str(binary))
    identities.update(compiled_sha256=asm2.digest(binary), compile_s=time.monotonic()-started,
                      ngeom=m.ngeom, nsensor=m.nsensor)
    asm2.write_json(out/"roof.json", identities)
    print(identities)


def load_roof(directory, scene):
    source = json.loads((scene/"scene_provenance.json").read_text())
    record = json.loads((directory/"roof.json").read_text())
    cfg = json.loads((scene/"config.json").read_text())
    target = json.loads((asm2.ROOT/cfg["target_mapping"]).read_text())
    _, _, manifest = asm2.current_field()
    if (record["base_xml_sha256"] != source["scene_xml_sha256"] or not source["full_field"]
            or record["version"] != mj.__version__ or manifest["runtime_hashes"] != source["field_sha256"]
            or asm2.digest(directory/"roof.mjb") != record["compiled_sha256"]
            or asm2.digest(directory/"roof.xml") != record["xml_sha256"]
            or any(asm2.digest(k) != v for k, v in source["aircraft_and_config_sha256"].items())):
        raise ValueError("roof or parent provenance mismatch")
    m = mj.MjModel.from_binary_path(str(directory/"roof.mjb"))
    return m, target, record


def start(m, d, target):
    """Initial condition only. This is not an onboard estimate."""
    mj.mj_fwdPosition(m, d)
    geom = d.geom(LID)
    center = geom.xpos.copy()
    center[2] += m.geom(LID).size[2]
    line = target["armor_surface_center_m"]-center
    yaw = np.arctan2(line[1], line[0])
    return center, rotation(z=yaw), -float(np.min(rig_bounds(m)[:, 2]))+.0005


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scene", type=Path)
    p.add_argument("out", type=Path)
    build(**vars(p.parse_args()))
