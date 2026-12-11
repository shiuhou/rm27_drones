#!/usr/bin/env python3
"""Prepare pinned diagnostic sources on the PC; build them in a board scratch directory.

Neither subcommand loads a module or changes boot, DT or the installed release.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request

TDK_COMMIT = "067ff921ab20df6a2f039d293e59d69b35f72c5b"
TDK_URL = "https://codeload.github.com/tdk-invn-oss/motion.mcu.icm45686.driver/tar.gz/" + TDK_COMMIT
TDK_SHA = "20da6c113690f5cdcd20766557d5f9fbc1d6694b165afd90376d720a8ad54509"
KERNEL_COMMIT = "9d0190d4722ae9a5be9de21fa2b3a3eb9db2bc0e"
KERNEL_URL = "https://raw.githubusercontent.com/rockchip-linux/kernel/" + KERNEL_COMMIT + "/drivers/spi/"
KERNEL_FILES = {
    "spi-gpio.c": "a001f64d5985e4b2bdff9080ff00fa8f95f659cd1462a0a2f72babf146237184",
    "spi-bitbang-txrx.h": "94c61083adfe4c832d8dcbe113c7446f8cd8ea78d6a50b9ab7b02163524fa2b7",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(url, digest):
    with urllib.request.urlopen(url, timeout=30) as response:
        content = response.read(2 * 1024 * 1024)
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("dependency hash mismatch: " + url)
    return content


def prepare(output):
    # Download/check before creating a usable source bundle.
    archive = download(TDK_URL, TDK_SHA)
    kernel = {name: download(KERNEL_URL + name, digest) for name, digest in KERNEL_FILES.items()}
    output.mkdir(parents=True, exist_ok=False)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar.getmembers():
            relative = Path(*Path(member.name).parts[1:])
            if not member.isfile() or ".." in relative.parts:
                continue
            if str(relative).startswith("icm45686/imu/") or str(relative) == "LICENSE":
                dest = output / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(tar.extractfile(member).read())
    (output / "rm27_imu_gpio_spi.c").write_bytes(kernel["spi-gpio.c"])
    (output / "spi-bitbang-txrx.h").write_bytes(kernel["spi-bitbang-txrx.h"])
    here = Path(__file__).resolve().parent
    root = here.parents[2]
    shutil.copyfile(here / "imu-spi-gpio.patch", output / "imu-spi-gpio.patch")
    subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", "imu-spi-gpio.patch"],
                   cwd=output, check=True, stdout=subprocess.DEVNULL)
    # patch's original copy is redundant; pinned source remains downloadable.
    (output / "rm27_imu_gpio_spi.c.orig").unlink(missing_ok=True)
    shutil.copyfile(root / "onboard/src/icm45686_capture.c", output / "icm45686_capture.c")
    shutil.copyfile(here / "imu_diagnostic.py", output / "imu_diagnostic.py")
    shutil.copyfile(Path(__file__), output / "prepare_imu_diagnostic.py")
    (output / "Makefile").write_text("obj-m += rm27_imu_gpio_spi.o\n")
    inputs = {str(p.relative_to(output)): sha(p) for p in sorted(output.rglob("*")) if p.is_file()}
    manifest = dict(schema="rm27.icm45686.diagnostic-source/1", source_kind="development",
                    tdk=dict(commit=TDK_COMMIT, url=TDK_URL, sha256=TDK_SHA),
                    kernel=dict(commit=KERNEL_COMMIT, files=KERNEL_FILES), inputs=inputs)
    (output / "inputs.json").write_text(json.dumps(manifest, indent=2) + "\n")


def build(output, headers):
    output, headers = output.resolve(), headers.resolve()
    if (output / "build.json").exists():
        raise FileExistsError("preserve existing build identity; prepare a new directory")
    manifest = json.loads((output / "inputs.json").read_text())
    for name, digest in manifest["inputs"].items():
        path = output / name
        if ".." in Path(name).parts or path.is_symlink() or sha(path) != digest:
            raise ValueError("prepared source changed: " + name)
    subprocess.run(["make", "-C", str(headers), "M=" + str(output), "modules"], check=True)
    sdk = output / "icm45686"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-I", str(sdk),
                    str(output / "icm45686_capture.c"), str(sdk / "imu/inv_imu_driver.c"),
                    str(sdk / "imu/inv_imu_transport.c"), "-o", str(output / "icm45686_capture")], check=True)
    report = dict(schema="rm27.icm45686.diagnostic-build/1", source=manifest,
                  inputs_manifest_sha256=sha(output / "inputs.json"), kernel_headers=str(headers),
                  compiler=subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
                  module_vermagic=subprocess.check_output(["modinfo", "-F", "vermagic",
                      str(output / "rm27_imu_gpio_spi.ko")], text=True).strip(),
                  outputs={name: sha(output / name) for name in ("icm45686_capture", "rm27_imu_gpio_spi.ko")})
    with (output / "build.json").open("x") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "build"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--kernel-headers", type=Path, default=Path("/usr/src/linux-headers-6.1-rockchip"))
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.output)
    else:
        build(args.output, args.kernel_headers)


if __name__ == "__main__":
    main()
