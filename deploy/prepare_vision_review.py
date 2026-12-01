#!/usr/bin/env python3
"""Export the current vision working trees for local source review, without Git publication."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import tarfile


SCHEMA = "rm27.vision-review-source/1"
MANIFEST = "SOURCE_MANIFEST.json"
REPOSITORIES = (".", "components/rm27_tracking_rk3576", "components/rm27_vio")
SOURCE_ROOTS = (
    "README.md", "AGENTS.md", ".agents/docs",
    "onboard", "deploy/rk3576", "deploy/prepare_vision_review.py",
    "configs/rk3576", "contracts/v0.1.0", "rm27_exchange", "interface_worker.py",
    "tests/onboard", "tests/contracts", "tests/test_vision_review.py",
    "rm27/__init__.py", "rm27/perception/README.md", "rm27/perception/__init__.py",
    "rm27/perception/camera", "rm27/perception/guidance", "rm27/perception/sitl",
    "rm27/perception/gazebo", "rm27/perception/vision/README.md",
    "rm27/perception/vision/localization", "rm27/perception/vision/docs",
    "docs/VISION_REVIEW.md", "docs/INTEGRATION.md", "docs/REAL_HARDWARE.md",
    "docs/LEGACY_COMPONENTS.md", "docs/REPOSITORY_MAP.md",
    "docs/notes/openvins_camera_selection.md",
    "data/vision/README.md", "data/vision/real_camera_exposure/manifest.json",
)
COMPONENT_ROOTS = (
    "README.md", "AGENTS.md", ".agents/docs", ".gitignore", "src", "rm27", "tools",
    "scripts", "configs", "detector", "tests", "docs", "requirements.txt", "pyproject.toml", "interface_worker.py",
)
EXCLUDED_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "artifacts",
                 "build", "dist", "raw", "plans", "runs", "node_modules"}
EXTENSIONS = {".py", ".cpp", ".cc", ".c", ".h", ".hpp", ".cmake", ".json",
              ".yaml", ".yml", ".md", ".toml", ".txt", ".in", ".lock", ".sh",
              ".conf", ".patch", ".gdb", ".ros2", ".arm64", ".service"}
SPECIAL_NAMES = {".gitignore", ".gitattributes", "LICENSE", "COPYING", "NOTICE", "OpenVINS-LICENSE"}
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_SOURCE_BYTES = 32 * 1024 * 1024


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def repository_identities(root):
    result = {}
    for name in REPOSITORIES:
        directory = root / name
        link = git(root, "ls-files", "--stage", "--", name) if name != "." else ""
        fields = link.split()
        result[name] = {
            "revision": git(directory, "rev-parse", "HEAD"),
            "branch": git(directory, "branch", "--show-current") or None,
            "dirty": bool(git(directory, "status", "--porcelain=v1", "--untracked-files=normal")),
            "origin": git(directory, "remote", "get-url", "origin"),
            "gitlink": fields[1] if fields and fields[0] == "160000" else None,
        }
    return result


def selected_roots(root):
    paths = list(SOURCE_ROOTS)
    for component in REPOSITORIES[1:]:
        paths.extend(f"{component}/{name}" for name in COMPONENT_ROOTS if (root / component / name).exists())
    for repository in REPOSITORIES:
        for path in (root / repository).iterdir():
            if path.name.startswith(("LICENSE", "COPYING", "NOTICE")):
                paths.append(path.relative_to(root).as_posix())
    return paths


def source_files(root, paths):
    """Enumerate only selected source trees, refusing links and unexpected payloads."""
    files = set()
    for name in paths:
        path = root / name
        if path.is_symlink():
            raise ValueError(f"source symlink is not exportable: {name}")
        if not path.exists():
            raise ValueError(f"missing required source: {name}")
        if path.is_file():
            files.add(path)
            continue
        for directory, dirs, names in os.walk(path, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS and not d.endswith(".egg-info"))
            parent = Path(directory)
            for entry in dirs + names:
                candidate = parent / entry
                if candidate.is_symlink():
                    raise ValueError(f"source symlink is not exportable: {candidate.relative_to(root)}")
            files.update(parent / name for name in names if not name.endswith((".pyc", ".pyo")))
    total = 0
    for path in sorted(files):
        relative = path.relative_to(root).as_posix()
        mode = path.stat().st_mode
        if not stat.S_ISREG(mode):
            raise ValueError(f"not a regular source file: {relative}")
        if path.suffix not in EXTENSIONS and path.name not in SPECIAL_NAMES and not path.name.startswith(("Dockerfile", "LICENSE", "COPYING", "NOTICE")):
            raise ValueError(f"unexpected source file type: {relative}")
        size = path.stat().st_size
        total += size
        if size > MAX_FILE_BYTES or total > MAX_SOURCE_BYTES:
            raise ValueError(f"source size limit exceeded at {relative}; review inputs explicitly")
        yield path


def verify(source):
    source = source.resolve()
    manifest_path = source / MANIFEST
    if manifest_path.is_symlink():
        raise ValueError("manifest must be a regular file")
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("schema") != SCHEMA or manifest.get("source_kind") != "working_tree_export":
        raise ValueError("unsupported source manifest")
    expected = set(manifest["files"])
    for name in expected:
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts or relative.as_posix() != name:
            raise ValueError(f"invalid source path: {name}")
    actual = set()
    for directory, dirs, names in os.walk(source, followlinks=False):
        for name in dirs + names:
            path = Path(directory) / name
            if path.is_symlink():
                raise ValueError(f"unexpected symlink: {path.relative_to(source)}")
        actual.update((Path(directory) / name).relative_to(source).as_posix() for name in names)
    if actual != expected | {MANIFEST}:
        raise ValueError(f"source file set mismatch: missing={sorted(expected - actual)}, extra={sorted(actual - expected - {MANIFEST})}")
    for name, identity in manifest["files"].items():
        path = source / name
        data = path.read_bytes()
        mode = stat.S_IMODE(path.stat().st_mode)
        if len(data) != identity["size_bytes"] or sha256(data) != identity["sha256"] or mode != identity["mode"]:
            raise ValueError(f"source identity mismatch: {name}")
    return manifest


def export(root, out):
    root, out = root.resolve(), out.absolute()
    if out.exists() or out.is_symlink():
        raise ValueError(f"use a new output directory: {out}")
    identities = repository_identities(root)
    paths = list(source_files(root, selected_roots(root)))
    out.mkdir(parents=True)
    source = out / "source"
    source.mkdir()
    hashes = {}
    for path in paths:
        name = path.relative_to(root).as_posix()
        destination = source / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes()
        mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
        destination.write_bytes(data)
        destination.chmod(mode)
        hashes[name] = {"sha256": sha256(data), "size_bytes": len(data), "mode": mode}
    manifest = {
        "schema": SCHEMA, "source_kind": "working_tree_export",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "repositories": identities, "files": hashes,
        "excluded": ["Git metadata", "local activity plans/runs", "raw recordings/logs/CAD/manuals",
                     "SDKs, models, external upstream checkouts and build outputs",
                     "simulator/RL/Non-RL/PX4 source trees", "virtual environments and dataset symlinks"],
        "entrypoint": "docs/VISION_REVIEW.md",
        "qualification": "LOCAL_SOURCE_REVIEW; not a Git release, flight release or hardware qualification",
    }
    (source / MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    verify(source)
    archive = out / "rm27-vision-review.tar.gz"
    with tarfile.open(archive, "w:gz", dereference=False) as bundle:
        bundle.add(source, arcname="rm27-vision-review")
    digest = sha256(archive.read_bytes())
    (out / "SHA256SUMS").write_text(f"{digest}  {archive.name}\n")
    return {"source": str(source), "archive": str(archive), "archive_sha256": digest,
            "source_files": len(hashes), "source_bytes": sum(item["size_bytes"] for item in hashes.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="new local delivery directory")
    action.add_argument("--verify", type=Path, help="unmodified source export to verify")
    args = parser.parse_args()
    try:
        result = export(args.root, args.out) if args.out else {"verified_files": len(verify(args.verify)["files"])}
    except (ValueError, OSError, KeyError, json.JSONDecodeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"vision review: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
