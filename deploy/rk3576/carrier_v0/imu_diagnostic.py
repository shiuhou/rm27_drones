#!/usr/bin/env python3
"""Run one bounded V0 IMU diagnostic and restore the original pin owners.

Runtime-only debug tool, not a boot configurator or a production SPI driver.
Requires root on the verified rk1 V0 configuration. UART6/INT1 are untouched.
"""
import argparse
import ctypes
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
import traceback

BOOT_SHA256 = "339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd"
PINMUX = Path("/sys/kernel/debug/pinctrl/pinctrl-rockchip-pinctrl/pinmux-pins")
OWNERS = [("2ad60000.serial", "dw-apb-uart"), ("2ac10000.can", "rk3576_can")]
MODULE = "rm27_imu_gpio_spi"
CHILD = Path("/sys/bus/spi/devices/spi88.0")


def command(args, timeout=10):
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException:
        process.terminate()
        try:
            process.communicate(timeout=5)  # let the capture stop its sensor
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
        raise
    return dict(rc=process.returncode, stdout=stdout, stderr=stderr)


def pins():
    return [line for line in PINMUX.read_text().splitlines() if re.match(r"pin (95|96|97|98|99) ", line)]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Transfer(ctypes.Structure):
    _fields_ = [("tx", ctypes.c_uint64), ("rx", ctypes.c_uint64), ("length", ctypes.c_uint32),
                ("speed", ctypes.c_uint32), ("delay", ctypes.c_uint16), ("bits", ctypes.c_uint8),
                ("cs_change", ctypes.c_uint8), ("tx_nbits", ctypes.c_uint8), ("rx_nbits", ctypes.c_uint8),
                ("word_delay", ctypes.c_uint8), ("pad", ctypes.c_uint8)]


def run(args):
    require(os.geteuid() == 0, "requires root on rk1")
    require(1 <= args.seconds <= 60, "duration must be 1..60 seconds")
    args.output.mkdir(parents=True, exist_ok=False)
    result = dict(scope=__doc__, boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                  board_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  samples=[], unbound=[], restore=[], source_sha256=sha(Path(__file__)),
                  module_sha256=sha(args.module), capture_binary_sha256=sha(args.capture),
                  requested_seconds=args.seconds, requested_odr_hz=args.odr_hz)
    if args.build_manifest:
        result["build_manifest"] = json.loads(args.build_manifest.read_text())
        outputs = result["build_manifest"]["outputs"]
        require(outputs["rm27_imu_gpio_spi.ko"] == result["module_sha256"]
                and outputs["icm45686_capture"] == result["capture_binary_sha256"],
                "build manifest does not match diagnostic binaries")
        result["build_manifest_sha256"] = sha(args.build_manifest)
    loaded = False

    def interrupted(sig, _frame):
        raise RuntimeError("interrupted by signal " + str(sig))

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, interrupted)
    try:
        result["boot_hash"] = command(["sha256sum", "/dev/disk/by-partlabel/boot"], 15)
        require(result["boot_hash"]["stdout"].split()[0] == args.expected_boot_sha256,
                "unexpected boot image; do not apply V0 pin assumptions")
        result["uart3_consumers"] = command(["fuser", "/dev/ttyS3"])
        require(result["uart3_consumers"]["rc"] == 1, "UART3 busy or inspection failed")
        result["uart3_getty"] = command(["systemctl", "is-active", "serial-getty@ttyS3"])
        require(result["uart3_getty"]["stdout"].strip() == "inactive", "UART3 getty active")
        result["can_before"] = command(["ip", "-details", "-json", "link", "show", "can0"])
        can = json.loads(result["can_before"]["stdout"])[0]
        require("UP" not in can["flags"] and can["operstate"] == "DOWN", "CAN1 must be down")
        result["pins_before"] = pins()
        require(len(result["pins_before"]) == 5, "unexpected bank pin inventory")
        for line, owner in zip(result["pins_before"][1:], [OWNERS[0][0]]*2 + [OWNERS[1][0]]*2):
            require(owner in line and "(GPIO UNCLAIMED)" in line, "unexpected pin owner: " + line)
        require(not CHILD.exists() and not Path("/sys/module", MODULE).exists(), "temporary bus already exists")
        for dev, driver in OWNERS:
            require(Path("/sys/bus/platform/devices", dev, "driver").resolve().name == driver,
                    "driver identity changed")
            Path("/sys/bus/platform/drivers", driver, "unbind").write_text(dev)
            result["unbound"].append([dev, driver])
        released = pins()
        require(all("(MUX UNCLAIMED)" in s and "(GPIO UNCLAIMED)" in s for s in released[1:]),
                "pins not released")
        require(released[0] == result["pins_before"][0], "INT1 pin changed")
        result["module_load"] = command(["insmod", str(args.module)])
        require(result["module_load"]["rc"] == 0, "module load failed")
        loaded = True
        require(CHILD.exists(), "SPI child absent")
        (CHILD / "driver_override").write_text("spidev")
        Path("/sys/bus/spi/drivers/spidev/bind").write_text("spi88.0")
        require(ctypes.sizeof(Transfer) == 32, "unsupported SPI ioctl layout")
        fd = os.open("/dev/spidev88.0", os.O_RDWR | os.O_CLOEXEC)
        try:
            for _ in range(3):
                tx, rx = ctypes.create_string_buffer(b"\xf2\x00"), ctypes.create_string_buffer(2)
                transfer = Transfer(tx=ctypes.addressof(tx), rx=ctypes.addressof(rx),
                                    length=2, speed=1000000, bits=8)
                start = time.monotonic_ns()
                fcntl.ioctl(fd, 0x40206b00, transfer)
                result["samples"].append(dict(start_monotonic_ns=start, end_monotonic_ns=time.monotonic_ns(),
                                              rx_hex=rx.raw.hex(), whoami=rx.raw[1]))
        finally:
            os.close(fd)
        require(all(s["whoami"] == 0xe9 for s in result["samples"]), "ICM45686 identity mismatch")
        result["capture"] = command([str(args.capture), "/dev/spidev88.0", str(args.output / "raw"),
                                      str(args.seconds), str(args.odr_hz)], args.seconds + 15)
        require(result["capture"]["rc"] == 0, "capture failed; retain raw/partial evidence")
    except BaseException:
        result["error"] = traceback.format_exc()
    finally:
        # Finish restoration even if another signal arrives during cleanup.
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)
        if loaded:
            result["module_unload"] = command(["rmmod", MODULE])
        removed = not CHILD.exists() and not Path("/sys/module", MODULE).exists()
        result["temporary_bus_removed"] = removed
        for dev, driver in reversed(result["unbound"]):
            try:
                require(removed, "temporary controller still owns pins; do not rebind competing drivers")
                Path("/sys/bus/platform/drivers", driver, "bind").write_text(dev)
                result["restore"].append(dict(device=dev, driver=Path("/sys/bus/platform/devices", dev, "driver").resolve().name))
            except BaseException:
                result["restore"].append(dict(device=dev, error=traceback.format_exc()))
        result["pins_after"] = pins()
        result["can_after"] = command(["ip", "-details", "-json", "link", "show", "can0"])
        result["uart6_getty"] = command(["systemctl", "is-active", "serial-getty@ttyS6"])
        result["restored"] = result.get("pins_before") == result["pins_after"] and not any("error" in r for r in result["restore"])
        result["passed"] = "error" not in result and removed and result["restored"]
        (args.output / "run.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: result[key] for key in ("passed", "restored", "temporary_bus_removed")}))
    return 0 if result["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", required=True, type=Path)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--odr-hz", type=int, choices=(200, 400), default=400)
    parser.add_argument("--expected-boot-sha256", default=BOOT_SHA256)
    parser.add_argument("--build-manifest", type=Path)
    args = parser.parse_args()
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
