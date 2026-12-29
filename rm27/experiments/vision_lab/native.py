"""T7.1 frozen x86 and ARM64 functional replay. Never opens a device."""
import argparse
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import uuid

import cv2
from components.rm27_tracking_rk3576.detector.tools.video_replay import benchmark_rk3576 as t7
from .green import TRACKING, TOOLS

probe = t7.t6
ARCHIVE = TRACKING / "artifacts/t7_vio_latency_01"


def docker(binary: Path, out: Path, *extra):
    name = "vision-lab-" + uuid.uuid4().hex[:10]
    cmd = ["docker", "run", "--rm", "--pull=never", "--network", "none", "--cpuset-cpus", "12,13",
           "--name", name, "-i", "--read-only", "--memory=3g", "--user", f"{os.getuid()}:{os.getgid()}",
           "-e", "OPENBLAS_NUM_THREADS=1", "-e", "OMP_NUM_THREADS=1", "-v", f"{binary.resolve()}:/probe:ro",
           "-v", f"{out.resolve()}:/out", probe.IMAGE, "/probe", "/out/profile/estimator_config.yaml", *extra]
    return name, cmd


def loader():
    libs = ARCHIVE/"pack/lib"
    return [str(TRACKING/"artifacts/s35-arm64-final/qemu-aarch64-static"),
            str(libs/"ld-linux-aarch64.so.1"), "--library-path", str(libs)]


def check(out, binaries, rgb, fps, arm, timing, observed):
    out.mkdir()
    shutil.copytree(ARCHIVE/"pack/profile", out/"profile")
    binary = binaries/"arm-combined" if arm else binaries/"combined"
    if observed:
        binary = observed/("arm-observed" if arm else "observed")
    if timing:
        if arm:
            raise ValueError("no timing in emulation")
        if timing != "combined":
            binary = ARCHIVE/"host-final"/timing
    cfg = str(TOOLS/"simulation_green.conf")
    if arm:
        rgb = binaries/"arm-rgb/dart_rgb_stream"
        cmd = loader()+[str(binary), str(out/"profile/estimator_config.yaml"),
                        "--posterior", str(out/"posterior.bin")]
    else:
        flag = ["--stages", "/out/stages.csv"] if timing else ["--posterior", "/out/posterior.bin"]
        name, cmd = docker(binary, out, *flag)
    color = (loader() if arm else [])+[str(rgb), "--config", cfg, "--pixel-led"]
    src = t7.Frozen(fps, ARCHIVE/"pack/inputs")
    args = SimpleNamespace(threads=2, out=out, fps=fps, emulator=arm, every=1, mode="both",
                           probe=binary, binary=rgb, diagnostics=True)
    if timing:
        ctx = probe.probe_session(args, cmd, docker_name=name)
        result = probe.run_trial(args, src, color, ctx, probe.IMAGE, packet=src.packet)
        result.update(stages_sha256=t7.checked_stages(out, fps), scope="HOST_ONLY")
    else:
        result = t7.preflight(args, src, cmd, color)
        result["posterior_sha256"] = t7.posterior_hashes(out, fps)
        reference = (ARCHIVE/f"final-arm/original-{fps}" if arm
                     else ARCHIVE/f"host-original-{fps}-audit")
        for filename in ("posterior.bin", "checks.jsonl"):
            sha = probe.digest(out/filename)
            if sha != probe.digest(reference/filename):
                raise ValueError(f"posterior or per-frame mismatch {filename}")
            result[filename] = sha
    if result["sensor_sha256"] != t7.STREAMS[fps] or result["accepted_window"] != fps*6:
        raise ValueError("frozen source/update mismatch")
    result.update(probe_sha256=probe.digest(binary), rgb_sha256=probe.digest(rgb))
    (out/"receipt.json").write_text(json.dumps(result, indent=2)+"\n")
    print(out.name, result["scope"], result["accepted_window"], flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("binaries", type=Path)
    ap.add_argument("rgb", type=Path)
    ap.add_argument("fps", type=int, choices=(20, 30))
    trial = ap.add_mutually_exclusive_group()
    ap.add_argument("--observed", type=Path)
    trial.add_argument("--arm", action="store_true")
    trial.add_argument("--timing", choices=("headless", "rows", "parallel", "combined"))
    cv2.setNumThreads(1)
    check(**vars(ap.parse_args()))
