"""Recompute launch localization using saved camera + IMU packets only. Zero physics."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path

import cv2
import numpy as np

from .flight_observer import STARTUPS, Observer
from .flight_sensors import Packet, write
from .native import probe
from .optics import ar0234, description


def packets(directory, camera):
    def image(i, name, shape, mode):
        frame = cv2.imread(str(directory/"camera"/f"{name}_{i:05d}.png"), mode)
        if frame is None or frame.shape != shape:
            raise ValueError("missing camera input or wrong dimensions")
        return frame

    with (directory/"sensor_packets.jsonl").open() as file:
        for i, line in enumerate(file):
            s = json.loads(line)
            if (s["index"] != i or s["camera"] != (i % 10 == 0) or s["flow"] != (i % 5 == 0)
                    or s["flow"] != (s["range_m"] is not None)):
                raise ValueError("broken exposure sequence")
            bgr = image(i, "front", (camera.height, camera.width, 3), cv2.IMREAD_COLOR) if s["camera"] else None
            down = image(i, "down", (120, 160), cv2.IMREAD_GRAYSCALE) if s["flow"] else None
            yield Packet(i, np.asarray(s["imu"]), bgr, down, s["range_m"])


def run(inputs, binary, rgb, out, startup):
    cv2.setNumThreads(1)
    source = json.loads((inputs/"registration.json").read_text())
    optics = json.loads((inputs/"optics.json").read_text())
    camera = ar0234(source["width"])
    if (source["binary_sha256"] != probe.digest(binary) or source["rgb_sha256"] != probe.digest(rgb)
            or json.loads(json.dumps(description(camera))) != optics["artwork"]):
        raise ValueError("mismatched build or camera")
    rig = optics["mount"]
    out.mkdir()
    decisions = Counter()
    with ExitStack() as stack:
        vision = Observer(stack, camera, np.asarray(rig["R_ic"]), np.asarray(rig["p_ic"]), binary, rgb, out,
                          delay_ns=optics["delay_ns"], startup=startup, lamp_crop=source.get("lamp_crop", False))
        observations = stack.enter_context((out/"observations.jsonl").open("x"))
        states = stack.enter_context((out/"decisions.jsonl").open("x"))
        for packet in packets(inputs, camera):
            estimate, status, events = vision.process(packet)
            for event in events:
                decisions[event["decision"]["status"]] += 1
                write(observations, event)
            write(states, dict(index=packet.index, estimate=estimate, status=status))
        receipt = dict(source=inputs.name, input_sha256=probe.digest(inputs/"sensor_packets.jsonl"),
                       startup=startup, imu=vision.count, first_correction_ns=vision.first_usable,
                       events=dict(decisions), physics_steps=0)
    (out/"receipt.json").write_text(json.dumps(receipt, indent=2)+"\n")
    print(receipt)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("inputs", "binary", "rgb", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--startup", choices=STARTUPS, required=True)
    run(**vars(p.parse_args()))
