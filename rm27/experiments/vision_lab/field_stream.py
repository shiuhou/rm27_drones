"""Paced, read-only full-resolution sensor archive. No controller or simulation access."""
import argparse
from contextlib import ExitStack
from collections import Counter
import json
from pathlib import Path
import shutil
from time import monotonic_ns
from types import SimpleNamespace

import cv2
import numpy as np

from rm27_tracking.shared import SharedConfig, run_shared
from rm27_tracking.detectors.april_tag import DockTags
from rm27_tracking.detectors.plate import FixedGraphic
from .evaluate import lines, distribution
from .runtime.fusion import admission
from .native import docker, probe
from .optics import ar0234
from .replay import Inputs, encode, health, snapshot
from .scene import graphic, ORIGIN, STEP
from .scale import BLACK_M
from .shared import Paced
from rm27_tracking.detectors.chroma_probe import chroma_probe


class FieldInputs(Inputs):
    """Preload exactly the camera frames delivered before shutdown. Decode is not timed."""
    def __init__(self, path, binary):
        reg = json.loads((path/"registration.json").read_text())
        if (reg["profile"] != "AR0234_NOMINAL_H92" or reg["width"] != 1920
                or reg["binary_sha256"] != probe.digest(binary)):
            raise ValueError("not a matching field stream")
        self.fps = 20
        self.camera = ar0234()
        self.record = list(lines(path/"observations.jsonl"))
        packets = list(lines(path/"sensor_packets.jsonl"))
        if not 0 < len(self.record) == (len(packets)-1)//10 <= 720:
            raise ValueError("unexpected archive length")
        self.t = np.array([e["native"]["ts"] for e in self.record])
        self.imu_t = ORIGIN+STEP*np.arange(len(packets))
        if (not np.array_equal(self.t, self.imu_t[:len(self.t)*10:10]) or
                any(r["index"] != i or r["camera"] != (i%10 == 0) for i,r in enumerate(packets))):
            raise ValueError("unaligned sensor packets")
        self.imu = np.array([r["imu"] for r in packets])
        self.front = [cv2.imread(str(path/f"camera/front_{i*10:05d}.png")) for i in range(len(self.t))]
        if any(frame is None or frame.shape != (1080,1920,3) for frame in self.front):
            raise ValueError("missing raw exposure")
        for im in self.front:
            im.flags.writeable = False


def measure_elapsed(records, key):
    return distribution(r.get(key) for r in records if key in r)


def run(folder, binary, library, out, method, tag, *, resize_first=False):
    cv2.setNumThreads(1)
    out.mkdir()
    src = FieldInputs(folder, binary)
    source = Paced(src)
    settings = SharedConfig(source.frames, 60)

    shutil.copytree(folder/"profile",out/"profile")
    name, command = docker(binary, out, "--snapshots")
    detector = FixedGraphic(graphic(), BLACK_M, method=method)
    tags = DockTags({27:BLACK_M}, camera=src.camera, refine=True)
    vio, tracking = [], {}
    consumed = 0

    def process(stamp, mono):
        nonlocal consumed
        i = len(vio)
        if stamp.sequence != i or src.t[i] != stamp.timestamp_ns:
            raise ValueError("unordered exposure")
        gray = mono if resize_first else cv2.resize(mono,(640,480),interpolation=cv2.INTER_AREA)
        quality = health(gray)
        packet, total = src.packet(i, consumed)
        if quality["contrast"] >= 6:
            response = call((memoryview(packet),memoryview(gray).cast("B")))
            row = snapshot(stamp, i, total, response)
            consumed = total
            row["updated"] = probe.has_update(row)
        else:
            row = dict(seq=i, ts=stamp.timestamp_ns, skipped=True, state=None)
        row.update(quality, imu_end_ns=int(src.imu_t[total-1]))
        ms = (monotonic_ns()-stamp.host_received_monotonic_ns)*1e-6
        # Delay budget counts waiting for a 5 ms bracketing IMU sample.
        row.update(ingress=stamp.host_received_monotonic_ns, vio_ms=ms, ready_ms=5.+ms,
                   accepted=admission(row, stamp.timestamp_ns+50_000_000))
        vio.append(row)

    def recognize(stamp, image):
        i = stamp.sequence
        if stamp.timestamp_ns != src.t[i] or i in tracking:
            raise ValueError("tracking source mismatch")
        start = monotonic_ns()
        status, xy = colour(stamp, image)
        lamp = monotonic_ns()
        gray = cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        board = detector.detect(gray,src.camera)
        tick = monotonic_ns()
        # A diagnostic only. No labels or source phases are read to schedule the detector.
        use_tag = tag == "departure" and i <= 82
        dock = tags.detect(gray,epoch=stamp.stream_id,stamp_ns=stamp.timestamp_ns) if use_tag else None
        end = monotonic_ns()
        tracking[i] = dict(ingress=stamp.host_received_monotonic_ns, kind=status, xy=xy,
                           green_ms=(lamp-start)*1e-6, board=encode(board), board_ms=(tick-lamp)*1e-6,
                           dock_ms=(end-tick)*1e-6 if use_tag else None, ids=dock.decoded if use_tag else None,
                           tracking_ms=(end-stamp.host_received_monotonic_ns)*1e-6)

    result = dict(mode="HOST_PACED_PRELOADED", tag=tag, method=method, resize_first=resize_first,
                  source=folder.name, colour_sha256=probe.digest(library), vio_sha256=probe.digest(binary))
    try:
        with ExitStack() as stack:
            call = stack.enter_context(probe.probe_session(SimpleNamespace(out=out,threads=2),command,docker_name=name))
            colour = stack.enter_context(chroma_probe(library))
            result.update(run_shared(source, settings, vio=process, tracking=recognize,
                                     vio_size=(640,480) if resize_first else None))
    except Exception as exc:
        result["error"] = repr(exc)
        raise
    finally:
        with (out/"combined.jsonl").open("x") as file:
            for r in vio:
                track = tracking.get(r["seq"])
                if track is not None and r["ingress"] != track["ingress"]:
                    raise RuntimeError("split exposures")
                file.write(json.dumps(dict(localization=r,tracking=track),allow_nan=False)+"\n")
        result.update(vio_frames=len(vio),tracking_frames=len(tracking),source_missed=source.missed)
        (out/"transport.json").write_text(json.dumps(result,allow_nan=False,indent=2)+"\n")
    reference = [r["native"] for r in src.record]
    combined = [{**v,**tracking.get(v["seq"],{})} for v in vio]
    stats = {k:measure_elapsed(combined,k) for k in ("green_ms","board_ms","dock_ms","vio_ms","ready_ms","tracking_ms")}
    stats.update(vio=len(vio), tracked=len(tracking), source_missed=source.missed,
                 changed_states=sum(v["state"]!=r["state"] for v,r in zip(vio, reference, strict=True)),
                 status=Counter(v["accepted"] for v in vio),
                 v50=sum(r["ready_ms"]>50 for r in vio), t50=sum(r["tracking_ms"]>50 for r in tracking.values()),
                 board=Counter(r["board"]["status"] for r in tracking.values()),
                 complete_photos=sum(r["board"]["status"]=="pose" for r in reference),
                 both_pose=sum(r["board"]["status"]==reference[i]["board"]["status"]=="pose"
                               for i,r in tracking.items()),
                 tag_decodes=sum(bool(r["ids"]) for r in tracking.values()))
    (out/"summary.json").write_text(json.dumps(stats,indent=2,allow_nan=False)+"\n")
    print(out.name, {k:stats[k] for k in ("vio","tracked","changed_states","v50","t50","board","source_missed")})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("folder","binary","library","out"):
        p.add_argument(key,type=Path)
    p.add_argument("--method",choices=("aligned","margin"),default="aligned")
    p.add_argument("--tag",choices=("departure","none"),default="departure")
    p.add_argument("--resize-first", action="store_true")
    run(**vars(p.parse_args()))
