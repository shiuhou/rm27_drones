"""Assemble a fresh local Python mission bundle. No SSH or device access."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

from onboard.python import mission_log as log


def build(output, profiles):
    launcher = Path(__file__).with_name("mission")
    sources = [launcher, *(log.HERE/name for name in
               (*log.LINK_SOURCES, "simple_hover.py", "mission_log.py", "mission_replay.py"))]
    sources.extend(launcher.parents[2]/f"configs/rk3576/{name}.json" for name in profiles.values())
    output.mkdir(parents=True, exist_ok=False)
    for path in sources:
        shutil.copy(path, output/path.name)
    pins = "".join(f"{log.sha256(p)}  {p.name}\n" for p in sorted(output.iterdir()))
    (output/"SHA256SUMS").write_text(pins)
    env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
    for name in profiles:
        result = subprocess.run(["./mission", name, "verify"], cwd=output, env=env,
                                capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise ValueError(f"{name} failed local verification: {result.stderr.strip()}")
    return dict(passed=True, verification=f"{len(profiles)} local profiles, no deployment")
