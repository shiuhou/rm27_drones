#!/usr/bin/env python3
"""Capture build provenance, stage an ARM64 payload, or install it on RK3576."""

import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import subprocess
import sys
import tarfile
import tempfile

PROGRAM = "bin/rm27-onboard"
CONFIG = "configs/onboard.json"
TARGET_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def output(*args):
    return run(*args, stdout=subprocess.PIPE).stdout.strip()


def version_line(build):
    tree = "development" if build["dirty"] else "clean"
    return (f"rm27-onboard {build['version']} {build['architecture']} "
            f"{tree} git={build['revision']} inputs={build['source_sha256']}")


def write_changed(path, data):
    if not path.is_file() or path.read_bytes() != data:
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(path)


def source_export(root, manifest_path, required_files, component_names):
    """Verify the explicit source-only delivery before using its Git identities."""
    manifest_path = manifest_path.absolute()
    try:
        manifest_path.relative_to(root)
    except ValueError as error:
        raise ValueError("source manifest must be inside the source root") from error

    def regular_file(name):
        parts = PurePosixPath(name).parts
        if (not parts or name != PurePosixPath(name).as_posix() or
                PurePosixPath(name).is_absolute() or ".." in parts or "\\" in name):
            raise ValueError(f"invalid source manifest path: {name}")
        path = root
        for part in parts:
            path = path / part
            if path.is_symlink():
                raise ValueError(f"source manifest forbids symlinks: {name}")
        if not path.is_file():
            raise ValueError(f"missing source manifest file: {name}")
        return path

    regular_file(manifest_path.relative_to(root).as_posix())
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    if (not isinstance(manifest, dict) or manifest.get("schema") != "rm27.vision-review-source/1" or
            manifest.get("source_kind") != "working_tree_export" or
            not isinstance(manifest.get("files"), dict) or
            not isinstance(manifest.get("repositories"), dict)):
        raise ValueError("unsupported source manifest")
    for name, entry in manifest["files"].items():
        path = regular_file(name)
        if (not isinstance(entry, dict) or
                not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256"))) or
                type(entry.get("size_bytes")) is not int or entry["size_bytes"] < 0 or
                type(entry.get("mode")) is not int or not 0 <= entry["mode"] <= 0o777):
            raise ValueError(f"invalid source manifest entry: {name}")
        if (path.stat().st_size != entry["size_bytes"] or
                path.stat().st_mode & 0o777 != entry["mode"] or
                digest(path.read_bytes()) != entry["sha256"]):
            raise ValueError(f"source manifest mismatch: {name}")
    missing = set(required_files) - manifest["files"].keys()
    if missing:
        raise ValueError(f"source manifest omits build inputs: {sorted(missing)}")
    repositories = manifest["repositories"]
    for name in (".", *component_names):
        repository = repositories.get(name)
        if (not isinstance(repository, dict) or
                not re.fullmatch(r"[0-9a-f]{40}", str(repository.get("revision"))) or
                type(repository.get("dirty")) is not bool or
                repository.get("branch") is not None and not isinstance(repository["branch"], str) or
                repository.get("origin") is not None and not isinstance(repository["origin"], str) or
                repository.get("gitlink") is not None and
                not re.fullmatch(r"[0-9a-f]{40}", str(repository["gitlink"]))):
            raise ValueError(f"invalid source repository identity: {name}")
    return repositories, digest(raw)


def capture(args):
    root = Path(__file__).resolve().parents[2]
    paths = {str(path.relative_to(root)): path for path in args.inputs}
    custom_toolchain = False
    if args.toolchain:
        path = Path(args.toolchain).resolve(strict=True)
        if path == root / "deploy/rk3576/aarch64-linux-gnu.cmake":
            name = str(path.relative_to(root))
        else:
            name = f"toolchain/{path.name}"
            custom_toolchain = True
        paths[name] = path

    exported = None
    if args.source_manifest:
        required = []
        for name, path in paths.items():
            try:
                path.relative_to(root)
            except ValueError:
                continue  # A separately measured custom toolchain may be external.
            required.append(name)
        names = [path.relative_to(root).as_posix() for path in args.components]
        exported, manifest_hash = source_export(root, args.source_manifest, required, names)
    components = {}
    for path in args.components:
        name = str(path.relative_to(root))
        components[name] = ({key: exported[name][key] for key in ("revision", "dirty", "gitlink")}
                           if exported is not None else {
            "revision": output("git", "-C", path, "rev-parse", "HEAD"),
            "dirty": bool(output("git", "-C", path, "status", "--porcelain")),
            "gitlink": output("git", "-C", root, "ls-files", "-s", "--", name).split()[1],
        })
    artifacts = {}
    for value in args.artifact:
        name, path = value.split("=", 1)
        artifacts[name] = digest(Path(path).read_bytes())
    hashes = {name: digest(path.read_bytes()) for name, path in paths.items()}
    version_header = (args.json_headers / "json/version.h").read_text()
    json_version = re.search(r'#\s*define\s+JSONCPP_VERSION_STRING\s+"([^"]+)"', version_header)
    if not json_version:
        raise ValueError("cannot identify JsonCpp headers")
    build = {
        "version": args.version,
        "architecture": args.architecture,
        "revision": exported["."]["revision"] if exported is not None else output("git", "-C", root, "rev-parse", "HEAD"),
        "dirty": exported is not None or custom_toolchain or bool(output("git", "-C", root, "status", "--porcelain")),
        "components": components,
        "artifacts": artifacts,
        "source_files": hashes,
        "source_sha256": digest(canonical(hashes)),
        "toolchain": {
            "cmake": args.cmake,
            "build_type": args.build_type,
            "compiler": args.compiler,
            "compiler_target": output(args.compiler_path, "-dumpmachine"),
            "compiler_sha256": digest(args.compiler_path.read_bytes()),
        },
        "dependencies": {
            "jsoncpp": {
                "headers_version": json_version[1],
                "library": args.json_library.resolve().name,
                "library_sha256": digest(args.json_library.read_bytes()),
            },
            "python": {"version": platform.python_version(), "role": "build/deploy tooling"},
        },
    }
    if exported is not None:
        build.update(source_kind="working_tree_export", source_manifest_sha256=manifest_hash)
    write_changed(args.build_info, canonical({
        "build": build, "paths": {name: str(path) for name, path in paths.items()},
    }))
    line = json.dumps(version_line(build))
    write_changed(args.header, f"namespace rm27 {{\nconstexpr auto version_line = {line};\n}}\n".encode())


def elf_abi(binary):
    details = run("readelf", "--wide", "-h", "-l", "-d", "-V", binary,
                  env=TARGET_ENV, stdout=subprocess.PIPE).stdout
    if not re.search(r"Machine:\s+AArch64\b", details) or not re.search(r"Class:\s+ELF64\b", details):
        raise ValueError("ARM64 package requires an AArch64 ELF64 executable")
    if not re.search(r"Data:.*little endian", details):
        raise ValueError("RK3576 requires little-endian ARM64")
    if re.search(r"\((?:RPATH|RUNPATH)\)", details):
        raise ValueError("payload ELF contains RPATH/RUNPATH")
    interpreter = re.search(r"Requesting program interpreter: (.*?)\]", details)
    return {
        "machine": "AArch64",
        "interpreter": interpreter[1] if interpreter else None,
        "needed": re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", details),
        "version_needs": sorted(set(re.findall(r"Name:\s+(\S+)\s+Flags:", details))),
    }


def write_archive(path, files):
    with tarfile.open(path, "w:gz") as archive:
        for name, (data, mode) in sorted(files.items()):
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = mode
            archive.addfile(entry, io.BytesIO(data))


def release_id(manifest_body):
    return "onboard-" + digest(canonical(manifest_body))[:24]


def package(build_dir, out):
    if out.exists() or out.is_symlink():
        raise ValueError(f"use a new output directory: {out}")
    if os.environ.get("DESTDIR"):
        raise ValueError("unset DESTDIR before packaging")
    run("cmake", "--build", build_dir, "--target", "rm27-onboard")
    recorded = json.loads((build_dir / "build-info.json").read_text())
    build = recorded["build"]
    if build["architecture"] not in ("aarch64", "arm64"):
        raise ValueError("ARM64 package requires an AArch64 CMake build")

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".onboard-package-", dir=out.parent) as temporary:
        candidate = Path(temporary) / out.name
        stage = candidate / "staging"
        run("cmake", "--install", build_dir, "--prefix", stage, "--component", "Runtime")
        install_list = (build_dir / "install_manifest_Runtime.txt").read_text().splitlines()
        installed = {Path(path).relative_to(stage).as_posix() for path in install_list}
        actual = {path.relative_to(stage).as_posix()
                  for path in stage.rglob("*") if not path.is_dir() or path.is_symlink()}
        if installed != actual or not {PROGRAM, CONFIG} <= installed:
            raise ValueError("staging files do not match the Runtime install list")

        payload = {}
        for name in installed:
            path = stage / name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"expected a regular staging file: {name}")
            payload[name] = (path.read_bytes(), path.stat().st_mode & 0o777)

        sources = {name: (Path(path).read_bytes(), 0o644)
                   for name, path in recorded["paths"].items()}
        if ({name: digest(data) for name, (data, _) in sources.items()} != build["source_files"]
                or payload[CONFIG][0] != sources["configs/rk3576/onboard.json"][0]):
            raise ValueError("build inputs changed while packaging; rebuild from stable inputs")

        manifest = {
            "schema": 1,
            "build": build,
            "abi": elf_abi(stage / PROGRAM),
            "models": {},
            "files": {name: {"sha256": digest(data), "mode": mode}
                      for name, (data, mode) in payload.items()},
        }
        if "bin/dart_rgb_stream" in payload:
            manifest["detector_abi"] = elf_abi(stage / "bin/dart_rgb_stream")
        for name, expected in build["artifacts"].items():
            if digest(payload[name][0]) != expected:
                raise ValueError(f"prebuilt input changed during packaging: {name}")
        identity = release_id(manifest)
        manifest["release_id"] = identity
        manifest_bytes = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
        (stage / "manifest.json").write_bytes(manifest_bytes)
        payload["manifest.json"] = (manifest_bytes, 0o644)

        archive = candidate / f"rm27-onboard-arm64-{identity}.tar.gz"
        write_archive(archive, payload)
        archive.with_name(archive.name + ".sha256").write_text(
            f"{digest(archive.read_bytes())}  {archive.name}\n")
        if build["dirty"]:
            write_archive(candidate / f"{identity}-source-inputs.tar.gz", sources)
        candidate.rename(out)
    print(f"ARM64 package: {out / archive.name}")


def verify_files(directory, payload):
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*")
              if not p.is_dir() or p.is_symlink()}
    if actual != set(payload):
        raise ValueError(f"unexpected file set in {directory}")
    for name, (data, mode) in payload.items():
        path = directory / name
        if (path.is_symlink() or not path.is_file() or path.read_bytes() != data
                or path.stat().st_mode & 0o777 != mode):
            raise ValueError(f"release file differs from package: {path}")


def read_package(path):
    with tarfile.open(path, "r:gz") as archive:
        payload = {}
        for entry in archive:
            name = PurePosixPath(entry.name)
            if (not entry.isreg() or name.is_absolute() or ".." in name.parts
                    or name.as_posix() != entry.name or entry.name in payload
                    or entry.size > 8 * 1024 * 1024 or len(payload) >= 32):
                raise ValueError(f"invalid P0 package entry: {entry.name}")
            with archive.extractfile(entry) as source:
                payload[entry.name] = (source.read(), entry.mode)

    manifest_data, manifest_mode = payload.pop("manifest.json")
    manifest = json.loads(manifest_data)
    identity = manifest.pop("release_id")
    if (manifest["schema"] != 1 or manifest_mode != 0o644 or identity != release_id(manifest)
            or manifest["abi"]["machine"] != "AArch64"
            or manifest["build"]["architecture"] not in ("aarch64", "arm64")):
        raise ValueError("invalid ARM64 release manifest")
    if not {PROGRAM, CONFIG} <= payload.keys() or payload[PROGRAM][1] != 0o755:
        raise ValueError("package is missing the executable or default configuration")
    for name, (data, mode) in payload.items():
        if mode not in (0o644, 0o755):
            raise ValueError(f"unsupported file mode in package: {name}")
    hashes = {name: {"sha256": digest(data), "mode": mode}
              for name, (data, mode) in payload.items()}
    if hashes != manifest["files"]:
        raise ValueError("package contents differ from the manifest")
    payload["manifest.json"] = (manifest_data, manifest_mode)
    return identity, manifest["build"], payload


def smoke(release, build, cwd):
    try:
        version = run(release / PROGRAM, "--version", cwd=cwd, env=TARGET_ENV,
                      timeout=10, stdout=subprocess.PIPE).stdout.strip()
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"cannot execute release, check ARM64 loader/libraries/ABI: {error}") from error
    if version != version_line(build):
        raise ValueError("installed executable version differs from manifest")
    print(version, flush=True)
    try:
        run(release / PROGRAM, "doctor", cwd=cwd, env=TARGET_ENV, timeout=10)
        if (release / "lib/monitor.py").is_file():
            run(release / PROGRAM, "check-monitor", cwd=cwd, env=TARGET_ENV, timeout=10)
    except subprocess.CalledProcessError as error:
        raise ValueError(f"release doctor failed (exit {error.returncode})") from error


def install(archive, prefix):
    if platform.system() != "Linux" or platform.machine() not in ("aarch64", "arm64"):
        raise ValueError("install requires ARM64 Linux; keep this package in staging on the PC")
    identity, build, payload = read_package(archive)
    prefix.mkdir(parents=True, exist_ok=True)
    lock = os.open(prefix, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        releases = prefix / "releases"
        if releases.is_symlink():
            raise ValueError("releases must be a real directory under the install prefix")
        releases.mkdir(exist_ok=True)
        target = releases / identity
        with tempfile.TemporaryDirectory(prefix=".install-", dir=releases) as temporary:
            scratch = Path(temporary)
            if target.is_symlink():
                raise ValueError(f"release path is a symlink: {target}")
            if target.exists():
                verify_files(target, payload)
                smoke(target, build, scratch)
            else:
                candidate = scratch / identity
                for name, (data, mode) in payload.items():
                    path = candidate / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                    path.chmod(mode)
                smoke(candidate, build, scratch)
                candidate.rename(target)
            current = scratch / "current"
            current.symlink_to(Path("releases") / identity)
            current.replace(prefix / "current")
    finally:
        os.close(lock)
    print(f"Active release: {prefix / 'current'} -> releases/{identity}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    build = subcommands.add_parser("build-info", help="CMake build identity")
    build.add_argument("build_info", type=Path)
    build.add_argument("header", type=Path)
    for field in ("version", "architecture", "cmake", "build_type", "compiler"):
        build.add_argument(field)
    for field in ("compiler_path", "json_headers", "json_library"):
        build.add_argument(field, type=Path)
    build.add_argument("--toolchain", default="")
    build.add_argument("--artifact", action="append", default=[])
    build.add_argument("--components", action="append", default=[], type=Path)
    build.add_argument("--source-manifest", type=Path,
                       help="Explicit verified source-only export manifest; always a development build")
    build.add_argument("inputs", nargs="+", type=Path)
    pack = subcommands.add_parser("package", help="stage and package an ARM64 CMake build")
    pack.add_argument("--build", required=True, type=Path)
    pack.add_argument("--out", required=True, type=Path)
    setup = subcommands.add_parser("install", help="verify, smoke-test and activate a release")
    setup.add_argument("archive", type=Path)
    setup.add_argument("--prefix", type=Path, default=Path("/opt/rm27"))
    args = parser.parse_args()
    try:
        if args.command == "build-info":
            capture(args)
        elif args.command == "package":
            package(args.build.resolve(), args.out.absolute())
        else:
            install(args.archive, args.prefix.absolute())
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError,
            subprocess.SubprocessError) as error:
        sys.exit(f"FAIL {args.command}: {error}")


if __name__ == "__main__":
    main()
