"""Write-only capture of solver intervals. No verdicts or control inputs."""

import json
from pathlib import Path

import mujoco
import numpy as np

from .assets import save, sha


class NativeRecord:
    """Record the pre-step state and the solved interval before mj_forward.

    Allocate for the registered release budget plus one HIL exchange. Only the
    offline reader opens the sealed archive. The controller never gets this object.
    """

    def __init__(self, plant, seconds):
        self.mask = mujoco.mjtState.mjSTATE_INTEGRATION
        size = mujoco.mj_stateSize(plant.model, self.mask)
        length = int(np.ceil((seconds + 0.1) / plant.model.opt.timestep))
        self.inputs = np.empty((length, size))
        self.positions = np.empty((length, 14))
        self.ncon = np.empty(length, dtype=np.int32)
        self.warning = np.empty(length, dtype=bool)
        self.motors = np.empty((length, 8))
        self.contacts = []
        self.index = 0
        self.q, self.v, self.rotors = plant.qadr, plant.dadr, plant.motors
        self.body = plant.body

    def before(self, model, data):
        mujoco.mj_getState(model, data, self.inputs[self.index], self.mask)

    def solved(self, model, data):
        i = self.index
        row = self.positions[i]
        row[0] = data.time
        row[1:8] = data.qpos[self.q : self.q + 7]
        row[8:] = data.qvel[self.v : self.v + 6]
        self.motors[i, :4] = data.ctrl[self.rotors]
        self.motors[i, 4:] = data.actuator_force[self.rotors]
        self.ncon[i] = data.ncon
        self.warning[i] = data.warning.number.any()
        if data.ncon:
            self.contacts.append((i, solver_contacts(model, data)))
        self.index += 1

    def seal(self, directory):
        directory = Path(directory)
        directory.mkdir()
        i = self.index
        archive = directory / "intervals.npz"
        np.savez(
            archive,
            inputs=self.inputs[:i],
            kinematics=self.positions[:i],
            motors=self.motors[:i],
            counts=self.ncon[:i],
            warnings=self.warning[:i],
        )
        raw = directory / "contacts.jsonl"
        with raw.open("x") as stream:
            for item in self.contacts:
                stream.write(json.dumps(item, allow_nan=False) + "\n")
        save(
            directory / "seal.json",
            dict(
                count=i,
                mask=int(self.mask),
                body=self.body,
                qadr=self.q,
                dadr=self.v,
                rotors=self.rotors.tolist(),
                hashes={f.name: sha(f) for f in (archive, raw)},
            ),
        )


def solver_contacts(model, data):
    raw = []
    for j, c in enumerate(data.contact):
        wrench = np.zeros(6)
        if c.efc_address >= 0:
            mujoco.mj_contactForce(model, data, j, wrench)
        raw.append(
            [
                *c.geom.tolist(),
                int(c.efc_address),
                float(c.dist),
                *c.pos.tolist(),
                *c.frame[:3].tolist(),
                *wrench.tolist(),
            ]
        )
    return raw
