#!/usr/bin/env python3
"""Verify the PC offline software in a fresh venv and native Runtime staging.

Uses the existing CMake/CTest/install rules. No simulator, hardware, training,
ARM64 deployment or package-policy changes. System build libraries are external.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "onboard/requirements-pc.txt"
PORTABLE_TESTS = (
    "tests/onboard/test_first_flight.py",
    "tests/onboard/test_first_flight_transport.py",
    "tests/onboard/test_runtime_interfaces.py",
    "tests/onboard/test_verify_pc.py",
    "tests/contracts/test_schema_validation.py",
    "tests/contracts/test_validation.py",
    "tests/contracts/test_semantics.py",
    "tests/contracts/test_evidence_coverage.py",
    "tests/contracts/test_handover_protocol.py",
)
RECORDED_TESTS = (
    "tests/contracts/test_offline_integration.py",
    "tests/contracts/test_recorded_attitude.py",
    "tests/contracts/test_handover_snapshot.py",
    "tests/contracts/test_handover_recording.py",
    "tests/contracts/test_handover_scenarios.py",
)


class CheckFailed(RuntimeError):
    pass


def clean_environment():
    env = {key: value for key, value in os.environ.items()
           if key not in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "LD_PRELOAD", "LD_LIBRARY_PATH",
                          "PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER", "PIP_NO_DEPS", "PIP_DRY_RUN")}
    env.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PIP_CONFIG_FILE=os.devnull)
    return env


def source_hashes(with_recordings, manifest=None):
    paths = {Path(__file__).resolve(), REQUIREMENTS}
    if manifest:
        paths.add(manifest.resolve())
    paths.update(ROOT / name for name in PORTABLE_TESTS + (RECORDED_TESTS if with_recordings else ()))
    for directory, pattern in (("onboard/python", "*.py"), ("rm27_exchange", "*.py"),
                               ("contracts/v0.1.0", "**/*.json"), ("tests/contracts/fixtures", "*.json"),
                               ("configs/rk3576", "first_flight*.json")):
        paths.update((ROOT / directory).glob(pattern))
    return {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)}


def checked(report, name, command, *, cwd=ROOT, env=None, timeout=300, failure="FAIL"):
    """Retain a bounded result; a failing real command cannot become PASS."""
    command = [str(part) for part in command]
    print(f"{name}: running", flush=True)
    started = time.monotonic()
    entry = {"name": name, "command": command, "cwd": str(cwd)}
    report["checks"].append(entry)
    try:
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                                text=True, timeout=timeout)
        entry.update(status="PASS" if result.returncode == 0 else failure,
                     returncode=result.returncode, output_tail=(result.stdout + result.stderr)[-6000:])
    except FileNotFoundError as error:
        entry.update(status="BLOCKED", reason=str(error))
    except subprocess.TimeoutExpired:
        entry.update(status="FAIL", reason=f"Exceeded {timeout} second limit")
    entry["elapsed_s"] = round(time.monotonic() - started, 3)
    print(f"{name}: {entry['status']}", flush=True)
    if entry["status"] != "PASS":
        raise CheckFailed(name)
    return result.stdout


def verify(args):
    out = args.out.resolve()
    # Refuse reused directories, including symlinks: never erase earlier evidence.
    out.mkdir(parents=True, exist_ok=False)
    env = clean_environment()
    report = {"scope": "PC_OFFLINE_INSTALL_AND_CONFORMANCE", "checks": [],
              "requirements_sha256": hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest(),
              "source_files": source_hashes(args.with_recordings, args.source_manifest),
              "not_covered": ["Clean operating-system installation and system-library provisioning",
                              "PX4 SITL binaries, MJCF assets, camera/VIO recordings and calibration",
                              "External RL/Non-RL consumer environments and historical source locks",
                              "Monitor/ARM64 release packaging, hardware, simulation and flight qualification"]}
    with tempfile.TemporaryDirectory(prefix="work-", dir=out) as temporary:
        work = Path(temporary)
        venv = work / "venv"
        python = venv / "bin/python"
        ready = False
        try:
            checked(report, "fresh_venv", [args.python, "-m", "venv", venv], env=env,
                    failure="BLOCKED")
            pip = [python, "-m", "pip", "install", "--only-binary=:all:",
                   "--prefix", venv,
                   "--timeout", "30", "--retries", "1", "--report", work / "pip.json",
                   "-r", REQUIREMENTS]
            if args.wheelhouse:
                pip += ["--no-index", "--find-links", args.wheelhouse.resolve()]
            checked(report, "install_dependencies", pip, env=env, timeout=600, failure="BLOCKED")
            checked(report, "dependency_consistency", [python, "-m", "pip", "check"], env=env)
            installed = json.loads((work / "pip.json").read_text())
            report["installed"] = [{"name": row["metadata"]["name"],
                                    "version": row["metadata"]["version"],
                                    "archive_hashes": row["download_info"]["archive_info"]["hashes"]}
                                   for row in installed["install"]]
            details = checked(report, "environment_identity", [python, "-c",
                "import json,site,sys; from pathlib import Path; "
                "assert sys.prefix != sys.base_prefix and not site.ENABLE_USER_SITE; "
                "assert Path(sys.prefix).resolve() == Path(sys.argv[1]).resolve(); "
                "print(json.dumps(dict(version=sys.version, "
                "prefix=sys.prefix, base_prefix=sys.base_prefix, "
                "user_site_enabled=site.ENABLE_USER_SITE, paths=sys.path)))", venv], env=env)
            report["python"] = json.loads(details)
            ready = True
        except CheckFailed:
            pass

        if ready:
            for name, tests in (("portable_tests", PORTABLE_TESTS),
                                ("recorded_contract_tests", RECORDED_TESTS if args.with_recordings else ())):
                if not tests:
                    report["checks"].append({"name": name, "status": "NOT_RUN",
                        "reason": "Requires --with-recordings and the original local input files; not bundled"})
                    continue
                try:
                    checked(report, name, [python, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
                                           f"--junitxml={out / (name + '.xml')}", *tests], env=env)
                except CheckFailed:
                    pass
        else:
            report["checks"].append({"name": "python_tests", "status": "BLOCKED",
                                     "reason": "Fresh dependency installation did not pass"})

        # Native verification remains useful even when the Python dependency
        # install is blocked. CMake's build/provenance tooling uses stdlib only.
        build = work / "native"
        stage = out / "stage"
        try:
            selected = str(python) if python.is_file() else args.python
            resolved_python = shutil.which(selected, path=env.get("PATH")) or selected
            source_argument = ([f"-DRM27_SOURCE_MANIFEST={args.source_manifest.resolve()}"]
                               if args.source_manifest else [])
            checked(report, "native_configure", ["cmake", "-S", ROOT / "onboard", "-B", build,
                "-DCMAKE_BUILD_TYPE=Release", f"-DPython3_EXECUTABLE={resolved_python}",
                "-DRM27_MONITOR=OFF", "-DBUILD_TESTING=ON", *source_argument], env=env)
            checked(report, "native_build", ["cmake", "--build", build, "--parallel", "2"], env=env)
            report["build"] = json.loads((build / "build-info.json").read_text())["build"]
            checked(report, "native_ctest", ["ctest", "--test-dir", build, "--output-on-failure"], env=env)
            checked(report, "runtime_install", ["cmake", "--install", build, "--prefix", stage,
                                                 "--component", "Runtime"], env=env)
            checked(report, "installed_version", [stage / "bin/rm27-onboard", "--version"], cwd=work, env=env)
            checked(report, "installed_doctor", [stage / "bin/rm27-onboard", "doctor"], cwd=work, env=env)
            report["installed_files"] = {str(path.relative_to(stage)): hashlib.sha256(path.read_bytes()).hexdigest()
                                         for path in sorted(stage.rglob("*")) if path.is_file()}
        except CheckFailed:
            pass

    unchanged = report["source_files"] == source_hashes(args.with_recordings, args.source_manifest)
    report["checks"].append({"name": "stable_python_inputs", "status": "PASS" if unchanged else "BLOCKED",
        "reason": "Checked source hashes stayed constant" if unchanged else "Python/schema inputs changed during verification; rerun"})
    statuses = {check["status"] for check in report["checks"]}
    report["status"] = "FAIL" if "FAIL" in statuses else "BLOCKED" if "BLOCKED" in statuses else "PASS"
    report["temporary_venv_and_build_removed"] = True
    (out / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"{report['status']}: {out / 'summary.json'}", flush=True)
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[report["status"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default=sys.executable, help="Interpreter used only to create a fresh venv")
    parser.add_argument("--out", type=Path, required=True, help="New result directory; existing paths are refused")
    parser.add_argument("--wheelhouse", type=Path, help="Optional existing wheels directory for no-index installation")
    parser.add_argument("--with-recordings", action="store_true", help="Also test local recorded-data/ASM2 contracts")
    parser.add_argument("--source-manifest", type=Path,
                        help="Explicit SOURCE_MANIFEST.json for a source-only review export")
    args = parser.parse_args()
    if args.wheelhouse and not args.wheelhouse.is_dir():
        parser.error("--wheelhouse must be an existing directory")
    try:
        return verify(args)
    except (FileExistsError, PermissionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
