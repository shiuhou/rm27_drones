"""Exercise the new runtime interface without rewriting historical flight evidence."""
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
import pytest

from rm27.integration import drone
from rm27.integration.drone_v2 import ROOT


def config():
    return json.loads((ROOT / "configs/drone_v2.json").read_text())


def compose(count=1):
    root = ET.fromstring('<mujoco><option timestep=".002"/><worldbody/></mujoco>')
    for i in range(count):
        drone.add(root, f"drone_{i+1}", [i*.3, 0, .5], [1, 0, 0, 0], config())
    return root


def test_multiple_instances_keep_assets_sensors_and_motors_separate():
    m = mujoco.MjModel.from_xml_string(ET.tostring(compose(2), encoding="unicode"))
    d = mujoco.MjData(m)
    assert m.nq == 14 and m.nu == 8
    assert m.body_mass[m.body("drone_1").id] == pytest.approx(.15)
    d.act[:4] = d.ctrl[:4] = .15 * 9.81 / 4
    mujoco.mj_step(m, d, nstep=100)
    assert d.qpos[2] == pytest.approx(.5, abs=1e-9)
    assert d.qpos[9] < .35
    assert m.sensor("drone_1_gyro").id != m.sensor("drone_2_gyro").id


def test_geometry_config_mismatch_requires_rebuild():
    cfg = config()
    cfg["rotor_center_offset_m"] = .03
    root = ET.fromstring('<mujoco><worldbody/></mujoco>')
    with pytest.raises(ValueError, match="rebuild"):
        drone.add(root, "drone_1", [0, 0, .5], [1, 0, 0, 0], cfg)


def test_explicit_dynamics_override_applies_to_v2():
    cfg = config()
    values = dict(mass_kg=.16, inertia_kg_m2=[.0002, .0002, .0003],
                  max_rotor_thrust_N=1.2, motor_time_constant_s=.05,
                  yaw_torque_per_thrust_m=.02)
    cfg.update(mass_kg=.16, dynamics_override=values)
    root = ET.fromstring('<mujoco><worldbody/></mujoco>')
    drone.add(root, "uav", [0, 0, .5], [1, 0, 0, 0], cfg)
    m = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    assert m.body_mass[m.body("uav").id] == pytest.approx(.16)
    np.testing.assert_allclose(m.body_inertia[m.body("uav").id], values["inertia_kg_m2"])
    np.testing.assert_allclose(m.actuator_ctrlrange[:, 1], 1.2)
    np.testing.assert_allclose(m.actuator_gear[:, 5], [.02, -.02, .02, -.02])


def test_fuselage_uses_open_cage_proxies_and_no_visual_collisions():
    m = mujoco.MjModel.from_xml_string(ET.tostring(compose(), encoding="unicode"))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    for g in range(m.ngeom):
        if "visual_" in m.geom(g).name:
            assert m.geom_contype[g] == m.geom_conaffinity[g] == 0
    groups = np.array([0, 0, 0, 1, 0, 0], dtype=np.uint8)
    for sx in [-1, 1]:
        for sy in [-1, 1]:
            hit = np.array([-1], dtype=np.int32)
            distance = mujoco.mj_ray(m, d, np.array([sx*.0275+.011, sy*.0275+.004, .6]),
                                    np.array([0., 0., -1.]), groups, 1, -1, hit)
            assert distance < 0
