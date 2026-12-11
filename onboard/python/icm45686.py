"""Decode the bounded ICM-45686 diagnostic into the existing VIO IMU schema.

Preserves original bytes, rejects mismatched CSV/configuration, and never
qualifies acquisition timing, physical stationarity, calibration or body axes.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics
import struct


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def decode_capture(source, *, epoch):
    source = Path(source)
    require(bool(epoch) and epoch != "UNKNOWN", "explicit capture epoch required")
    names = ("capture.json", "fifo.bin", "samples.csv", "registers.jsonl", "spi.jsonl")
    hashes = {name: file_hash(source / name) for name in names}
    config = json.loads((source / "capture.json").read_text())
    require(config["schema"] == "rm27.icm45686.diagnostic/1", "unsupported capture schema")
    require(config["sample_count"] <= 24000, "capture exceeds sample bound")
    require((source / "fifo.bin").stat().st_size == config["sample_count"] * 16,
            "truncated or extra FIFO bytes")
    require((source / "samples.csv").stat().st_size <= 8 * 1024 * 1024, "CSV exceeds bound")
    raw = (source / "fifo.bin").read_bytes()
    registers = {}
    for line in (source / "registers.jsonl").read_text().splitlines():
        entry = json.loads(line)
        require(entry["rc"] == 0, "register read failed")
        registers.setdefault(entry["stage"], {})[entry["reg"]] = entry["value"]
    configured = registers["configured"]
    odr = config["odr_hz_requested"]
    require(odr in (200, 400), "unsupported diagnostic ODR")
    odr_bits = 8 if odr == 200 else 7
    expected = {0x72: 0xe9, 0x10: 0x0f, 0x1b: 0x30 | odr_bits,
                0x1c: 0x10 | odr_bits, 0x1d: 0x9e, 0x21: 7, 0x22: 2,
                0x23: 0x20, 0xa258: 0x61, 0xa267: 0,
                0xa4ac: 0x81, 0xa583: 1}
    require(all(configured.get(k) == v for k, v in expected.items()),
            "actual configuration does not support counts/SI or timestamp conversion")
    require(config["accel_fsr_g"] == 4 and config["gyro_fsr_dps"] == 2000
            and config["endianness"] == 0 and config["tick_nominal_ns"] == 16000
            and config["frame_bytes"] == 16 and config["raw_bytes"] == len(raw),
            "capture metadata/configuration mismatch")
    with (source / "samples.csv").open() as stream:
        rows = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(stream)]
    require(len(rows) == config["sample_count"] and len(rows) >= 2, "sample count mismatch")
    require((source / "spi.jsonl").stat().st_size <= 9 * 1024 * 1024, "SPI log exceeds bound")
    fifo_index = 0
    with (source / "spi.jsonl").open() as stream:
        for line in stream:
            io = json.loads(line)
            require(io["rc"] == io["length"] + 1, "failed SPI transaction")
            if io["read"] and io["reg"] == 0x14:
                require(io["length"] == 16 and fifo_index < len(rows), "unexpected FIFO read size/count")
                packet = bytes.fromhex(io["rx"])[1:]
                require(packet == raw[fifo_index*16:(fifo_index+1)*16], "FIFO/SPI evidence mismatch")
                row = rows[fifo_index]
                require((io["start_monotonic_ns"], io["end_monotonic_ns"]) ==
                        (row["host_read_start_ns"], row["host_read_end_ns"]), "SPI/CSV receipt mismatch")
                fifo_index += 1
    require(fifo_index == len(rows), "missing FIFO transfer evidence")
    samples, tick_deltas, host_deltas, transfer_ns = [], [], [], []
    tick_unwrapped, wraps, invalid_after_startup, rail_hits = 0, 0, 0, 0
    previous = None
    for index, row in enumerate(rows):
        values = struct.unpack_from("<BhhhhhhbH", raw, index * 16)
        keys = ("header", "ax_raw", "ay_raw", "az_raw", "gx_raw", "gy_raw", "gz_raw",
                "temp_raw", "device_tick_u16")
        require(tuple(row[k] for k in keys) == values, "FIFO/CSV mismatch at record " + str(index))
        require(row["sequence"] == index, "capture sequence reordered or missing")
        require(row["host_read_start_ns"] <= row["host_read_end_ns"], "negative transfer time")
        if previous is None:
            tick_unwrapped = row["device_tick_u16"]
        else:
            delta = (row["device_tick_u16"] - previous["device_tick_u16"]) & 0xffff
            host_delta = row["host_read_start_ns"] - previous["host_read_start_ns"]
            # Long gaps/resets need another epoch or separate clock evidence.
            require(0 < delta < 32768 and 0 < host_delta < 250000000,
                    "ambiguous counter wrap/reset or nonmonotonic host receipt")
            tick_deltas.append(delta)
            host_deltas.append(host_delta)
            wraps += row["device_tick_u16"] < previous["device_tick_u16"]
            tick_unwrapped += delta
        transfer_ns.append(row["host_read_end_ns"] - row["host_read_start_ns"])
        startup = index < 70000 // (1000000 // odr) + 1
        valid = not startup and row["header"] == 0x68 and -32768 not in values[1:7]
        require(bool(row["startup"]) == startup and bool(row["valid"]) == valid,
                "validity mismatch with preserved packet")
        if not startup and not valid:
            invalid_after_startup += 1
        rail_hits += sum(abs(v) >= 32767 for v in values[1:7] if v != -32768)
        if valid:
            samples.append(dict(
                schema_version=1, sequence=index, measurement_kind="RAW_IMU",
                device_id="rk1:ICM45686:SPI3_M0:CS0", capture_epoch=epoch,
                timestamp=dict(raw_value=tick_unwrapped * 16000, unit="ns",
                               clock_domain="icm45686:" + epoch,
                               semantic="DEVICE_FIFO_COUNTER", evidence_status="CODE_SUPPORTED"),
                gyro_unit="rad/s", gyro_xyz=[v * 2000 / 32768 * math.pi / 180 for v in values[4:7]],
                accel_unit="m/s^2", accel_xyz=[v * 4 / 32768 * 9.80665 for v in values[1:4]],
                saturation=None, raw_device_tick_u16=row["device_tick_u16"],
                raw_tick_unwrapped=tick_unwrapped,
                raw_accel_xyz=list(values[1:4]), raw_gyro_xyz=list(values[4:7]),
                host_read_start_ns=row["host_read_start_ns"], host_read_end_ns=row["host_read_end_ns"],
                host_clock="CLOCK_MONOTONIC", body_transform_valid=False,
            ))
        previous = row
    require(len(samples) >= 2, "fewer than two valid samples")
    expected_ticks = 1000000000 / odr / 16000
    cadence_anomalies = sum(abs(d - expected_ticks) > 1 for d in tick_deltas)
    source_span = sum(tick_deltas) * 16000
    host_span = rows[-1]["host_read_start_ns"] - rows[0]["host_read_start_ns"]
    device_seconds = [s["timestamp"]["raw_value"] / 1e9 for s in samples]
    x = [t - device_seconds[0] for t in device_seconds]
    y0 = samples[0]["host_read_end_ns"]
    y = [(s["host_read_end_ns"] - y0) / 1e9 for s in samples]
    mx, my = statistics.mean(x), statistics.mean(y)
    slope = sum((a-mx)*(b-my) for a, b in zip(x, y)) / sum((a-mx)**2 for a in x)
    residuals = [b - (my + slope*(a-mx)) for a, b in zip(x, y)]
    vectors = [s["gyro_xyz"] + s["accel_xyz"] for s in samples]
    mean = [statistics.mean(v[i] for v in vectors) for i in range(6)]
    std = [statistics.stdev(v[i] for v in vectors) for i in range(6)]
    shutdown = registers["shutdown"]
    stopped = shutdown[0x10] == 0 and shutdown[0x21] == 0 and not (shutdown[0xa258] & 1)
    report = dict(
        schema="rm27.icm45686.diagnostic-audit/1", capture_epoch=epoch,
        passed=bool(config["complete"] and stopped and invalid_after_startup == 0
                    and cadence_anomalies == 0 and config["fifo_full_status_observations"] == 0),
        scope="real V0 IMU diagnostic; not platform/VIO/calibration acceptance",
        source_hashes=hashes, raw_samples=len(rows), exported_valid_samples=len(samples),
        excluded_startup_samples=sum(r["startup"] for r in rows),
        invalid_after_startup=invalid_after_startup, sensor_shutdown_verified=stopped,
        counter_decreases_consistent_with_wrap=wraps,
        counter_wrap_method="modulo 65536; adjacent host reads <250ms; diagnostic continuity only",
        min_tick_delta=min(tick_deltas), max_tick_delta=max(tick_deltas),
        cadence_anomalies=cadence_anomalies, physical_missing_sample_count=None,
        record_sequence_semantics="recorder counter, not hardware sample counter",
        nominal_device_timestamp_rate_hz=(len(rows)-1)*1e9/source_span,
        observed_delivery_rate_host_hz=(len(rows)-1)*1e9/host_span,
        device_tick_nominal_ns=16000, gyro_mean_rad_s=mean[:3], accel_mean_m_s2=mean[3:],
        gyro_sample_std_rad_s=std[:3], accel_sample_std_m_s2=std[3:],
        mean_accel_norm_m_s2=statistics.mean(math.sqrt(sum(v*v for v in s["accel_xyz"])) for s in samples),
        raw_rail_observations=rail_hits, hardware_saturation_status="UNKNOWN",
        max_host_read_interval_ms=max(host_deltas)/1e6,
        max_spi_fifo_transfer_us=max(transfer_ns)/1000,
        receipt_fit=dict(host_seconds_per_nominal_device_second=slope,
                         residual_peak_to_peak_us=(max(residuals)-min(residuals))*1e6,
                         mapping_valid=False, uncertainty_bound_ns=None,
                         limits="descriptive fit to receipts; FIFO/poll/filter latency and oscillator tolerance unqualified"),
        stationarity="NOT_OPERATOR_CONFIRMED", noise_calibration="NOT_RUN",
        body_axes="UNKNOWN", camera_imu_mapping="BLOCKED_CAMERA_PAUSED",
        calibration_valid=False, acquisition_clock_qualified=False,
        conversion="readback +/-4g, +/-2000 deg/s; raw/32768; standard g=9.80665; no bias/rotation",
    )
    require(hashes == {name: file_hash(source/name) for name in names}, "capture changed during audit")
    return samples, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--epoch", required=True, help="boot UUID plus unique capture ID")
    args = parser.parse_args()
    samples, report = decode_capture(args.source, epoch=args.epoch)
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output / "raw_imu.jsonl").open("x") as stream:
        for sample in samples:
            stream.write(json.dumps(sample, allow_nan=False) + "\n")
    report["export_sha256"] = file_hash(args.output / "raw_imu.jsonl")
    (args.output / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps({k: report[k] for k in ("passed", "raw_samples", "exported_valid_samples",
          "counter_decreases_consistent_with_wrap", "observed_delivery_rate_host_hz")}))


if __name__ == "__main__":
    main()
