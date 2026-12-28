#!/usr/bin/env bash
# Re-link previously checked T7.1 translation units without touching its package.
set -euo pipefail
T=$(cd "$(dirname "$0")/../../../components/rm27_tracking_rk3576" && pwd)
N="$T/artifacts/t7_vio_latency_01"
D="$T/artifacts/t7_rk3576_01"
W="$T/artifacts/t6_vio_cpu_01"
out=$(realpath -m "${1:?provide a new output directory}")
mkdir "$out"
docker run --rm --pull=never --network none --cpuset-cpus 12,13 --memory=3g --read-only --tmpfs /tmp:size=64m \
    --user "$(id -u):$(id -g)" -v "$W/build:/build:ro" -v "$N/host:/objects:ro" \
    -v "$out:/out" -w /objects sha256:643499e1381c9d799ccfdbf78d57d735be6309733b453b1cfa27ff116df3af14 sh -ec '
libs=$(sed "s|.*libopenvins_estimator.a |/build/libopenvins_estimator.a |" /build/CMakeFiles/vio_probe.dir/link.txt)
c++ -o /out/combined final.o manager.o rows.o parallel.o $libs'
(
    source "$D/env.sh"
    python3 - "$N/final-build" "$D/build/vio" "$out" <<'PY'
from pathlib import Path
import shlex, subprocess, sys
objects, base, out = map(Path, sys.argv[1:])
args = shlex.split((base/"CMakeFiles/vio_probe.dir/link.txt").read_text())
i = args.index("-o")
assert args[i-1].endswith("/probe.cpp.o") and args[i+1] == "vio_probe"
args[i-1:i+2] = [str(objects/(name+".cpp.o")) for name in
               ("probe", "VioManager", "UpdaterHelper", "UpdaterMSCKF")] + ["-o", str(out/"arm-combined")]
subprocess.run(args, check=True, cwd=base)
PY
    cmake -S "$T/detector/tools/video_replay" -B "$out/arm-rgb" \
        -DCMAKE_TOOLCHAIN_FILE="$D/build/toolchain.cmake" -DCMAKE_BUILD_TYPE=Release \
        '-DCMAKE_CXX_FLAGS_RELEASE=-O2 -DNDEBUG'
    cmake --build "$out/arm-rgb" --target dart_rgb_stream -j2
)
sha256sum "$out"/{combined,arm-combined,arm-rgb/dart_rgb_stream}
