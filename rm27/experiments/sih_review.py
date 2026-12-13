"""Offline SIH roundtrip necessary-condition check, independent of recipe decisions."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from rm27_exchange.validation import read_json


def residence(samples, start, stop, height, required_s):
    """Upper bound for home hold anywhere while armed, even including return.

    Never fills a gap. The 100 ms evidence limit follows the replay input bound.
    This check cannot certify the phase, continuous dynamics or a full mission.
    """
    if (not 0 < start < stop or
            any(type(x) not in (int, float) or not 0 < x < math.inf for x in (height, required_s))):
        raise ValueError("invalid time or profile")
    origin = prev = None
    since = [None, None]
    best = [0, 0]
    largest = count = 0
    for t, x, y, z in samples:
        if not all(map(math.isfinite, (x, y, z))) or prev is not None and t <= prev:
            raise ValueError("nonfinite or unordered positions")
        if prev is not None and t >= start and prev < stop:
            largest = max(largest, t - prev)
        prev = t
        if t < start:
            origin = (x, y, z)
            continue
        if t >= stop:
            continue
        if origin is None:
            raise ValueError("no pre-arm origin")
        count += 1
        vertical = abs(origin[2] - z - height) <= .15
        horizontal = math.hypot(x - origin[0], y - origin[1]) <= .15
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
    if [f for _, f in transitions] != [1, 2, 1] or ulog.dropouts:
        raise ValueError("not one complete armed interval")
    truth = ulog.get_dataset("vehicle_local_position_groundtruth").data
    if any(len(set(truth[k])) != 1 for k in ("xy_reset_counter", "z_reset_counter")):
        raise ValueError("origin changed")
    samples = zip(map(int, truth["timestamp"]), *(map(float, truth[k]) for k in "xyz"), strict=True)
    metrics = residence(samples, transitions[1][0], transitions[2][0], cfg["target_height_m"], cfg["hover_s"])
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
