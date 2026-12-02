"""Workspace diagnostics: dependencies, submodules, configs, contracts, and generation split."""

import argparse
import importlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]

_MODULES = (
    ("mujoco", "mujoco"),
    ("numpy", "numpy"),
    ("scipy", "scipy"),
    ("jsonschema", "jsonschema"),
    ("pyulog", "pyulog"),
    ("PIL", "Pillow"),
    ("trimesh", "trimesh"),
    ("pymavlink", "pymavlink"),
    ("OCP", "cadquery-ocp"),
)


def _check_dependencies():
    result = {}
    for import_name, dist_name in _MODULES:
        try:
            mod = importlib.import_module(import_name)
            try:
                version = importlib.metadata.version(dist_name)
            except importlib.metadata.PackageNotFoundError:
                version = getattr(mod, "__version__", "unknown")
            result[dist_name] = {
                "available": True,
                "version": version,
            }
        except ImportError as exc:
            result[dist_name] = {"available": False, "error": str(exc)}
    return result


def _check_submodules(root):
    gitmodules = root / ".gitmodules"
    if not gitmodules.is_file():
        return {"present": False, "initialized": [], "uninitialized": []}
    proc = subprocess.run(
        ["git", "-C", str(root), "submodule", "status"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return {
            "present": True,
            "error": proc.stderr.strip() or "git submodule status failed",
            "initialized": [],
            "uninitialized": [],
        }
    initialized, uninitialized = [], []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        marker = line[0]
        parts = line[1:].strip().split()
        if len(parts) < 2:
            continue
        entry = {"commit": parts[0], "path": parts[1]}
        if marker == "-":
            uninitialized.append(entry)
        else:
            initialized.append(entry)
    return {
        "present": True,
        "initialized": initialized,
        "uninitialized": uninitialized,
    }


def _check_configs(root):
    configs_dir = root / "configs"
    if not configs_dir.is_dir():
        return {"present": False, "valid_json": [], "invalid_json": [], "errors": []}
    valid, invalid, errors = [], [], []
    for path in sorted(configs_dir.glob("*.json")):
        try:
            json.loads(path.read_text(encoding="utf-8"))
            valid.append(path.name)
        except (OSError, ValueError) as exc:
            invalid.append({"file": path.name, "error": str(exc)})
    scene_path = configs_dir / "scene.json"
    if scene_path.is_file() and "scene.json" in valid:
        scene = json.loads(scene_path.read_text(encoding="utf-8"))
        drone_cfg = scene.get("drone_config")
        if drone_cfg and not (root / drone_cfg).is_file():
            errors.append(f"configs/scene.json references missing drone_config: {drone_cfg}")
    return {
        "present": True,
        "valid_json": valid,
        "invalid_json": invalid,
        "errors": errors,
    }


def _check_contracts(root):
    bundle_dir = root / "contracts/v0.1.0/schemas"
    if not bundle_dir.is_dir():
        return {"available": False, "schemas": 0}
    try:
        from rm27_exchange.validation import schemas

        loaded = schemas()
        return {"available": True, "schemas": len(loaded)}
    except Exception as exc:
        return {"available": False, "error": str(exc)}


def _check_symlinks(root):
    links = {}
    for rel in ("data/shared_aircraft", "components/rm_uav_mujoco"):
        path = root / rel
        if not path.is_symlink():
            links[rel] = {"symlink": False, "exists": path.exists()}
        else:
            links[rel] = {
                "symlink": True,
                "target": str(path.readlink()),
                "resolved_exists": path.exists(),
            }
    return links


def inspect_workspace(root=ROOT):
    """Collect read-only diagnostic state for this RM27 root checkout."""
    root = Path(root).resolve()
    configs = _check_configs(root)
    contracts = _check_contracts(root)
    submodules = _check_submodules(root)
    symlinks = _check_symlinks(root)
    deps = _check_dependencies()
    healthy_core = (
        not configs["invalid_json"]
        and not configs["errors"]
        and contracts.get("available", False)
    )
    return {
        "ok": healthy_core,
        "root": str(root),
        "python": {"executable": sys.executable, "version": sys.version.split()[0]},
        "generations": {
            "active_development": {
                "line": "Ver2 (150 g) / ASM2 / PX4 / RK3576",
                "locations": [
                    "components/rm27_sim",
                    "components/rm27_non_rl",
                    "components/rm27_drone_px4",
                    "components/rm27_tracking_rk3576",
                    "components/rm27_vio",
                    "onboard",
                ],
            },
            "frozen_root_baseline": {
                "line": "180 g / RMUC2026 / ArduPilot SITL S0",
                "locations": ["rm27/autopilot/micro_flight.py", "configs/scene.json"],
                "status": "frozen compatibility baseline; do not add new simulation features here",
            },
        },
        "dependencies": deps,
        "submodules": submodules,
        "symlinks": symlinks,
        "configs": configs,
        "contracts": contracts,
    }


def _format_summary(report):
    lines = [
        f"RM27 workspace doctor: {'OK' if report['ok'] else 'ISSUES_FOUND'}",
        f"Root: {report['root']}",
        f"Python: {report['python']['executable']} ({report['python']['version']})",
        "Dependencies: "
        + ", ".join(
            f"{k}={'ok' if v['available'] else 'missing'}"
            for k, v in report["dependencies"].items()
        ),
        f"Configs: {len(report['configs']['valid_json'])} valid JSON, "
        f"{len(report['configs']['invalid_json'])} invalid",
        f"Contracts: {report['contracts']}",
        f"Submodules: {len(report['submodules'].get('initialized', []))} initialized, "
        f"{len(report['submodules'].get('uninitialized', []))} uninitialized",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json", action="store_true", help="Emit full JSON report")
    args = parser.parse_args()
    report = inspect_workspace(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_summary(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
