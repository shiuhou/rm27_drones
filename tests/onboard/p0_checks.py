"""Exercise the production CLI, install list and package rejection paths."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

BUILD = Path(sys.argv.pop(1)).resolve()
CLI = Path(sys.argv.pop(1)).resolve()
ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/rk3576/onboard.json"
PACKAGER = ROOT / "deploy/rk3576/release.py"


class OnboardP0(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def run_from_scratch(self, *args):
        env = {key: value for key, value in os.environ.items()
               if key not in ("LD_LIBRARY_PATH", "PYTHONPATH", "LD_PRELOAD")}
        return subprocess.run(args, cwd=self.work, env=env, capture_output=True,
                              text=True, timeout=30)

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_version_matches_build_info(self):
        build = json.loads((BUILD / "build-info.json").read_text())["build"]
        version = self.assert_ok(self.run_from_scratch(CLI, "--version"))
        for field in ("version", "architecture", "revision", "source_sha256"):
            self.assertIn(build[field], version)

    def test_doctor_from_unrelated_directory(self):
        result = self.run_from_scratch(CLI, "doctor", "--config", CONFIG)
        stdout = self.assert_ok(result)
        self.assertIn("PASS config", stdout)
        self.assertIn("NOT_CONFIGURED", stdout)

    def test_bad_config_fails_closed(self):
        valid = CONFIG.read_bytes()
        cases = {
            "malformed": b"{",
            "trailing_data": valid + b"{}",
            "trailing_nul": valid + b"\0{}",
            "unsupported_schema": valid.replace(b": 1", b": 2"),
            "non_integer_schema": valid.replace(b": 1", b": 1.0"),
            "unknown_profile": valid.replace(b"rk3576_p0", b"rk_usb_sitl"),
            "transmitting_mode": valid.replace(b"receive_only", b"transmit"),
            "duplicate_key": valid.replace(b'"receive_only"', b'"transmit", "mavlink_mode": "receive_only"'),
            "extra_key": valid.replace(b"\n}", b', "port": 14550\n}'),
            "oversize": valid + b" " * 4096,
        }
        path = self.work / "invalid.json"
        for name, data in cases.items():
            with self.subTest(name=name):
                path.write_bytes(data)
                result = self.run_from_scratch(CLI, "doctor", "--config", path)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("FAIL doctor:", result.stderr)

    def test_missing_config_and_usage_exit_statuses(self):
        for path in (self.work, self.work / "missing.json"):
            with self.subTest(path=path):
                result = self.run_from_scratch(CLI, "doctor", "--config", path)
                self.assertEqual(result.returncode, 1)
                self.assertIn(str(path), result.stderr)
        result = self.run_from_scratch(CLI, "doctor", "--config")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)

    def test_cmake_stage_runs_through_current_symlink(self):
        release = self.work / "releases" / "fixture"
        self.assert_ok(self.run_from_scratch("cmake", "--install", BUILD, "--prefix", release,
                                            "--component", "Runtime"))
        self.assertEqual({p.relative_to(release).as_posix() for p in release.rglob("*") if p.is_file()},
                         {"bin/rm27-onboard", "configs/onboard.json"})
        current = self.work / "current"
        current.symlink_to("releases/fixture")
        cli = current / "bin/rm27-onboard"
        self.assert_ok(self.run_from_scratch(cli, "doctor"))
        (release / "configs/onboard.json").unlink()
        result = self.run_from_scratch(cli, "doctor")
        self.assertEqual(result.returncode, 1)
        self.assertIn(str(release / "configs/onboard.json"), result.stderr)

    @unittest.skipIf(os.uname().machine in ("aarch64", "arm64"), "requires non-ARM64 host")
    def test_host_elf_rejected_for_rk3576_package(self):
        destination = self.work / "should-not-stage"
        result = self.run_from_scratch(sys.executable, PACKAGER, "package", "--build", BUILD,
                                       "--out", destination)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ARM64 package requires", result.stderr)
        self.assertFalse(destination.exists())

    def test_archive_rejects_path_traversal(self):
        # Exercise the same decoder used by install even on a non-ARM64 host.
        sys.path.insert(0, str(PACKAGER.parent))
        self.addCleanup(sys.path.pop, 0)
        from release import read_package

        archive_path = self.work / "invalid.tar.gz"
        with tarfile.open(archive_path, "w:gz") as archive:
            archive.addfile(tarfile.TarInfo("../outside"))
        with self.assertRaisesRegex(ValueError, "invalid P0 package entry"):
            read_package(archive_path)


if __name__ == "__main__":
    unittest.main()
