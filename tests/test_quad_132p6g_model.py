import importlib.util
import json
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / 'data/aircraft_models/quad-132p6g/models/v0.1.0'


@pytest.fixture(scope='module')
def profile_module():
    spec = importlib.util.spec_from_file_location('quad_132p6g_plant', PROFILE / 'plant.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def plant(profile_module):
    return profile_module.QuadPlant()


def test_composed_geometry_preserves_shared_meshes_and_collision(plant, profile_module):
    source = ET.parse(profile_module.ASM2_PROXY).getroot()
    source_mesh_dir = (profile_module.ASM2_PROXY.parent / source.find('compiler').get('meshdir')).resolve()
    composed = profile_module.compose_scene()
    meshes = composed.findall('asset/mesh')
    source_meshes = source.findall('asset/mesh')
    assert len(meshes) == len(source_meshes) == plant.model.nmesh
    for mesh, original in zip(meshes, source_meshes, strict=True):
        assert mesh.attrib == {**original.attrib, 'file': str(source_mesh_dir / original.get('file'))}
    aircraft_geoms = composed.findall('worldbody/body/geom')
    assert [geom.attrib for geom in aircraft_geoms] == [
        geom.attrib for geom in source.findall('worldbody/body/geom')
    ]
    body_id = plant.model.body('uav').id
    assert np.count_nonzero((plant.model.geom_bodyid == body_id) & (plant.model.geom_contype != 0)) == 3522
    cad_sites = [plant.model.site(name).pos for name in ('rotor_1', 'rotor_3', 'rotor_0', 'rotor_2')]
    thrust_sites = [plant.model.site(f'px4_rotor_{index}').pos for index in range(1, 5)]
    np.testing.assert_allclose(np.array(cad_sites) - thrust_sites, [
        [0, 0, 0.001444726566396], [-0.0015, 0, 0.001444726566396],
        [0.0015, 0, 0.001444726566396], [-0.0015, 0, 0.001444726566396],
    ], atol=1e-12)
    data = mujoco.MjData(plant.model)
    data.qpos[2] = 0.001
    mujoco.mj_forward(plant.model, data)
    ground_id = plant.model.geom('ground').id
    assert any(ground_id in contact.geom for contact in data.contact)


def test_motor_wrenches_in_px4_order(plant):
    model = plant.model
    data = mujoco.MjData(model)
    assert model.nu == 4
    assert model.body('uav').mass[0] == pytest.approx(0.1326)
    np.testing.assert_allclose(model.body('uav').inertia, [0.0001, 0.00013, 0.0002])
    assert [model.actuator(index).name for index in range(model.nu)] == [
        'motor_1', 'motor_2', 'motor_3', 'motor_4',
    ]
    moments = [[-0.041, -0.0275, -0.0054], [0.041, 0.026, -0.0054],
               [0.041, -0.026, 0.0054], [-0.041, 0.026, 0.0054]]
    for index, moment in enumerate(moments):
        data.ctrl[:] = 0
        data.ctrl[index] = 0.3
        mujoco.mj_forward(model, data)
        np.testing.assert_allclose(data.qfrc_actuator, 0.3 * np.array([0, 0, 1, *moment]), atol=1e-14)


def test_normalized_commands_apply_polynomial_after_independent_motor_lag(plant):
    plant.reset(hover=False)
    command = np.array([0.6, 0.4, 0.5, 0.0])
    for _ in range(270):
        plant.step(command)
    expected_state = command * (1 - np.exp(-0.027 / 0.0267))
    np.testing.assert_allclose(plant.motor_state, expected_state, atol=1e-14)
    plant.step(command)
    expected_force = 0.5281 * expected_state + 0.3744 * expected_state**2
    np.testing.assert_allclose(plant.data.actuator_force, expected_force, atol=1e-14)


def test_trim_holds_hover_without_a_controller(plant):
    plant.reset()
    start = plant.data.qpos.copy()
    assert np.ptp(plant.hover_command) > 0
    for _ in range(10000):
        plant.step(plant.hover_command)
    np.testing.assert_allclose(plant.data.qpos, start, atol=1e-9)
    np.testing.assert_allclose(plant.data.qvel, 0, atol=1e-9)


def sysid_result():
    return dict(tau_s=.02666666666666667,
                thrust_coefficients=[[0, .5281299188733624, .37441130225630276]] * 4,
                I_xx=-5.144e-6, I_yy=3.112e-5, I_zz=2.440e-5, K_tau=7.567e-5)


def test_sysid_motor_adapter_preserves_inertia_and_uses_original_lag_step():
    from rm27_sim.experiments import sysid_motor_demo as demo

    plant, _, curve, _ = demo.load_plant(PROFILE / 'plant.py', sysid_result())
    np.testing.assert_allclose(plant.model.body('uav').inertia, [1e-4, 1.3e-4, 2e-4])
    np.testing.assert_allclose(plant.model.actuator_gear[:, 5], [-.0054, -.0054, .0054, .0054])
    plant.reset(hover=False)
    command = np.array([.6, .4, .5, 0])
    for _ in range(270):
        plant.step(command)
    expected = command * (1 - np.exp(-.027 / sysid_result()['tau_s']))
    np.testing.assert_allclose(plant.motor_state, expected, atol=1e-14)
    plant.step(command)
    np.testing.assert_allclose(plant.data.actuator_force,
                               np.polynomial.polynomial.polyval(expected, curve), atol=1e-14)


@pytest.mark.parametrize('mode', ['hover', 'pulse'])
def test_sysid_demo_hover_and_balanced_vertical_pulse_preserve_sources(tmp_path, mode):
    from rm27_sim.experiments import sysid_motor_demo as demo

    fit_path = tmp_path / 'raw-result.json'
    fit_path.write_text(json.dumps(sysid_result()))
    paths = [PROFILE / 'plant.py', PROFILE / 'profile.xml']
    before = [sha256(path.read_bytes()).hexdigest() for path in paths]
    summary = demo.run(PROFILE / 'plant.py', fit_path, tmp_path / 'run', seconds=2.5, mode=mode)
    assert summary['passed'] is True
    assert summary['sources_unchanged'] is True
    assert summary['model_accuracy_status'] == 'NOT_QUALIFIED'
    assert summary['unused_sysid_parameters']['I_xx'] < 0
    if mode == 'hover':
        np.testing.assert_allclose(summary['final_position_m'], [.0, .0, .35], atol=1e-9)
        np.testing.assert_allclose(summary['final_body_rate_rad_s'], 0, atol=1e-8)
        np.testing.assert_allclose(summary['final_velocity_m_s'], 0, atol=1e-8)
    else:
        # Lag acts on normalized command before the nonlinear thrust curve.
        # Differing trim commands therefore permit small open-loop residuals.
        assert summary['final_position_m'][2] == pytest.approx(.35 + .08 * 9.81 * .4**2, abs=.002)
        assert np.linalg.norm(summary['final_body_rate_rad_s']) < .01
        assert np.linalg.norm(summary['final_velocity_m_s']) < .01
    assert before == [sha256(path.read_bytes()).hexdigest() for path in paths]


def test_sysid_demo_passive_viewer_wiring(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from mujoco import viewer
    from rm27_sim.experiments import sysid_motor_demo as demo

    class PassiveViewer:
        def __init__(self):
            self.cam = SimpleNamespace(lookat=np.zeros(3))
            self.frames = 0

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def is_running(self):
            return True

        def sync(self):
            self.frames += 1

    passive = PassiveViewer()
    monkeypatch.setattr(viewer, 'launch_passive', lambda model, data: passive)
    fit_path = tmp_path / 'raw-result.json'
    fit_path.write_text(json.dumps(sysid_result()))
    summary = demo.run(PROFILE / 'plant.py', fit_path, tmp_path / 'run', seconds=.02, view=True)
    assert summary['passed'] is True
    assert summary['run_kind'] == 'live_view_open_loop'
    assert passive.frames >= 2
