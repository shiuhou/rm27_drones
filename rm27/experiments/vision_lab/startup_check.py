"""OpenVINS stationary-update check on closed synthetic AR0234 records only.

The reference trajectory is not an input. Use field_health for evaluation after
the estimator process has exited. The detector and motion controller are absent.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import cv2
import numpy as np

from .field_health import run as health_report
from .field_stream import FieldInputs
from .flight_observer import stationary_profile
from .flight_sensors import write
from .green import synthetic_stamp
from .native import docker, loader, probe
from .replay import health, snapshot
from .scene import ORIGIN

MODES = ("original", "inertial")
VIEWS = ("nominal", "gray_first", "dim", "bright", "soft", "noise", "step", "pause", "nv12", "yuyv")


def format_roundtrip(bgr, fourcc):
    """Synthetic linear BT.601 limited-range payload through the real decoder.

    OpenCV determines chroma siting in this experiment. This is not a claim
    about the camera output format, ISP, colour response or a monochrome sensor.
    """
    from rm27_tracking.formats import decode_buffer, validate_colorimetry
    validate_colorimetry(dict(fourcc=fourcc, colorspace=1, ycbcr_enc=1, quantization=2))
    h, w = bgr.shape[:2]
    if fourcc == "NV12":
        planar = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV_I420)
        uv = planar[h:].reshape(2, -1)
        payload = np.empty_like(planar)
        payload[:h] = planar[:h]
        payload[h:].reshape(-1, 2)[:] = uv.T
    elif fourcc == "YUYV":
        payload = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV_YUY2)
    elif fourcc == "GREY":
        payload = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    elif fourcc == "BGR3":
        payload = np.ascontiguousarray(bgr)
    else:
        raise ValueError("unknown synthetic transport")
    return decode_buffer(memoryview(payload).cast("B"), w, h, fourcc)


def render(image, view, i):
    size = (640, 480)
    if view == "gray_first":
        return cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), size, interpolation=cv2.INTER_AREA)
    if view in ("nv12", "yuyv"):
        image = format_roundtrip(image, view.upper())
    elif view == "dim":
        image = cv2.convertScaleAbs(image, alpha=.72)
    elif view == "bright":
        image = cv2.convertScaleAbs(image, alpha=1.20)
    elif view == "soft":
        image = cv2.GaussianBlur(image, (5, 5), 1.2)
    elif view == "noise":
        rng = np.random.default_rng(230179+i)
        image = cv2.add(image, rng.integers(-3, 4, image.shape, np.int16), dtype=cv2.CV_8U)
    elif view == "step":
        image = cv2.convertScaleAbs(image, alpha=.82 if i < 49 else 1.12)
    elif view == "pause" and 92 <= i < 98:
        return np.zeros((480, 640), np.uint8)
    elif view not in VIEWS:
        raise ValueError("unknown view")
    return cv2.cvtColor(cv2.resize(image, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)


def run(folder, original, binary, out, view, policy, arm=False):
    cv2.setNumThreads(1)
    src = FieldInputs(folder, original)
    out.mkdir()
    shutil.copytree(folder/"profile", out/"profile")
    profile = out/"profile/estimator_config.yaml"
    profile.write_text(stationary_profile(profile.read_text(), policy))
    report = out/"startup.csv"
    name, command = (None, loader()+[str(binary), str(profile), "--startup-snapshots", str(report)]) if arm else (
        docker(binary, out, "--startup-snapshots", "/out/startup.csv"))
    digest = hashlib.sha256()
    consumed = 0
    emitted, states = [], []
    trace = out/"observations.jsonl"
    with probe.probe_session(SimpleNamespace(out=out, threads=2), command, docker_name=name) as call, \
            trace.open("x") as stream:
        for i, t in enumerate(src.t):
            gray = render(src.front[i], view, i)
            digest.update(gray)
            quality = health(gray)
            packet, total = src.packet(i, consumed)
            if quality["contrast"] < 6:
                row = dict(seq=i, ts=int(t), imu=total, skipped=True, updated=False, state=None)
            else:
                reply = call((memoryview(packet), memoryview(gray).cast("B")))
                row = snapshot(synthetic_stamp(0, i, int(t)), i, total, reply)
                row["updated"] = probe.has_update(row)
                consumed = total
                emitted.append(t)
            row.update(quality, imu_end_ns=int(src.imu_t[total-1]))
            states.append(row["state"])
            write(stream, dict(localization=row))
    with report.open() as f:
        log = list(csv.DictReader(f))
    if [int(r["stamp_ns"]) for r in log] != emitted:
        raise ValueError("missing startup diagnostic rows")
    stationary = [(int(r["stamp_ns"])-ORIGIN)*1e-9 for r in log if int(r["stationary"])]
    if not arm and view == "nominal" and policy == "original":
        if any(s != r["native"]["state"] for s, r in zip(states, src.record, strict=True)):
            raise RuntimeError("new probe changed the nominal trajectory")
    result = dict(mode="offline", view=view, policy=policy, arm_qemu=arm, mono_sha256=digest.hexdigest(),
                  native_sha256=probe.digest(binary), profile_sha256=probe.digest(profile),
                  gyro_accel_sha256=probe.digest(folder/"sensor_packets.jsonl"),
                  frames=len(states), fed=len(log), stationary=stationary,
                  first_state_s=next((i/20 for i, s in enumerate(states) if s is not None), None))
    (out/"receipt.json").write_text(json.dumps(result, allow_nan=False, indent=2)+"\n")
    health_report(folder, trace, out/"diagnostic", check=not arm and policy == "original" and view == "nominal")
    print(out.name, "last stationary", stationary[-1:] or "none")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("folder", "original", "binary", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--policy", choices=MODES, required=True)
    parser.add_argument("--view", choices=VIEWS, required=True)
    parser.add_argument("--arm", action="store_true")
    run(**vars(parser.parse_args()))
