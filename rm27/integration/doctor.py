"""Workspace diagnostics: dependencies, submodules, configs, contracts, and generation split."""

import argparse
import ast
import hashlib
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
        entry = {"commit": parts[0], "path": parts[1], "marker": marker}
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
        drone_cfg = scene.get("drone_config") if isinstance(scene, dict) else None
        if not isinstance(drone_cfg, str) or not (root / drone_cfg).is_file():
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
        from jsonschema import Draft202012Validator
        from rm27_exchange.validation import BASE, DIALECT, NAMES, read_json

        # A wheel can inspect a checkout other than the one providing this module.
        for name in NAMES:
            path = bundle_dir / f"{name}.schema.json"
            schema = read_json(path)
            if schema.get("$id") != BASE + path.name or schema.get("$schema") != DIALECT:
                raise ValueError(f"schema identity mismatch: {path}")
            Draft202012Validator.check_schema(schema)
        return {"available": True, "schemas": len(NAMES)}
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


def _asm2_inputs(root):
    """Static compatibility only. Do not import or run the inspected component."""
    issues = []
    source = root / "components/rm27_sim/rm27_sim"
    try:
        tree = ast.parse((source / "simulation/asm2.py").read_bytes())
        classes = {item.name: item for item in tree.body if isinstance(item, ast.ClassDef)}
        scorer = classes.get("ContactScorer")
        if "ContactOutcomePolicy" not in classes:
            issues.append("missing ContactOutcomePolicy")
        if not scorer or not any(isinstance(n, ast.FunctionDef) and n.name == "interval_stream_row"
                                 for n in scorer.body):
            issues.append("missing ContactScorer.interval_stream_row")
        if not scorer or not any(isinstance(n, ast.Attribute) and n.attr == "policy"
                                  and isinstance(n.ctx, ast.Store) for n in ast.walk(scorer)):
            issues.append("missing ContactScorer.policy assignment")
    except (OSError, SyntaxError, ValueError) as exc:
        issues.append(str(exc))
    if not (source / "evaluation/contact_adapter.py").is_file():
        issues.append("missing contact adapter")
    aircraft = root / "data/shared_aircraft/aircraft.json"
    try:
        model = json.loads(aircraft.read_text(encoding="utf-8"))
        entry = model["entries"]["default"]
        if model["aircraft"] != "ASM2" or not (aircraft.parent / model["plant_metadata"]).is_file():
            issues.append("missing or incorrect ASM2 model metadata")
        if hashlib.sha256((aircraft.parent / entry["path"]).read_bytes()).hexdigest() != entry["sha256"]:
            issues.append("ASM2 model XML digest mismatch")
        sim_model = root / "components/rm27_sim/data/shared_aircraft/aircraft.json"
        if not aircraft.samefile(sim_model):
            issues.append("Sim and root resolve different aircraft manifests")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        issues.append(str(exc))
    return {"scope": "static local ASM2 inputs only", "available": not issues, "issues": issues}


def inspect_workspace(root=ROOT):
    """Collect read-only diagnostic state for this RM27 root checkout."""
    root = Path(root).resolve()
    configs = _check_configs(root)
    contracts = _check_contracts(root)
    submodules = _check_submodules(root)
    symlinks = _check_symlinks(root)
    deps = _check_dependencies()
    healthy_core = (
        configs["present"] and bool(configs["valid_json"])
        and not configs["invalid_json"]
        and not configs["errors"]
        and contracts.get("available", False)
    )
    return {
        "ok": healthy_core,
        "scope": "local JSON configs and contract schemas only",
        "asm2_inputs": _asm2_inputs(root),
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
        f"RM27 doctor ({report['scope']}): {'OK' if report['ok'] else 'ISSUES_FOUND'}",
        f"ASM2: {report['asm2_inputs']}",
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
    parser.add_argument("--require-asm2", action="store_true", help="Also require static local ASM2 inputs")
    args = parser.parse_args()
    report = inspect_workspace(args.root)
    if args.require_asm2:
        report["scope"] = "local configs, schemas and static ASM2 inputs"
        report["ok"] = report["ok"] and report["asm2_inputs"]["available"]
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_summary(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
