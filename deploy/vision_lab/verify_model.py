"""Check the pinned ASM2 runtime payload and load it without stepping physics."""
import hashlib
import json
from pathlib import Path
import sys

import mujoco


def verify(root):
    manifest = json.loads((root / "aircraft.json").read_bytes())
    entry = manifest["entries"]["default"]
    xml = root / entry["path"]
    version = root / ("v" + manifest["release"])
    receipt = json.loads((version / "provenance.json").read_bytes())
    files = receipt["files"]
    if (receipt["archive_sha256"] != manifest["archive_sha256"]
            or files[xml.relative_to(version).as_posix()] != entry["sha256"]):
        raise ValueError("ASM2 provenance mismatch")
    for name, digest in files.items():
        path = (version / name).resolve()
        if not path.is_relative_to(version.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"ASM2 payload mismatch: {name}")
    model = mujoco.MjModel.from_xml_path(str(xml))
    collision = int(((model.geom_contype != 0) | (model.geom_conaffinity != 0)).sum())
    if (collision != entry["collision_geoms"] or model.nu != entry["actuators"]
            or abs(model.body_mass.sum() - manifest["mass_kg"]) > 1e-7):
        raise ValueError("ASM2 geometry, actuator count or mass mismatch")
    print(f"ASM2 {entry['sha256']} files={len(files)} geoms={model.ngeom} collision={collision} "
          f"actuators={model.nu} mass_kg={model.body_mass.sum():.6f} physics_steps=0")


if __name__ == "__main__":
    verify(Path(sys.argv[1] if len(sys.argv) > 1 else "data/shared_aircraft").resolve())
