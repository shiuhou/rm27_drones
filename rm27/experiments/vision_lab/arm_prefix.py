"""Run the new-camera flight packets through the ARM executables under QEMU.

Host resampling is intentionally shared with the recorded x86 run. No device,
hardware timing, trajectory alignment or posterior equality across CPUs is assumed.
"""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import struct
from types import SimpleNamespace

import cv2
import numpy as np

from .runtime.fusion import admission
from .flight_sensors import write
from .green import TOOLS, measure, pixel_session, synthetic_stamp
from .native import loader, probe
from .optics import ar0234
from .reobserve import packets
from .replay import health, snapshot
from .scene import ORIGIN, STEP


def check(folder, binary, rgb, out):
    cv2.setNumThreads(1)
    reg = json.loads((folder/"registration.json").read_text())
    recorded = [json.loads(s) for s in (folder/"observations.jsonl").read_text().splitlines()]
    if reg["profile"] != "AR0234_NOMINAL_H92" or reg["mode"] not in {"departure","field_route"}:
        raise ValueError("expected synthetic launch")
    out.mkdir()
    profile = folder/"profile/estimator_config.yaml"
    cmd = loader()+[str(binary), str(profile), "--snapshots"]
    pixel = loader()+[str(rgb), "--config", str(TOOLS/"simulation_green.conf"), "--pixel-chroma"]
    header, frame = [], None
    counts, first, errors = Counter(), None, []
    different_lamp = []
    with ExitStack() as stack:
        log = stack.enter_context((out/"responses.jsonl").open("x"))
        call = stack.enter_context(probe.probe_session(SimpleNamespace(out=out, threads=2), cmd))
        detect = stack.enter_context(pixel_session(pixel, backend="pixel-chroma"))
        for packet in packets(folder, ar0234(reg["width"])):
            t = ORIGIN + packet.index*STEP
            header.append((t, packet.imu))
            if frame is not None:
                stamp, gray, lamp = frame
                expected = recorded[stamp.sequence]["native"]
                quality = health(gray)
                skipped = quality["contrast"] < 6
                if (expected["ts"] != stamp.timestamp_ns or expected["imu"] != packet.index+1
                        or bool(expected.get("skipped")) != skipped
                        or expected["optical_frame"] != stamp.sequence*10
                        or not 2 <= len(header) <= 128):
                    raise ValueError("inconsistent shared input")
                if skipped:
                    row = dict(seq=stamp.sequence,ts=stamp.timestamp_ns,skipped=True,
                               imu=packet.index+1,updated=False,state=None)
                else:
                    data = bytearray(struct.pack("<qI", stamp.timestamp_ns, len(header)))
                    for ts, sample in header:
                        data.extend(struct.pack("<q6d", ts, *sample))
                    reply = call((memoryview(data), memoryview(gray).cast("B")))
                    row = snapshot(stamp, stamp.sequence, packet.index+1, reply)
                    row["updated"] = probe.has_update(row)
                    header.clear()
                row.update(quality, imu_end_ns=t)
                why = admission(row, stamp.timestamp_ns+50_000_000)
                if recorded[stamp.sequence]["decision"]["status"] == "withheld":
                    why = "withheld"
                counts[why] += 1
                if first is None and why == "accepted":
                    first = (stamp.timestamp_ns-ORIGIN)*1e-9+.05
                old = expected["green"]
                if (old["kind"] != lamp["kind"] or
                        (old["xy"] is not None and not np.allclose(old["xy"],lamp["xy"],atol=.001,rtol=0))):
                    different_lamp.append(stamp.sequence)
                if expected["state"] and row["state"]:
                    errors.append(float(np.linalg.norm(np.subtract(expected["state"]["p"], row["state"]["p"]))))
                write(log, dict(arm=row, decision=why, green=lamp, x86=recorded[stamp.sequence]["decision"]["status"]))
                frame = None
            if packet.bgr is not None and packet.index//10 < len(recorded):
                im = cv2.resize(packet.bgr, (640, 480), interpolation=cv2.INTER_AREA)
                stamp = synthetic_stamp(0, packet.index//10, t)
                lamp = im
                if reg.get("lamp_crop"):
                    h,w = packet.bgr.shape[:2]
                    lamp = packet.bgr[h//2-240:h//2+240,w//2-320:w//2+320]
                frame = stamp, cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), measure(detect, stamp, lamp)
    if sum(counts.values()) != len(recorded):
        raise ValueError("incomplete input")
    info = dict(scope="ARM64_QEMU_OFFLINE_FUNCTION_ONLY", origin=folder.name, sha256=probe.digest(binary),
                rgb_sha256=probe.digest(rgb), profile=probe.digest(profile), events=dict(counts),
                first_delivery_s=first, common_snapshots=len(errors),
                maximum_position_difference_m=max(errors, default=None), lamp_mismatches=different_lamp,
                inputs="host-resampled pixels + complete source IMU; original diagnostic exclusion schedule")
    (out/"receipt.json").write_text(json.dumps(info, indent=2)+"\n")
    print(info)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("folder", "binary", "rgb", "out"):
        p.add_argument(key, type=Path)
    check(**vars(p.parse_args()))
