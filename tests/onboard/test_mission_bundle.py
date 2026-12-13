"""Exercise local bundle verification only, without a serial device."""
import hashlib
import shutil
import subprocess
import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_verify_binds_selected_recipe_to_manifest(tmp_path):
    for name in ("simple_hover.py", "mission_steps.py", "mission_replay.py"):
        shutil.copy(ROOT/"onboard/python"/name, tmp_path)
    shutil.copy(ROOT/"deploy/rk3576/mission", tmp_path)
    for name in ("ground_flow_hover", "forward_hover", "green_standoff", "roundtrip"):
        shutil.copy(ROOT/f"configs/rk3576/{name}.json", tmp_path)
    manifest = tmp_path/"SHA256SUMS"

    def seal():
        manifest.write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                                    for p in tmp_path.iterdir() if p != manifest))

    def verify(recipe):
        env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
        return subprocess.run(["bash", "mission", recipe, "verify"], cwd=tmp_path, env=env,
                              text=True, capture_output=True, timeout=10)

    seal()
    for name in ("roundtrip", "hover", "forward", "green_standoff"):
        result = verify(name)
        assert result.returncode == 0, result.stderr
    target = tmp_path/"roundtrip.json"
    original = target.read_bytes()
    target.unlink()
    seal()
    assert verify("roundtrip").returncode != 0
    target.write_bytes(original)
    assert verify("roundtrip").returncode != 0
    seal()
    target.write_bytes(original + b" ")
    assert verify("roundtrip").returncode != 0
    shutil.copy(tmp_path/"forward_hover.json", target)
    seal()
    assert verify("roundtrip").returncode != 0
    assert not list(tmp_path.glob("flight.*"))
