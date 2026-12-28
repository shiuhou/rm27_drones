"""Offline checks of sampled SIH truth, independent of recipe decisions."""
import argparse
import hashlib
import json
import math
from itertools import groupby, pairwise
from pathlib import Path

from rm27_exchange.validation import read_json


def residence(samples, start, stop, height, required_s, *, window=None, north=0., east=0.):
    """Longest joint hold relative to the last unarmed sample, optionally in one window.

    Never fills a gap. The 100 ms evidence limit follows the replay input bound.
    This check cannot certify the phase, continuous dynamics or a full mission.
    """
    if (not 0 < start < stop or
            any(type(x) not in (int, float) or not 0 < x < math.inf for x in (height, required_s))):
        raise ValueError("invalid time or profile")
    left, right = window or (start, stop)
    if not start <= left < right <= stop:
        raise ValueError("window outside armed interval")
    origin = prev = None
    since = [None, None]
    best = [0, 0]
    largest = count = 0
    for t, x, y, z in samples:
        if type(t) is not int or not all(map(math.isfinite, (x, y, z))) or prev is not None and t <= prev:
            raise ValueError("nonfinite or unordered positions")
        if prev is not None and t >= start and prev < stop:
            largest = max(largest, t - prev)
        prev = t
        if t < start:
            origin = (x, y, z)
            continue
        if not left <= t < right:
            continue
        if origin is None:
            raise ValueError("no pre-arm origin")
        count += 1
        vertical = abs(origin[2] - z - height) <= .15
        horizontal = math.hypot(x - origin[0] - north, y - origin[1] - east) <= .15
        for i, eligible in enumerate((vertical, vertical and horizontal)):
            if not eligible:
                since[i] = None
            elif since[i] is None:
                since[i] = t
            else:
                best[i] = max(best[i], t - since[i])
    if not count or prev < stop or largest > 100_000:
        raise ValueError("incomplete sample window")
    return dict(samples=count, max_gap_ms=largest / 1000, height_only_s=best[0] / 1e6,
                joint_s=best[1] / 1e6, required_s=required_s,
                sampled_home_requirement="MET" if best[1] >= 1e6 * required_s else "FAIL")


def roundtrip_holds(samples, start, stop, rows, home):
    """Check the three stationary HOLD phases in the physical takeoff frame (zero yaw)."""
    samples = list(samples)
    targets = [(home[0] + dx, home[1], home[2] - .6) for dx in (0., 1.2, 0.)]
    windows = []
    begin = None
    previous = -1
    for row in rows:
        stamp = row["position_time_boot_ms"]
        if type(stamp) is not int or stamp < previous:
            raise ValueError("invalid SIH trace clock")
        previous = stamp
        if row["phase"] == "RECIPE" and row["subphase"].startswith("HOLD_"):
            if len(windows) >= 3 or not math.dist(row["target_ned"], targets[len(windows)]) <= 1e-6:
                raise ValueError("unexpected hold target")
            if begin is None:
                begin = stamp * 1000
        elif begin is not None:
            windows.append((begin, stamp * 1000))
            begin = None
        if row["phase"] == "LAND":
            break
    else:
        raise ValueError("missing landing")
    if len(windows) != 3:
        raise ValueError("missing hold")
    durations = {}
    for name, north, window in zip(("home", "remote", "return"), (0., 1.2, 0.), windows, strict=True):
        result = residence(samples, start, stop, .6, 3., window=window, north=north)
        durations[name] = result["joint_s"]
    return durations


def armed_interval(ulog):
    """Require a single complete PX4 arm cycle with no log dropouts."""
    status = ulog.get_dataset("vehicle_status").data
    transitions = []
    # Event publications can share one simulation tick. Preserve log order.
    # Position samples, in contrast, must be strictly increasing.
    equal_status_timestamps = 0
    last = -1
    for t, flag in zip(status["timestamp"], status["arming_state"], strict=True):
        if int(t) < last:
            raise ValueError("unordered status")
        equal_status_timestamps += int(int(t) == last)
        last = int(t)
        if not transitions or transitions[-1][1] != flag:
            transitions.append((last, int(flag)))
    if [f for _, f in transitions] != [1, 2, 1] or ulog.dropouts or getattr(ulog, "file_corruption", False):
        raise ValueError("not one complete armed interval")
    return transitions[1][0], transitions[2][0], equal_status_timestamps


def sensor_gaps(ulog, start, stop):
    """SIH only. Check each publication interval intersecting the armed window."""
    # PX4 v1.17 EKF/common.h maximum baro and GNSS intervals, and
    # VehicleMagnetometer.cpp's shorter 300 ms voter timeout.
    limits_ms = {"vehicle_air_data": 200, "vehicle_gps_position": 500, "vehicle_magnetometer": 300}
    gaps = {}
    for name in limits_ms:
        times = list(map(int, ulog.get_dataset(name).data["timestamp"]))
        if not times or any(t < prev for prev, t in pairwise(times)):
            raise ValueError(f"missing or unordered {name}")
        if times[0] > start:
            times.insert(0, start)
        if times[-1] < stop:
            times.append(stop)
        gaps[name] = max(b-a for a,b in pairwise(times) if b > start and a < stop)/1000
    return gaps, [key for key in limits_ms if gaps[key] > limits_ms[key]]


def range_fusion_age(ulog, start, rows):
    """Largest observed time since an EKF range update, in ms, before and after first HOLD."""
    hold = next(r["position_time_boot_ms"] for r in rows if r["phase"] == "RECIPE"
                and r["subphase"].startswith("HOLD_")) * 1000
    land = next(r["position_time_boot_ms"] for r in rows if r["phase"] == "LAND") * 1000
    data = ulog.get_dataset("estimator_aid_src_rng_hgt").data
    ages = {"launch": [], "route": []}
    previous = 0
    for published, fused in zip(data["timestamp"], data["time_last_fuse"], strict=True):
        published, fused = int(published), int(fused)
        if not start <= published < land:
            continue
        if not previous <= fused <= published:
            raise ValueError("invalid range fusion clock")
        previous = fused
        ages["launch" if published < hold else "route"].append((published - fused) / 1000 if fused else None)
    return {phase: max(values) if values and None not in values else None for phase, values in ages.items()}


def flight_samples(ulog):
    """Use a single complete arm cycle with uninterrupted ground truth."""
    start, stop, equal_status_timestamps = armed_interval(ulog)
    truth = ulog.get_dataset("vehicle_local_position_groundtruth").data
    if any(len(set(truth[k])) != 1 for k in ("xy_reset_counter", "z_reset_counter")):
        raise ValueError("origin changed")
    samples = zip(map(int, truth["timestamp"]), *(map(float, truth[k]) for k in "xyz"), strict=True)
    return list(samples), start, stop, equal_status_timestamps


def armed_navigation(ulog):
    """Keep Commander event order even if a mode switch falls between heartbeats."""
    status = ulog.get_dataset("vehicle_status").data
    mask = status["arming_state"] == 2
    modes = [mode for mode, _ in groupby(status["nav_state"][mask])]
    return modes, any(status["failsafe"][mask])


def check_flight_modes(ulog, start, stop):
    """Verify PX4 ownership and touchdown from the native log, not the probe mode label."""
    def armed_data(topic):
        data = ulog.get_dataset(topic).data
        return data, (data["timestamp"] >= start) & (data["timestamp"] < stop)

    modes, failsafe = armed_navigation(ulog)
    if modes != [14, 18] or failsafe:  # OFFBOARD -> AUTO_LAND
        raise ValueError("unexpected PX4 mode or failsafe")
    local, mask = armed_data("vehicle_local_position")
    if (not all(local["xy_valid"][mask]) or not all(local["z_valid"][mask])
            or any(len(set(local[k][mask])) != 1 for k in ("xy_reset_counter", "z_reset_counter"))):
        raise ValueError("invalid or reset position estimate")
    land, mask = armed_data("vehicle_land_detected")
    states = [bool(value) for value, _ in groupby(land["landed"][mask])]
    if states not in ([True, False, True], [False, True]):
        raise ValueError("missing or interrupted flight")


def review(folder):
    from pyulog import ULog

    folder = Path(folder).resolve()
    pins = read_json(folder / "manifest.json")
    required = {"mission/config.json", "mission/summary.json", "mission/trace.jsonl", "probe_source.py"}
    if not required.issubset(pins):
        raise ValueError("missing mission identities")
    for name, sha in pins.items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError(f"invalid artifact {name}")
    log, = [name for name in pins if name.endswith(".ulg")]
    cfg = read_json(folder / "mission/config.json")
    summary = read_json(folder / "mission/summary.json")
    if (cfg["recipe"] != "roundtrip" or type(summary["passed"]) is not bool
            or not summary["verification"].startswith("PX4 SIH")):
        raise ValueError("not a recorded SIH roundtrip")
    ulog = ULog(str(folder / log))
    samples, start, stop, equal_status_timestamps = flight_samples(ulog)
    metrics = residence(samples, start, stop, cfg["target_height_m"], cfg["hover_s"])
    return dict(run=folder.name, ulog_sha256=pins[log], workflow_reported=summary["passed"],
                equal_status_timestamps=equal_status_timestamps, **metrics,
                full_task="FAIL" if metrics["sampled_home_requirement"] == "FAIL" else "UNKNOWN")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="+", type=Path)
    code = 0
    for source in parser.parse_args().folder:
        try:
            result = review(source)
            if result["full_task"] == "FAIL":
                code = max(code, 1)
        except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError) as error:
            result = dict(run=source.name, evidence="BLOCKED", full_task="UNKNOWN", reason=str(error))
            code = 2
        print(json.dumps(result, allow_nan=False))
    raise SystemExit(code)
