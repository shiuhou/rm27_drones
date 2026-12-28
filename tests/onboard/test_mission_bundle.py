"""Exercise local bundle verification only, without a serial device."""
import hashlib
import shutil
import subprocess
import sys
import os
from pathlib import Path

def test_verify_binds_selected_recipe_to_manifest(tmp_path):
    from onboard.python.mission_cli import main

    tmp_path = tmp_path/"bundle"
    assert main(["bundle", "--output", str(tmp_path)]) == 0
    assert not list(tmp_path.glob("flight.*"))
    manifest = tmp_path/"SHA256SUMS"

    def seal():
        manifest.write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                                    for p in tmp_path.iterdir() if p != manifest))

    def verify(recipe):
        env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
        return subprocess.run(["bash", "mission", recipe, "verify"], cwd=tmp_path, env=env,
                              text=True, capture_output=True, timeout=10)

    adapter = tmp_path/"mission_mavlink.py"
    adapter.rename(tmp_path/"hidden")
    assert verify("hover").returncode != 0
    (tmp_path/"hidden").rename(adapter)
    for name in ("roundtrip", "hover", "forward", "green_standoff", "custom", "waypoints"):
        result = verify(name)
        assert result.returncode == 0, result.stderr
    action_file = tmp_path/"actions.py"
    action_file.write_bytes(action_file.read_bytes() + b" ")
    assert verify("custom").returncode != 0
    seal()
    manifest.write_text("".join(line for line in manifest.read_text().splitlines(True)
                                if not line.endswith("  actions.py\n")))
    assert verify("hover").returncode != 0
    seal()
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
