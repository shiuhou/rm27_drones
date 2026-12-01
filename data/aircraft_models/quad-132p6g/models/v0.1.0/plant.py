"""Compose the shared ASM2 geometry with the 132.6 g flight configuration."""

import argparse
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from rm27_sim.integration.field import expanded_root


PROFILE = Path(__file__).resolve().with_name('profile.xml')
ASM2_PROXY = PROFILE.parents[5] / 'data/shared_aircraft/v1.0.0/models/asm2_isaac_proxy.xml'
ASM2_PROXY_SHA256 = '2356bc3f8372fe14002521a82d4a9533867c688f8ed3d13cf172c74e17905ae4'
CAD_ROTORS_IN_PX4_ORDER = ('rotor_1', 'rotor_3', 'rotor_0', 'rotor_2')
MAX_ROTOR_OFFSET_M = np.array([0.0016, 0.000001, 0.0015])


def compose_scene():
    if sha256(ASM2_PROXY.read_bytes()).hexdigest() != ASM2_PROXY_SHA256:
        raise ValueError('ASM2 proxy differs from the reviewed geometry source')
    scene = expanded_root(ASM2_PROXY)
    profile = ET.parse(PROFILE).getroot()
    world = scene.find('worldbody')
    body = world.find('body')
    overlay_world = profile.find('worldbody')
    overlay_body = overlay_world.find('body')
    actuators = profile.find('actuator')
    for motor, cad_name in zip(actuators, CAD_ROTORS_IN_PX4_ORDER, strict=True):
        cad_site = body.find(f"site[@name='{cad_name}']")
        log_site = overlay_body.find(f"site[@name='{motor.get('site')}']")
        cad_pos = np.fromstring(cad_site.get('pos'), sep=' ')
        log_pos = np.fromstring(log_site.get('pos'), sep=' ')
        if np.any(np.abs(cad_pos - log_pos) > MAX_ROTOR_OFFSET_M):
            raise ValueError(f"{motor.get('name')}: CAD rotor {cad_name} differs from the reviewed log position")

    scene.set('model', profile.get('model'))
    body.attrib.update(overlay_body.attrib)
    body.remove(body.find('inertial'))
    body.insert(0, overlay_body.find('inertial'))
    body.find('freejoint').set('name', overlay_body.find('freejoint').get('name'))
    body.extend(overlay_body.findall('site'))
    world.extend(item for item in overlay_world if item.tag != 'body')
    scene.remove(scene.find('actuator'))
    scene.extend([profile.find('custom'), profile.find('default'), actuators, profile.find('keyframe')])
    return scene


class QuadPlant:
    def __init__(self):
        self.model = mujoco.MjModel.from_xml_string(ET.tostring(compose_scene(), encoding='unicode'))
        self.data = mujoco.MjData(self.model)
        self._thrust_polynomial = self.model.numeric('thrust_polynomial_N').data.copy()
        self._motor_tau = float(self.model.numeric('motor_time_constant_s').data[0])
        self._hover_key = self.model.key('hover').id
        constant, linear, quadratic = self._thrust_polynomial
        thrust = self.model.key_ctrl[self._hover_key] - constant
        self._hover_command = 2 * thrust / (linear + np.sqrt(linear**2 + 4 * quadratic * thrust))
        self._motor_state = np.empty(self.model.nu)
        self.reset()

    @property
    def hover_command(self):
        return self._hover_command.copy()

    @property
    def motor_state(self):
        return self._motor_state.copy()

    def reset(self, *, hover=True):
        if hover:
            mujoco.mj_resetDataKeyframe(self.model, self.data, self._hover_key)
            self._motor_state[:] = self._hover_command
        else:
            mujoco.mj_resetData(self.model, self.data)
            self._motor_state.fill(0)
        mujoco.mj_forward(self.model, self.data)

    def step(self, motor_command):
        command = np.asarray(motor_command, dtype=float)
        if command.shape != (self.model.nu,) or not np.isfinite(command).all():
            raise ValueError('Expected four finite PX4-order motor commands')
        command = np.clip(command, 0.0, 1.0)
        self.data.ctrl[:] = np.polynomial.polynomial.polyval(self._motor_state, self._thrust_polynomial)
        mujoco.mj_step(self.model, self.data)
        self._motor_state += (command - self._motor_state) * -np.expm1(-self.model.opt.timestep / self._motor_tau)


def main():
    parser = argparse.ArgumentParser(description='Build an MJCF referencing the shared ASM2 mesh files')
    parser.add_argument('output', type=Path, help='New MJCF file for rm27_sim view')
    output = parser.parse_args().output
    scene = compose_scene()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        ET.ElementTree(scene).write(stream, encoding='unicode')


if __name__ == '__main__':
    main()
