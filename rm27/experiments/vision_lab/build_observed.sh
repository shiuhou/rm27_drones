#!/usr/bin/env bash
# Compile the streaming combined probe with accepted track timestamps. No upstream edits.
set -euo pipefail
root=$(cd "$(dirname "$0")/../../.." && pwd)
T="$root/components/rm27_tracking_rk3576"
D="$T/artifacts/t7_rk3576_01"
N="$T/artifacts/t7_vio_latency_01"
W="$T/artifacts/t6_vio_cpu_01"
UP="$root/components/rm27_non_rl/.agents/runs/m19_vision_replay_01/openvins-prepared"
OV="$root/components/rm27_vio/tools/openvins/headless"
src="$T/detector/tools/video_replay/openvins_probe"
out=$(realpath -m "${1:?provide new observation build directory}")
python3 -B "$src/observed.py" "$UP" "$out"
docker run --rm --pull=never --network none --cpuset-cpus 12,13 --memory=5g --read-only --tmpfs /tmp:size=256m \
    --user "$(id -u):$(id -g)" -v "$W/build:/build:ro" -v "$N/host:/objects:ro" \
    -v "$src:/probe:ro" -v "$UP:/upstream:ro" -v "$OV:/wrapper:ro" -v "$out:/out" -w /out \
    sha256:643499e1381c9d799ccfdbf78d57d735be6309733b453b1cfa27ff116df3af14 sh -ec '
flags=$(sed -n "s/^CXX_.* = //p" /build/CMakeFiles/openvins_estimator.dir/flags.make |xargs)
libs=$(sed "s|.*libopenvins_estimator.a |/build/libopenvins_estimator.a |" /build/CMakeFiles/vio_probe.dir/link.txt)
c++ $flags -iquote/probe -iquote/upstream/ov_msckf/src/update -DRM27_VISUAL_SUPPORT -c /probe/probe.cpp UpdaterMSCKF.cpp UpdaterSLAM.cpp
c++ -o observed probe.o /objects/manager.o /objects/rows.o UpdaterMSCKF.o UpdaterSLAM.o $libs'
(
    source "$D/env.sh"
    python3 - "$N/final-build" "$D/build/vio" "$out" "$src" <<'PY'
from pathlib import Path
import json, shlex, subprocess, sys
objects, base, out, src = map(Path, sys.argv[1:])
jobs = json.loads((base/"compile_commands.json").read_text())
for name in ("probe", "UpdaterMSCKF", "UpdaterSLAM"):
    job, = [j for j in jobs if Path(j["file"]).name == name+".cpp"]
    source = Path(job["file"])
    cmd = shlex.split(job["command"])
    cmd[cmd.index(str(source))] = str((src if name == "probe" else out)/source.name)
    cmd[cmd.index(job["output"])] = str(out/(name+".o"))
    subprocess.run(cmd+["-iquote", str(src), "-iquote", str(source.parent), "-std=c++17", "-DRM27_VISUAL_SUPPORT"],
                   cwd=base, check=True)
args = shlex.split((base/"CMakeFiles/vio_probe.dir/link.txt").read_text())
i = args.index("-o")
assert args[i-1].endswith("/probe.cpp.o") and args[i+1] == "vio_probe"
args[i-1:i+2] = [str(out/"probe.o"), str(objects/"VioManager.cpp.o"), str(objects/"UpdaterHelper.cpp.o"),
                 str(out/"UpdaterMSCKF.o"), str(out/"UpdaterSLAM.o"), "-o", str(out/"arm-observed")]
subprocess.run(args, check=True, cwd=base)
PY
)
sha256sum "$out"/{observed,arm-observed}
