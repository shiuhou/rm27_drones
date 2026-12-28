"""Workstation-only optical/IMU plant boundary. Only sensor packets go to the experiment.

The renderer, collision logger, static model geometry and initial placement live here.
Observations, commands and offline physical traces are separate files.
"""
from contextlib import ExitStack, closing
from dataclasses import dataclass
import json
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np

from rm27_non_rl.geometry import _compiled_contact_geometry
from rm27_sim.simulation import asm2
from .facility import collisions, place
from .field_camera import FRONT, Lens, Print, optical, prints
from .optics import ar0234
from .roof import load_roof, start
from .scale import tag_image
from .scene import Floor

DT = .005
FLIP = np.diag([1., -1., -1.])
FLOW_OFFSET = np.array([0., 0., -.021])
PITCH = 12.


@dataclass(frozen=True)
class Packet:
    index: int
    imu: np.ndarray
    bgr: np.ndarray | None
    down: np.ndarray | None
    range_m: float | None


def write(file, data):
    def native(value):
        if isinstance(value, np.ndarray):
            return value.tolist()
        if isinstance(value, np.generic):
            return value.item()
        raise TypeError(type(value).__name__)
    file.write(json.dumps(data, default=native, allow_nan=False, separators=(",", ":"))+"\n")


class FlightSensors:
    """Own a fresh native assembly. Never export MjData or a truth estimate to guidance."""
    def __init__(self, stack: ExitStack, scene: Path, roof: Path, out: Path, *, seed=41, pitch=PITCH,
                 width=1280, p_ic=FRONT):
        self.front = np.asarray(p_ic, float)
        if self.front.shape != (3,) or not np.isfinite(self.front).all():
            raise ValueError("invalid camera offset")
        m, mapping, self.record = load_roof(roof, scene)
        self.meta = json.loads((asm2.ROOT/"data/shared_aircraft/v1.0.0/models/plant.json").read_text())
        self.cfg = json.loads((asm2.ROOT/"configs/asm2_integrated.json").read_text())
        self.cfg["contact_outcome_profile"] = asm2.ContactOutcomePolicy.OUTCOME
        self.plant = asm2.Plant(m, self.meta, {})
        self.scorer = asm2.ContactScorer(self.plant, mapping, self.meta, self.cfg)
        self.geometry = _compiled_contact_geometry(self.plant, self.scorer)
        self.data = d = self.plant.data
        deck, R, height = start(m, d, mapping)
        place(m, d, deck+[0., 0., height], R)
        if collisions(m, d) or np.any(d.act) or np.any(d.ctrl):
            raise ValueError("unclear start")
        self.truth = stack.enter_context((out/"physics.jsonl").open("x"))
        self.contacts = stack.enter_context((out/"contact_intervals.jsonl").open("x"))
        self.inputs = stack.enter_context((out/"sensor_packets.jsonl").open("x"))
        self.photos = out/"camera"
        self.photos.mkdir()
        self.camera = ar0234(width)
        self.R_ic = optical(pitch)
        planes = [Print("27", deck, R@Floor.R_id, tag_image())]+prints(d, mapping, ids=())
        self.main = stack.enter_context(closing(Lens(m, self.camera, planes)))
        self.flow = stack.enter_context(closing(Lens(m, Floor.camera, planes[:1])))
        self.tick = 0
        self.recording = None
        self.steps = 0
        self.rng = np.random.default_rng(seed)
        self.imu_bias = self.rng.normal(0., [.001]*3+[.014]*3)
        self.optical_rng = np.random.default_rng(seed+145)
        self.range_rng = np.random.default_rng(seed+140)
        self.mapping_file = asm2.ROOT/self.cfg["target_mapping"]
        # Launch-vehicle pose and surface geometry are retained only for external scoring.
        asm2.write_json(out/"offline.json", dict(
            start_deck_m=deck.tolist(), local_to_world=R.tolist(), start_body_height_m=height,
            target_sha256=asm2.digest(self.mapping_file), target=mapping,
            model_sha256=self.record["compiled_sha256"], flight_sensor_seed=seed,
            gyro_accel_bias=self.imu_bias.tolist()))
        # Gravity settle before the sensor clock starts. Same duration as the parked survey.
        mj.mj_step(m, d, nstep=round(.5/m.opt.timestep))
        mj.mj_forward(m, d)
        self.steps = round(.5/m.opt.timestep)
        self.check()
        self.last_command = np.zeros(4)

    def check(self):
        if (np.any(self.data.warning.number) or not np.isfinite(self.data.qpos).all()
                or abs(self.data.time-(.5+self.tick*DT)) > 1e-7):
            raise ValueError("invalid native timeline or physics warning")

    def ray(self, point, axis):
        group = np.array([1, 1, 1, 0, 0, 0], np.uint8)
        geom = np.zeros(1, np.int32)
        value = mj.mj_ray(self.plant.model, self.data, point, np.ascontiguousarray(axis), group, 1,
                          self.plant.body, geom)
        # Invalid readings are unavailable, including the blind zone next to the floor.
        return float(value+self.range_rng.normal(0., .003)) if .1 < value < 5. else 0.

    def capture(self):
        d, i = self.data, self.tick
        # No sampled plant position or quaternion crosses the Packet boundary.
        state = self.plant.state()
        p, R = state.position, state.rotation
        imu = np.r_[d.sensor("lab_gyro").data, d.sensor("lab_accelerometer").data].copy()
        imu += self.imu_bias+self.rng.normal(0., [.0024]*3+[.028]*3)
        bgr = floor = distance = None
        if i % 10 == 0:
            bgr, _ = self.main.frame(d, p+R@self.front, R@self.R_ic)
            bgr = cv2.GaussianBlur(bgr, (3, 3), .68)
            bgr = cv2.add(bgr, self.optical_rng.integers(0, 5, bgr.shape, np.uint8))
            if not cv2.imwrite(str(self.photos/f"front_{i:05d}.png"), bgr):
                raise OSError("image write failure")
        if i % 5 == 0:
            down_origin, view = p+R@FLOW_OFFSET, R@Floor.R_id
            distance = self.ray(down_origin, view[:, 2])
            if distance:
                down, _ = self.flow.frame(d, down_origin, view)
                floor = cv2.cvtColor(down, cv2.COLOR_BGR2GRAY)
            else:
                floor = np.zeros((Floor.camera.height, Floor.camera.width), np.uint8)
            if not cv2.imwrite(str(self.photos/f"down_{i:05d}.png"), floor):
                raise OSError("flow write failure")
        write(self.inputs, dict(index=i, imu=imu, camera=bgr is not None, flow=floor is not None, range_m=distance))
        write(self.truth, dict(index=i, t=i*DT, p=p, R=R, v=state.velocity, w=state.omega_body,
                              motors=d.act[self.plant.activation], held=self.last_command))
        return Packet(i, imu, bgr, floor, distance)

    def record_flight(self, seconds):
        from rm27_non_rl.sensor_mission.native_record import NativeRecord
        if self.steps < 1 or self.tick != 0 or self.recording is not None or not 0 < seconds <= 36.:
            raise ValueError("invalid flight budget")
        self.recording = NativeRecord(self.plant, seconds)

    def advance(self, motors, *, free_flight):
        u = np.asarray(motors, float)
        if (u.shape != (4,) or not np.isfinite(u).all() or np.min(u) < 0.
                or np.max(u) > self.meta["max_rotor_thrust_N"]):
            raise ValueError("invalid simulated actuator input")
        m, d = self.plant.model, self.data
        d.ctrl[self.plant.motors] = u
        self.last_command = u.copy()
        step = self.meta["free_flight_dt_s" if free_flight else "contact_dt_s"]
        m.opt.timestep = step
        # Do not skip intervals in the approach, contact or recovery windows.
        n = round(DT/step)
        if self.tick < 500:
            mj.mj_step(m, d, nstep=n)
        else:
            for _ in range(n):
                record = self.recording if self.tick >= 560 else None
                if record is not None:
                    record.before(m, d)
                before = self.plant.state()
                mj.mj_step(m, d)
                if record is not None:
                    record.solved(m, d)
                if d.ncon:
                    if self.tick < 560:
                        # These include takeoff support. Full native contact
                        # manifolds can contain hundreds of support triangles.
                        support = collisions(m, d)
                        if support:
                            write(self.contacts, dict(t=d.time-.5-step, initial_support=support[0],
                                                      count=len(support), dt=step))
                    else:
                        contacts = self.scorer.active(d, before)
                        if contacts:
                            write(self.contacts, dict(t=d.time-.5-step, records=contacts, dt=step,
                                                      qualified=self.scorer.policy.qualified(contacts)))
        # Evaluate passive accelerometer and gyro at the new timestamp, after interval logging.
        mj.mj_forward(m, d)
        self.steps += n
        self.tick += 1
        self.check()
