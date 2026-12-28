"""Run three independent algorithms on each generated input, never the scoring reference."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import time
from types import SimpleNamespace

import cv2
import numpy as np

from rm27.perception.planar_target import Camera, FixedGraphic
from .green import green_session, measure, synthetic_stamp
from .native import ARCHIVE, docker, probe
from .scene import graphic, SIDE


class Inputs:
    def __init__(self, directory):
        self.directory = directory
        self.hashes = json.loads((directory/"sha256.json").read_text())
        for name in ("front.bgr", "down.gray", "timeseries.npz", "rig.json"):
            if probe.digest(directory/name) != self.hashes[name]:
                raise ValueError(f"source changed {name}")
        self.rig = json.loads((directory/"rig.json").read_text())
        self.camera = Camera(**self.rig["camera"])
        self.fps = self.rig["fps"]
        with np.load(directory/"timeseries.npz", allow_pickle=False) as data:
            self.t, self.imu_t, self.imu, self.flow_t, self.ranges = (
                data[k] for k in ("camera_t", "imu_t", "imu", "flow_t", "ranges"))
        if (self.fps not in (20, 30) or len(self.t) != self.fps*10 or self.rig["clock"] != "synthetic_ns"
                or self.rig["epoch"] != 0 or not np.isfinite(self.imu).all()
                or self.imu.shape != (len(self.imu_t), 6) or not np.isfinite(self.ranges).all()
                or len(self.ranges) != len(self.flow_t) or np.any(np.diff(self.flow_t) != 25_000_000)
                or not np.array_equal(self.t, probe.ORIGIN_NS+np.rint(np.arange(len(self.t))*1e9/self.fps))
                or np.any(np.diff(self.imu_t) != probe.STEP_NS) or self.imu_t[0] >= self.t[0]
                or self.imu_t[-1] <= self.t[-1]):
            raise ValueError("bad fixture clock, sequence or sensor values")
        self.front = np.memmap(directory/"front.bgr", np.uint8, mode="r").reshape(-1, 480, 640, 3)
        self.floor = np.memmap(directory/"down.gray", np.uint8, mode="r").reshape(-1, 120, 160)
        if len(self.t) != len(self.front) or len(self.flow_t) != len(self.floor):
            raise ValueError("missing frame")

    def packet(self, index, consumed=None):
        stamp = self.t[index]
        start = 0 if not index else np.searchsorted(self.imu_t, self.t[index-1], side="right")+1
        if consumed is not None:
            start = consumed
        end = np.searchsorted(self.imu_t, stamp, side="right")+1
        if not 2 <= end-start <= 128:
            raise ValueError("IMU packet outside native bounds")
        header = bytearray(struct.pack("<qI", stamp, end-start))
        for j in range(start, end):
            header.extend(struct.pack("<q6d", self.imu_t[j], *self.imu[j]))
        return header, int(end)


def profile(src, out, *, imu_offset_ms=0., focal_error=0., features=200, clones=11, landmarks=50):
    """Create a private calibration file. No estimator defaults are edited."""
    camera = src.camera
    # The pinned OpenVINS radtan path consumes only four coefficients.
    if len(camera.radtan) != 4:
        raise ValueError("rectify the five-coefficient input before creating the OpenVINS profile")
    if (camera.width, camera.height) != (640, 480):
        raise ValueError("the headless probe expects 640x480 pixels and matching intrinsics")
    dst = out/"profile"
    shutil.copytree(ARCHIVE/"pack/profile", dst)
    path = dst/"kalibr_imucam_chain.yaml"
    T = np.eye(4)
    T[:3, :3] = src.rig["R_ic"]
    T[:3, 3] = src.rig["p_ic"]
    matrix = "".join(f"    - {json.dumps(row)}\n" for row in T.tolist())
    values = [camera.fx*(1+focal_error), camera.fy*(1+focal_error), camera.cx, camera.cy]
    text = path.read_text()
    if (text.count("  resolution: [640, 480]\n") != 1 or
            text.count("  distortion_model: radtan\n") != 1):
        raise ValueError("unexpected camera profile")
    text = re.sub(r"(?<=T_imu_cam:\n)(    - .*\n){4}", matrix, text)
    for key, value in (("intrinsics", values), ("distortion_coeffs", list(camera.radtan)),
                       ("timeshift_cam_imu", imu_offset_ms*.001)):
        text, n = re.subn("^  "+key+": .*", "  "+key+": "+json.dumps(value), text, flags=re.M)
        if n != 1:
            raise ValueError(f"expected one camera field {key}")
    path.write_text(text)
    cfg = dst/"estimator_config.yaml"
    text = cfg.read_text()
    if text.count("num_pts: 200 ") != 1 or "max_cameras: 1" not in text:
        raise ValueError("unexpected T7.1 estimator profile")
    for field, original, value in (("num_pts", 200, features), ("max_clones", 11, clones),
                                   ("max_slam", 50, landmarks)):
        key = f"{field}: {original} "
        if text.count(key) != 1 or not 0 < value <= original:
            raise ValueError("unknown fixture configuration")
        text = text.replace(key, f"{field}: {value} ")
    cfg.write_text(text)


def health(gray):
    """Coarse image quality, independent of the native feature update count."""
    reduced = cv2.resize(gray, (160, 120), interpolation=cv2.INTER_AREA)
    spread = float(np.std(reduced))
    edges = cv2.Sobel(reduced, cv2.CV_16S, 1, 0)
    blocks = np.abs(edges).reshape(6, 20, 8, 20).mean(axis=(1, 3))
    coverage = float(np.mean(blocks > 6))
    return dict(contrast=spread, texture_fraction=coverage,
                image_usable=bool(spread >= 6 and coverage >= .25))


def encode(observation):
    return {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in asdict(observation).items()}


def posteriors(path, times):
    """Decode only the native IMU state and marginal diagonal. Validate the whole record."""
    with path.open("rb") as f:
        for stamp in times:
            t, clones, points, n = struct.unpack("<qIII", f.read(20))
            if t != stamp or clones > 12 or points > 50 or n != 15+6*clones+3*points:
                raise ValueError("posterior identity mismatch")
            ident, *state = struct.unpack("<i16d", f.read(132))
            f.seek(68*clones+36*points, 1)
            cov = np.frombuffer(f.read(8*n*n), dtype="<f8").reshape(n, n)
            if (ident != 0 or not np.isfinite(state).all() or not np.isfinite(cov).all()
                    or (cov.diagonal() < 0).any() or abs(np.linalg.norm(state[:4])-1) > 1e-6):
                raise ValueError("bad native posterior")
            yield dict(q_wxyz=[state[3], *state[:3]], p=state[4:7], v=state[7:10],
                       bg=state[10:13], ba=state[13:16], sigma=np.sqrt(cov.diagonal()[:15]).tolist())
        if f.read(1):
            raise ValueError("unexpected posterior suffix")


def snapshot(stamp, index, total, reply):
    fields = reply.split()
    if len(fields) != 45:
        raise ValueError("snapshot dimensions")
    row = probe.parse_reply(stamp, index, total, b" ".join(fields[:11]))
    newest, current, accepted = map(int, fields[11:14])
    state = list(map(float, fields[14:30]))
    variance = np.asarray(fields[30:], dtype=float)
    if (not np.isfinite(state).all() or not np.isfinite(variance).all() or (variance < 0).any()
            or abs(np.linalg.norm(state[:4])-1) > 1e-6 or newest > stamp.timestamp_ns
            or not 0 <= current <= accepted or bool(current) != (newest == stamp.timestamp_ns)
            or bool(accepted) != (newest >= 0)
            or bool(accepted) != bool(row["msckf"] or row["slam"])):
        raise ValueError("inconsistent native support or posterior")
    row.update(newest_feature_ns=newest, current_features=current, accepted_features=accepted)
    row["state"] = (dict(q_wxyz=[state[3], *state[:3]], p=state[4:7], v=state[7:10],
                         bg=state[10:13], ba=state[13:16], sigma=np.sqrt(variance).tolist())
                    if row["initialized"] and row["matches"] else None)
    return row


class NativeStream:
    """One contiguous epoch. Excluded camera exposures do not discard inertial samples."""

    def __init__(self, src, call, *, live=True, skip_bad=False):
        self.src, self.call = src, call
        self.live, self.skip_bad = live, skip_bad
        self.consumed = self.next_seq = 0
        self.digest = hashlib.sha256()

    def process(self, stamp, gray):
        i = self.next_seq
        if (stamp.sequence != i or stamp.timestamp_ns != self.src.t[i]
                or gray.dtype != np.uint8 or gray.shape != (480, 640) or not gray.flags.c_contiguous):
            raise ValueError("non-contiguous camera stream")
        header, total = self.src.packet(i)
        self.digest.update(header)
        self.digest.update(gray)
        quality = health(gray)
        if self.skip_bad and not quality["image_usable"]:
            row = dict(seq=i, ts=stamp.timestamp_ns, imu=total, initialized=None, matches=0, finite=0,
                       msckf=0, slam=0, current_features=0, newest_feature_ns=-1,
                       accepted_features=0, state=None, skipped=True, native_us=None, age_us=None)
        else:
            packet, count = self.src.packet(i, self.consumed) if self.skip_bad else (header, total)
            reply = self.call((memoryview(packet), memoryview(gray).cast("B")))
            row = (snapshot if self.live else probe.parse_reply)(stamp, i, count, reply)
            self.consumed = count
        self.next_seq += 1
        row.update(quality)
        row["updated"] = probe.has_update(row)
        row["native_consumed"] = self.consumed
        row["imu_end_ns"] = int(self.src.imu_t[total-1])
        return row


def replay(inputs, out, binary, rgb, imu_offset_ms, focal_error, features, board_method, vio_only, live,
           clones, landmarks, skip_bad):
    cv2.setNumThreads(1)
    src = Inputs(inputs)
    out.mkdir()
    if skip_bad and not live:
        raise ValueError("skip_bad requires snapshot probe")
    profile(src, out, imu_offset_ms=imu_offset_ms, focal_error=focal_error, features=features,
            clones=clones, landmarks=landmarks)
    args = SimpleNamespace(out=out, threads=2)
    detector = FixedGraphic(graphic(), src.rig.get("graphic_side_m", SIDE), method=board_method)
    flags = ["--snapshots"] if live else ["--posterior", "/out/posterior.bin"]
    name, cmd = docker(binary, out, *flags)
    rows = []
    with ExitStack() as stack:
        call = stack.enter_context(probe.probe_session(args, cmd, docker_name=name))
        leds = {} if vio_only else {k: stack.enter_context(green_session(rgb, k)) for k in ("led", "chroma")}
        stream = NativeStream(src, call, live=live, skip_bad=skip_bad)
        for i, bgr in enumerate(src.front):
            t = int(src.t[i])
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            stamp = synthetic_stamp(0, i, t)
            row = stream.process(stamp, gray)
            if not vio_only:
                start = time.perf_counter_ns()
                obs = detector.detect(gray, src.camera)
                row["board_us"] = (time.perf_counter_ns()-start)//1000
                row["board"] = encode(obs)
                row["green"] = {k: measure(fn, stamp, bgr) for k, fn in leds.items()}
            rows.append(row)
    states = (r["state"] for r in rows) if live else posteriors(out/"posterior.bin", src.t)
    with (out/"observations.jsonl").open("x") as log:
        for r, state in zip(rows, states, strict=True):
            r["state"] = state if r["initialized"] and r["matches"] else None
            log.write(json.dumps(r, allow_nan=False)+"\n")
    summary = dict(observation_sha256=probe.digest(out/"observations.jsonl"),
                   features=features, clones=clones, landmarks=landmarks, skip_bad=skip_bad,
                   imu_offset_ms=imu_offset_ms, focal_error=focal_error, consumed_imu=stream.consumed,
                   algorithm=board_method if not vio_only else None, probe=probe.digest(binary),
                   detector=None if vio_only else probe.digest(rgb), sources=src.hashes, image=probe.IMAGE,
                   sensor_sha256=stream.digest.hexdigest(), posterior=None if live else probe.digest(out/"posterior.bin"),
                   frames=len(rows), initialized=next((r["seq"] for r in rows if r["initialized"]), None),
                   updates=sum(r["updated"] for r in rows[4*src.fps:]), window=6*src.fps,
                   graphic=sum(r.get("board", {}).get("position") is not None for r in rows))
    (out/"receipt.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(out.name, {k: summary[k] for k in ("initialized", "updates", "window", "graphic")}, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "out", "binary", "rgb"):
        p.add_argument(name, type=Path)
    p.add_argument("--imu-offset-ms", type=float, default=0.)
    p.add_argument("--focal-error", type=float, default=0.)
    p.add_argument("--features", type=int, default=200)
    p.add_argument("--clones", type=int, default=11)
    p.add_argument("--landmarks", type=int, default=50)
    p.add_argument("--skip-bad", action="store_true")
    p.add_argument("--board-method", choices=("quad", "features", "aligned", "margin"), default="aligned")
    p.add_argument("--vio-only", action="store_true")
    p.add_argument("--live", action="store_true", help="native snapshots over synthetic pipe")
    replay(**vars(p.parse_args()))
