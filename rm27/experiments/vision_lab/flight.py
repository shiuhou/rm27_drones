"""One offline, sensor-driven experiment, full field with a temporary centred roof."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import time

import cv2
import numpy as np

from rm27_sim.simulation import asm2
from .departure import Departure, ready
from .field_route import FieldRoute
from .flight_observer import STARTUPS, Observer, RELEASE_TICK
from .flight_sensors import FlightSensors, FRONT, DT, write
from .optics import description
from .plate_local import PlateLocal

MOUNTS = {"original": FRONT, "raised": np.array([.030, 0., .025])}


def run(scene, roof, binary, rgb, out, pitch, width, seed, startup, mission, mount="original",
        local=False, entry_local=False, release_lead=False, printed_edge=False, lock_plate=False,
        plate_velocity=False, settled_brake=False):
    if settled_brake and not plate_velocity:
        raise ValueError("settled brake study requires the plate velocity path")
    if plate_velocity and not lock_plate:
        raise ValueError("plate velocity requires a fixed lock")
    if lock_plate and not printed_edge:
        raise ValueError("plate lock requires the printed-edge path")
    if (printed_edge or release_lead) and not entry_local:
        raise ValueError("release experiment requires the registered early local frame")
    if entry_local and not local:
        raise ValueError("entry anchoring requires --local")
    if local and not mission:
        raise ValueError("plate-relative navigation needs a mission")
    cv2.setNumThreads(1)
    out.mkdir()
    started = time.monotonic()
    config = dict(mode="field_route" if mission else "departure", lamp_crop=mission, startup=startup, seed=seed, pitch=pitch, width=width, profile="AR0234_NOMINAL_H92",
                  mount=mount, p_ic=MOUNTS[mount].tolist(), plate_local=local, entry_local=entry_local,
                  release_lead=release_lead, printed_edge=printed_edge, lock_plate=lock_plate,
                  plate_velocity=plate_velocity, settled_brake=settled_brake,
                  physics="ASM2_v1.0.0_full_field_temporary_roof", firmware=False, hardware=False,
                  truth_for_control=False, external_odometry=False, formal_authority=False,
                  binary_sha256=asm2.digest(binary), rgb_sha256=asm2.digest(rgb))
    asm2.write_json(out/"registration.json", config)
    result = {"status": "INCOMPLETE"}
    try:
        with ExitStack() as stack:
            plant = FlightSensors(stack, scene, roof, out, seed=seed, pitch=pitch, width=width,
                                  p_ic=MOUNTS[mount])
            vision = Observer(stack, plant.camera, plant.R_ic, plant.front, binary, rgb, out,
                              startup=startup, lamp_crop=mission, printed_edge=printed_edge)
            relative = PlateLocal(vision.rig, direct_graphic=printed_edge, plate_velocity=plate_velocity) if local else None
            if mission:
                model = FieldRoute(plant.meta, plant.cfg, plant.geometry, release_lead=release_lead,
                                   settled_brake=settled_brake)
                plant.record_flight(36.)
                asm2.write_json(out/"gates.json", plant.cfg)
            else:
                model = Departure(plant.meta, plant.cfg)
            controls = stack.enter_context((out/"decisions.jsonl").open("x"))
            observations = stack.enter_context((out/"observations.jsonl").open("x"))
            asm2.write_json(out/"optics.json", dict(artwork=description(plant.camera),
                tracking_vio=description(vision.vio_cam), mount=vision.rig, delay_ns=vision.delay))
            until = round((36. if mission else 8.)/DT)
            while plant.tick <= until:
                packet = plant.capture()
                hold_visual = mission and model.withhold(packet.index*DT)
                estimate, status, events = vision.process(packet, withhold=hold_visual,
                    reacquire=printed_edge and model.release_t is not None)
                for event in events:
                    write(observations, event)
                extra = {}
                if relative is not None:
                    extra["vio_input"] = estimate
                    frame_target = model.positioning_target(entry_local)
                    estimate, extra["local"] = relative.update(packet, estimate, status, events, frame_target,
                                                                 masked=lock_plate and hold_visual)
                    status["metric_path_usable"] = bool(estimate and estimate["source"] != "inertial_start")
                motors, info = model.command(packet, estimate, status)
                write(controls, dict(index=packet.index, t=packet.index*DT, estimate=estimate,
                                     status=status, phase=model.phase, motors=motors, stop=model.stop,
                                     withheld=hold_visual, **extra, **info))
                if packet.index % 100 == 0:
                    print(out.name, packet.index*DT, model.phase, status.get("usable"),
                          status.get("reasons"), time.monotonic()-started, flush=True)
                    controls.flush()
                    observations.flush()
                if motors is None or plant.tick == until:
                    break
                fine = mission and model.phase in ("TERMINAL", "RELEASE", "RECOVERY")
                plant.advance(motors, free_flight=plant.tick >= RELEASE_TICK+100 and not fine)
            if mission:
                with (out/"route.json").open("x") as log:
                    write(log, model.receipt())
                plant.recording.seal(out/"native")
            result.update(status=model.stop or "TIME_LIMIT", phase=model.phase, t=plant.tick*DT,
                          first_correction_ns=vision.first_usable, hover_estimate=ready(model.history),
                          physics_steps=plant.steps, contact="OFFLINE_ONLY" if mission else "NOT_RUN",
                          recovery="OFFLINE_ONLY" if mission else "NOT_RUN")
    except Exception as exc:
        result.update(status="HARNESS_DEFECT", detail=str(exc))
        raise
    finally:
        result.update(wall_s=time.monotonic()-started)
        asm2.write_json(out/"result.json", result)
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("scene", "roof", "binary", "rgb", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--mission", action="store_true")
    p.add_argument("--local", action="store_true")
    p.add_argument("--entry-local", action="store_true")
    p.add_argument("--release-lead", action="store_true")
    p.add_argument("--settled-brake", action="store_true")
    p.add_argument("--plate-velocity", action="store_true")
    p.add_argument("--lock-plate", action="store_true")
    p.add_argument("--printed-edge", action="store_true")
    p.add_argument("--mount", choices=MOUNTS, default="original")
    p.add_argument("--seed", type=int, default=41)
    p.add_argument("--startup", default="jerk", choices=STARTUPS)
    p.add_argument("--pitch", type=float, default=12.)
    p.add_argument("--width", type=int, default=1920, choices=(640, 1280, 1920))
    run(**vars(p.parse_args()))
