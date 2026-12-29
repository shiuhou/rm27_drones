"""Compare the original centre crop, full field and a resized image on the same exposure."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from time import perf_counter_ns

import cv2
import numpy as np

from .evaluate import distribution, lines
from .green import frames, synthetic_stamp
from .native import probe
from rm27_tracking.detectors.chroma_probe import chroma_probe


def match(actual, recorded):
    kind, pos = actual
    ref = recorded["xy"]
    if (kind != recorded["kind"] or (pos is None) != (ref is None) or
            pos is not None and not np.allclose(pos, ref, rtol=0., atol=.001)):
        raise ValueError("in-process detection differs from RGB pipe")


def compatibility(archive, lib):
    # Use only the locked synthetic corpus. This includes negatives and crossed tracks.
    source = [r for r in lines(archive/"trace.jsonl") if r["mode"] == "chroma"]
    epoch = -1
    with chroma_probe(lib) as read:
        for i, r in enumerate(source):
            if r["seq"] == 0:
                epoch += 1
                stream = frames(r["case"], r["seed"])
            frame, truth = next(stream)
            if r["target"] != (None if truth is None else list(truth)):
                raise ValueError("synthetic labels differ")
            stamp = synthetic_stamp(epoch, r["seq"], 10**9+50_000_000*r["seq"])
            match(read(stamp, frame), r)
    if epoch != 71 or len(source) != 3456:
        raise ValueError("incomplete corpus")
    return len(source)


def views(source):
    # Pressure tests on archived synthetic inputs. Shifted frames do not
    # represent new physical positions. A twin duplicates the same spot.
    yield "unmodified", source
    for key, offset in (("left", -540), ("right", 540)):
        yield key, np.roll(source, offset, axis=1)
    twin = np.zeros_like(source)
    for left in (64, 1216):
        twin[:, left:left+640] = source[:, 640:1280]
    yield "twin", twin


def measure_full_sensor(read, stamp, frame, mode):
    """Return a confirmed point in the original 1920×1080 sensor coordinates."""
    if frame.shape != (1080, 1920, 3):
        raise ValueError("expected 1080p BGR")
    begin = perf_counter_ns()
    if mode == "crop":
        feed = frame[300:780, 640:1280]
    elif mode == "scaled":
        feed = cv2.resize(frame, (640, 480), interpolation=cv2.INTER_AREA)
    elif mode == "full":
        feed = frame
    else:
        raise ValueError("unrecognized sensor view")
    status, xy = read(stamp, feed)
    us = (perf_counter_ns()-begin)*.001
    if xy is not None and mode != "full":
        xy = ((np.array(xy)+[640, 300]) if mode == "crop" else
              ((np.array(xy)+.5)*[3., 2.25]-.5)).tolist()
    return status, xy, us


def summarize(records):
    output = {}
    for kind in ("unmodified", "left", "right", "twin"):
        for mode in ("crop", "scaled", "full"):
            group = [r for r in records if r["kind"] == kind and r["mode"] == mode]
            output[kind+"_"+mode] = dict(n=len(group), direct=sum(r["xy"] is not None for r in group),
                                               us=distribution(r["wall_us"] for r in group),
                                               offset_error_px=distribution(r["delta"] for r in group))
    return output


def evaluate(library, inputs, out, frozen=None):
    cv2.setNumThreads(1)
    out.mkdir()
    registration = json.loads((inputs/"registration.json").read_text())
    if registration.get("profile") != "AR0234_NOMINAL_H92" or not registration.get("lamp_crop"):
        raise ValueError("use the AR0234 field archive")
    record = list(lines(inputs/"observations.jsonl"))[:110]
    if len(record) != 110:
        raise ValueError("no full departure")
    receipt = dict(library=probe.digest(library), source=inputs.name, mode="OFFLINE_NOT_HARDWARE")
    if frozen:
        receipt["corpus_matched"] = compatibility(frozen, library)
    data = []
    with ExitStack() as stack:
        readers = {(k, m):stack.enter_context(chroma_probe(library))
                   for k in ("unmodified", "left", "right", "twin") for m in ("crop", "scaled", "full")}
        log = stack.enter_context((out/"observations.jsonl").open("x"))
        for i, raw in enumerate(record):
            row = raw["native"]
            if row["seq"] != i or row["optical_frame"] != i*10 or row["green"]["window"] != [640,300,640,480]:
                raise ValueError("not the registered crop")
            stamp = synthetic_stamp(0, i, row["ts"])
            image = cv2.imread(str(inputs/f"camera/front_{i*10:05d}.png"))
            if image.shape != (1080,1920,3):
                raise ValueError("expected 1080p")
            ref = None
            for kind, frame in views(image):
                frame.flags.writeable = False
                for mode in ("crop","scaled","full"):
                    status, xy, us = measure_full_sensor(readers[kind, mode], stamp, frame, mode)
                    if mode == "crop" and kind == "unmodified":
                        match((status, np.subtract(xy, [640, 300]) if xy is not None else None), row["green"])
                        if xy is not None:
                            ref = np.array(xy)
                    residual = None
                    if ref is not None and xy is not None and kind != "twin":
                        offset = {"left":-540, "right":540, "unmodified":0}[kind]
                        residual = float(np.linalg.norm(xy-ref-[offset,0]))
                    result = dict(i=i, kind=kind, mode=mode, xy=xy, status=status, wall_us=us, delta=residual)
                    data.append(result)
                    log.write(json.dumps(result,allow_nan=False)+"\n")
    receipt.update(crop_matched=len(record), overview=summarize(data))
    (out/"summary.json").write_text(json.dumps(receipt, indent=2, allow_nan=False)+"\n")
    for k, stats in receipt["overview"].items():
        print(k, stats["direct"], stats["offset_error_px"]["n"], stats["offset_error_px"]["maximum"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("library","inputs","out"):
        p.add_argument(key,type=Path)
    p.add_argument("--frozen",type=Path)
    evaluate(**vars(p.parse_args()))
