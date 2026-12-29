#!/usr/bin/env bash
# Workstation-only build from a verified --lab export. No vehicle or sensor I/O.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd -P)
deps=$(realpath -e "${1:?usage: rebuild.sh WHEELHOUSE NEW_OUTPUT}")
out=$(realpath -m "${2:?new output directory required}")
[[ "$out" != "$root" && "$out" != "$root/"* ]] || { echo "Use an output outside the source export" >&2; exit 2; }
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV
export PIP_CONFIG_FILE=/dev/null PIP_NO_INDEX=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python3 -IB "$root/deploy/prepare_vision_review.py" --verify "$root"
python3 -I - "$root" <<'PY'
import json, pathlib, platform, sys
if (sys.version_info[:2], sys.platform, platform.machine()) != ((3, 12), "linux", "x86_64"):
    sys.exit("Requires CPython 3.12 on Linux x86_64")
if json.loads((pathlib.Path(sys.argv[1]) / "SOURCE_MANIFEST.json").read_text()).get("profile") != "workstation":
    sys.exit("Requires an export made with --lab")
PY
mkdir "$out"
cd "$out"
mkdir work lab dist
cp -a "$root/." work/
python3 -I -m venv env
py=$out/env/bin/python
export PATH="$out/env/bin:$PATH"
"$py" -I -m pip install --no-index --find-links "$deps" --require-hashes -r work/deploy/vision_lab/linux-cp312.lock
# VIO owns a namespace package called rm27. Test its source before installing
# the parent's regular rm27 package, which would shadow this namespace.
(
    cd work/components/rm27_vio
    "$py" -B -m pytest -p no:cacheprovider -q tests/test_openvins_recording.py \
        tests/test_openvins_recording_replay.py tests/test_sensor_inputs.py \
        tests/test_openvins_runtime.py tests/test_openvins_projection.py tests/test_openvins_faults.py
)
# Stage the two source-only dependencies without installing VIO's top-level rm27.
track=components/rm27_tracking_rk3576
tools=$track/detector/tools/video_replay
vio=components/rm27_vio/rm27/perception/vision/localization
mkdir -p lab/rm27/experiments "lab/$tools" "lab/$vio/experiments"
cp work/deploy/vision_lab/wheel.toml lab/pyproject.toml
cp -r work/rm27/experiments/vision_lab lab/rm27/experiments/
cp "work/$tools"/{benchmark_rk3576,benchmark_openvins,benchmark_shared,compare_recording}.py \
   "work/$tools/simulation_green.conf" "lab/$tools/"
cp "work/$vio"/{__init__,manifest,schema,state_output}.py "lab/$vio/"
cp "work/$vio"/experiments/{__init__,common,trajectory}.py "lab/$vio/experiments/"
export SOURCE_DATE_EPOCH=1704067200
"$py" -I -m pip wheel --no-deps --no-index --no-build-isolation -w dist \
    ./work "./work/$track" ./work/components/rm27_sim ./work/components/rm27_sim/packages/physics \
    ./work/components/rm27_non_rl ./lab
"$py" -I -m pip install --no-index --find-links dist dist/*.whl
"$py" -I -m pip check
sha256sum dist/*.whl > wheels.sha256
# Run the tests against installed wheels outside the work tree. The separate
# checkout check below also exercises the reviewed development-only alias.
cp work/tests/{test_vision_lab_field,test_perception_lab}.py .
"$py" -IB -m pytest -p no:cacheprovider -q test_vision_lab_field.py test_perception_lab.py
"$py" -IB - <<'PY'
from importlib import import_module, metadata
from pathlib import Path
import pkgutil, sys
from rm27.experiments import vision_lab
from rm27_tracking.geometry import Camera
from rm27.perception.planar_target import Camera as LegacyCamera
if Camera is not LegacyCamera:
    sys.exit("Inconsistent Tracking class identity")
from rm27_exchange.validation import schemas
import rm27_tracking
if rm27_tracking.__version__ != metadata.version("rm27-tracking") or len(schemas()) != 7:
    sys.exit("Tracking or schema version mismatch")
from rm27_non_rl.sensor_mission.assets import workspace_root
try:
    workspace_root()
except FileNotFoundError:
    pass
else:
    sys.exit("Installed Non-RL wheel unexpectedly resolved a checkout")
expected = {f.relative_to("work").as_posix() for f in Path("work/rm27/experiments/vision_lab").rglob("*.py")}
installed = {str(f) for f in metadata.files("rm27-vision-lab") if str(f).startswith("rm27/") and f.suffix == ".py"}
if installed != expected:
    sys.exit(f"Lab source/wheel mismatch: {sorted(expected ^ installed)}")
path_before = sys.path.copy()
modules = list(pkgutil.walk_packages(vision_lab.__path__, vision_lab.__name__ + "."))
for entry in modules:
    import_module(entry.name)
if sys.path != path_before:
    sys.exit("Importing the lab changed the interpreter search path")
for name, mod in list(sys.modules.items()):
    if name.startswith(("rm27", "components.")) and getattr(mod, "__file__", None):
        if not Path(mod.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
            sys.exit(f"External import {name}: {mod.__file__}")
print(f"Installed lab modules: {len(modules)}, Tracking {rm27_tracking.__version__}")
PY
ln -s "$track/src/rm27_tracking" work/rm27_tracking
"$py" -IB -m pytest -p no:cacheprovider -q work/tests/test_{tracking_boundary,vision_review}.py \
    work/tests/contracts/test_{handover_protocol,schema_validation}.py
"$py" -IB -m unittest discover -s "work/$track/tests" -q
for probe in test_openvins_probe test_rk3576_benchmark; do
    "$py" -IB -m unittest discover -s "work/$track/detector/tests" -p "$probe.py" -q
done
cmake -S "work/$track" -B native -DCMAKE_BUILD_TYPE=Release
cmake --build native -j2
ctest --test-dir native --output-on-failure
cmake --install native --prefix "$out/runtime"
cp "work/$track/scripts/check_runtime.py" runtime/
"$py" -IB runtime/check_runtime.py
python3 -IB "$root/deploy/prepare_vision_review.py" --verify "$root"
