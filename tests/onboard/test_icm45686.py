"""Packet integrity, clock-wrap handling and honest raw-IMU conversion."""
import csv
import json
from pathlib import Path
import struct
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "onboard/python"))
from icm45686 import decode_capture


def fixture_capture(path, *, count=50, tick_gap=False, invalid=False):
    path.mkdir()
    registers = {0x72: 0xe9, 0x10: 15, 0x1b: 0x38, 0x1c: 0x18,
                 0x1d: 0x9e, 0x21: 7, 0x22: 2, 0x23: 32, 0xa258: 0x61,
                 0xa267: 0, 0xa4ac: 0x81, 0xa583: 1}
    log = [dict(stage="configured", reg=k, value=v, rc=0) for k, v in registers.items()]
    log += [dict(stage="shutdown", reg=k, value=v, rc=0)
            for k, v in {0x10: 0, 0x21: 0, 0xa258: 0x60}.items()]
    (path / "registers.jsonl").write_text("".join(json.dumps(x) + "\n" for x in log))
    config = dict(schema="rm27.icm45686.diagnostic/1", sample_count=count,
                  odr_hz_requested=200, accel_fsr_g=4, gyro_fsr_dps=2000,
                  endianness=0, tick_nominal_ns=16000, frame_bytes=16,
                  raw_bytes=count*16, complete=True, fifo_full_status_observations=0)
    (path / "capture.json").write_text(json.dumps(config))
    keys = ("sequence", "host_read_start_ns", "host_read_end_ns", "header", "device_tick_u16",
            "ax_raw", "ay_raw", "az_raw", "gx_raw", "gy_raw", "gz_raw", "temp_raw", "startup", "valid")
    rows, raw, spi, ticks = [], bytearray(), [], 65000
    for i in range(count):
        if i:
            ticks += (312 if i % 2 else 313) * (2 if tick_gap and i == 30 else 1)
        gyro = -32768 if i < 15 or invalid and i == 30 else 16384
        values = (0x68, 0, 0, 8192, gyro, 0, 0, 60, ticks & 0xffff)
        packet = struct.pack("<BhhhhhhbH", *values)
        raw.extend(packet)
        start = 1000000000000 + i*5000000
        spi.append(dict(read=True, reg=0x14, length=16, rc=17,
                        start_monotonic_ns=start, end_monotonic_ns=start+100000,
                        rx="00" + packet.hex()))
        rows.append((i, start, start+100000, values[0], values[-1], *values[1:8],
                     int(i < 15), int(i >= 15 and gyro != -32768)))
    (path / "fifo.bin").write_bytes(raw)
    (path / "spi.jsonl").write_text("".join(json.dumps(x)+"\n" for x in spi))
    with (path / "samples.csv").open("w") as stream:
        writer = csv.writer(stream)
        writer.writerow(keys)
        writer.writerows(rows)
    return path


def test_wrap_units_and_unknowns_survive_bridge(tmp_path):
    samples, report = decode_capture(fixture_capture(tmp_path / "raw"), epoch="synthetic:boot:run")
    assert report["passed"] and report["counter_decreases_consistent_with_wrap"] == 1
    assert len(samples) == 35 and samples[0]["sequence"] == 15
    assert samples[0]["accel_xyz"] == [0, 0, 9.80665]
    assert samples[0]["gyro_xyz"][0] == pytest.approx(17.453292519943293)
    assert samples[0]["raw_tick_unwrapped"] > 65535
    assert samples[0]["timestamp"]["raw_value"] == samples[0]["raw_tick_unwrapped"]*16000
    assert samples[0]["timestamp"]["evidence_status"] == "CODE_SUPPORTED"
    assert samples[0]["timestamp"]["semantic"] != "ACQUISITION"
    assert samples[0]["saturation"] is None and not samples[0]["body_transform_valid"]
    assert report["physical_missing_sample_count"] is None
    assert not report["receipt_fit"]["mapping_valid"] and not report["calibration_valid"]


@pytest.mark.parametrize("damage", ["truncated", "csv", "spi", "configuration"])
def test_corrupted_chain_is_rejected(tmp_path, damage):
    path = fixture_capture(tmp_path / "raw")
    if damage == "truncated":
        (path / "fifo.bin").write_bytes((path / "fifo.bin").read_bytes()[:-1])
    elif damage == "csv":
        (path / "samples.csv").write_text((path / "samples.csv").read_text().replace(",8192,", ",8191,", 1))
    elif damage == "spi":
        (path / "spi.jsonl").write_text((path / "spi.jsonl").read_text().replace('"rc": 17', '"rc": -1', 1))
    else:
        (path / "registers.jsonl").write_text((path / "registers.jsonl").read_text().replace(
            '"reg": 27, "value": 56', '"reg": 27, "value": 40'))
    with pytest.raises(ValueError):
        decode_capture(path, epoch="synthetic")


def test_tick_gap_stays_visible_and_fails_diagnostic(tmp_path):
    samples, report = decode_capture(fixture_capture(tmp_path / "raw", tick_gap=True), epoch="synthetic")
    assert not report["passed"] and report["cadence_anomalies"] == 1
    assert samples[15]["timestamp"]["raw_value"] - samples[14]["timestamp"]["raw_value"] > 9000000
    assert report["physical_missing_sample_count"] is None


def test_invalid_after_startup_retained_and_excluded_from_si(tmp_path):
    samples, report = decode_capture(fixture_capture(tmp_path / "raw", invalid=True), epoch="synthetic")
    assert not report["passed"] and report["invalid_after_startup"] == 1
    assert all(s["sequence"] != 30 for s in samples)
    assert report["raw_samples"] == 50 and len(samples) == 34


def test_long_receipt_gap_cannot_be_unwrapped_as_single_rollover(tmp_path):
    path = fixture_capture(tmp_path / "raw")
    with (path / "samples.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    spi = [json.loads(s) for s in (path / "spi.jsonl").read_text().splitlines()]
    for row, io in zip(rows[30:], spi[30:]):
        for key in ("host_read_start_ns", "host_read_end_ns"):
            row[key] = str(int(row[key]) + 1200000000)
        io["start_monotonic_ns"] += 1200000000
        io["end_monotonic_ns"] += 1200000000
    with (path / "samples.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (path / "spi.jsonl").write_text("".join(json.dumps(s) + "\n" for s in spi))
    with pytest.raises(ValueError, match="ambiguous counter"):
        decode_capture(path, epoch="synthetic")
