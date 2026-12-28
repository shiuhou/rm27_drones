"""Private full-field perception fixture. All model selection is owned by Sim."""
import argparse
import json
from pathlib import Path

import mujoco as mj
import numpy as np

from rm27_sim.simulation import asm2
from .scene import rotation

DOCK = "rmuc2027_dock_negative_xy"
SLOT = DOCK+"_slot_1"


def build(out):
    out.mkdir()
    cfg = json.loads(asm2.DEFAULT_CONFIG.read_text())
    asm2.write_json(out/"config.json", cfg)
    m, _, _, receipt = asm2.compose_scene(cfg, out, full_field=True)
    print(mj.__version__, receipt["compiled_sha256"], receipt["compile_wall_s"], m.ngeom, flush=True)


def load(directory, out):
    cfg = json.loads((directory/"config.json").read_text())
    return asm2.load_scene(cfg, out, directory, full_field=True)


def rig_bounds(model):
    air = model.body("uav").id
    vertices = []
    for geom in np.flatnonzero((model.geom_bodyid == air) &
                               ((model.geom_contype | model.geom_conaffinity) != 0)):
        if model.geom_type[geom] != mj.mjtGeom.mjGEOM_MESH:
            raise ValueError("expected native ASM2 collision mesh")
        mesh = model.geom_dataid[geom]
        start, count = model.mesh_vertadr[mesh], model.mesh_vertnum[mesh]
        R = np.zeros(9)
        mj.mju_quat2Mat(R, model.geom_quat[geom])
        vertices.append(model.mesh_vert[start:start+count] @ R.reshape(3, 3).T+model.geom_pos[geom])
    return np.vstack(vertices)


def parking_pose(model, data, site=SLOT):
    mj.mj_fwdPosition(model, data)
    pos = data.site(site).xpos.copy()
    R = data.site(site).xmat.reshape(3, 3).copy()
    if abs(R[2, 2]-1) > 1e-7:
        raise ValueError("deck not horizontal")
    return pos, R


def place(model, data, position, R):
    # Initial conditions and camera-only fixtures. Never used as a flight controller.
    q = data.joint("asm2_free").qpos
    q[:3] = position
    mj.mju_mat2Quat(q[3:], np.ascontiguousarray(R).reshape(9))
    data.joint("asm2_free").qvel[:] = 0.
    mj.mj_forward(model, data)


def collisions(model, data):
    air = model.body("uav").id
    pairs = []
    for c in data.contact:
        i, j = c.geom
        if model.geom_bodyid[j] == air:
            j, i = i, j
        if model.geom_bodyid[i] == air and model.geom_bodyid[j] != air:
            pairs.append((model.geom(i).name, model.geom(j).name, float(c.dist)))
    return sorted(pairs, key=lambda x: x[2])


def inspect(scene, out):
    out.mkdir()
    m, _, _, receipt = load(scene, out)
    d = mj.MjData(m)
    p, R = parking_pose(m, d)
    points = rig_bounds(m)
    bottom = float(-points[:, 2].min())
    report = dict(source=receipt["compiled_sha256"], field=receipt["field_sha256"]["model.xml"],
                  geoms=m.ngeom, air_mass=float(m.body("uav").mass[0]),
                  slot=p.tolist(), axes=R.tolist(), body_bottom_m=bottom,
                  bounds_m=np.ptp(points, axis=0).tolist(), checks=[])
    for i in range(1, 5):
        slot = d.site(f"{DOCK}_slot_{i}").xpos.copy()
        for yaw in (0., 45., 90.):
            pose = R @ rotation(z=np.deg2rad(yaw))
            place(m, d, slot+[0, 0, bottom+.001], pose)
            low = collisions(m, d)
            place(m, d, slot+[0, 0, bottom+.042], pose)
            if collisions(m, d):
                raise ValueError("not clear above dock")
            left, right = bottom+.001, bottom+.042
            if low:
                for _ in range(12):
                    z = (left+right)*.5
                    place(m, d, slot+[0, 0, z], pose)
                    if collisions(m, d):
                        left = z
                    else:
                        right = z
            report["checks"].append(dict(slot=i, yaw_in_dock_deg=yaw, conflicts=len(low),
                                         worst=low[:3], clear_height_m=right if low else bottom+.001))
    asm2.write_json(out/"fit.json", report)
    print(report["bounds_m"], report["checks"][0])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--inspect", type=Path)
    args = ap.parse_args()
    if args.inspect:
        inspect(args.inspect, args.out)
    else:
        build(args.out)
