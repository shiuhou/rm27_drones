"""Read-only timeline and estimator diagnostics for position traces."""
from itertools import groupby
import json
import math
from pathlib import Path
from struct import error as StructError
import time

from .mission_log import sha256, verify

_RUN_VERIFIED = "run hashes verified"


def location(run):
    path = Path(run)
    return next((path/name for name in ("mission", "rk1") if (path/name).is_dir()), path)


def integrity(run):
    run, folder = Path(run), location(run)
    required = ["config.json", "trace.jsonl", "summary.json"]
    if folder == run/"mission" and verify(run, ["summary.json", *("mission/" + name for name in required)]):
        return _RUN_VERIFIED
    if verify(folder, required):
        return "mission hashes verified"
    return "no manifest"


def read_config(run):
    folder = location(run)
    path = folder/"config.json"
    if (folder/"sources.json").is_file():
        expected = json.loads((folder/"sources.json").read_text()).get("config.json")
        if expected is not None and sha256(path) != expected:
            raise ValueError("recorded configuration changed")
    return json.loads(path.read_text())


def read_summary(run):
    """Prefer an independent outer assessment over a nested workflow result."""
    path = Path(run)/"summary.json"
    if not path.is_file():
        path = location(run)/"summary.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or any(key in data and type(data[key]) is not bool
                                       for key in ("passed", "mission_completed")):
        raise ValueError("invalid run summary")
    return data


def _logged_modes(run):
    """Read only a unique ULog covered by the verified outer manifest."""
    files = [name for name in json.loads((run/"manifest.json").read_text()) if name.endswith(".ulg")]
    if len(files) != 1:
        return None, None
    try:
        from pyulog import ULog
        from rm27.experiments.sih_review import armed_navigation
    except ImportError:
        return "ULog reader unavailable", None
    try:
        native = ULog(str(run/files[0]), message_name_filter_list=["vehicle_status"])
        if native.file_corruption or native.dropouts:
            return "incomplete ULog", None
        modes, failsafe = armed_navigation(native)
    except (KeyError, IndexError, ValueError, TypeError, StructError):
        return "incomplete ULog", None
    if not modes:
        return "no armed samples", None
    labels = {12: "DESCEND", 14: "OFFBOARD", 18: "AUTO_LAND"}
    return " → ".join(labels.get(n, str(n)) for n in modes), failsafe


def config_diff(left, right):
    """Show only the settings that changed, down to individual action fields."""
    def flatten(obj, prefix=""):
        if isinstance(obj, (dict, list)):
            items = obj.items() if isinstance(obj, dict) else enumerate(obj)
            for key, value in items:
                yield from flatten(value, f"{prefix}{key}.")
        else:
            yield prefix.rstrip("."), json.dumps(obj, ensure_ascii=False)
    a, b = (dict(flatten(read_config(p))) for p in (left, right))
    for key in sorted(a.keys() | b.keys()):
        if a.get(key) != b.get(key):
            yield key, a.get(key, "—"), b.get(key, "—")


def rows(run, follow=False):
    folder = location(run)
    if follow:
        # The SIH process creates mission/ after the 20 s estimator warmup.
        deadline = time.monotonic() + 30
        while not (folder/"trace.jsonl").is_file():
            if (Path(run)/"summary.json").exists() or time.monotonic() >= deadline:
                raise FileNotFoundError(f"no trace available in {run}")
            time.sleep(.1)
            folder = location(run)
    with (folder/"trace.jsonl").open() as stream:
        while True:
            cursor = stream.tell()
            line = stream.readline()
            if follow and not line.endswith("\n") and not (folder/"summary.json").exists():
                stream.seek(cursor)
                time.sleep(.1)
                continue
            if not line:
                return
            row = json.loads(line)
            if not isinstance(row, dict) or type(row.get("t")) not in (int, float) or not math.isfinite(row["t"]):
                raise ValueError("invalid trace row")
            yield row


def phase(row):
    return (row.get("subphase") or row["phase"]) if row["phase"] in ("HOVER_POSITION", "RECIPE") else row["phase"]


def timeline(run, follow=False):
    last_event, last_print, since = None, -math.inf, 0.
    for r in rows(run, follow):
        detail = r.get("reason") or r.get("waiting") or ""
        event = phase(r), r.get("mode"), r.get("armed"), r.get("flow_healthy_in_flight"), detail
        if event != last_event:
            since = r["t"]
        if event != last_event or r["t"]-last_print >= 1:
            pos = r.get("pos_ned")
            ground = r.get("ground_z")
            height = f'{ground-pos[2]:.2f}m' if pos and ground is not None else "?"
            flow = {True: "OK", False: "失效", None: "?"}[event[3]]
            armed = {True: "已解鎖", False: "未解鎖", None: "?"}[event[2]]
            battery = f'{r["batt_v"]:.2f}V' if r.get("batt_v") is not None else "?"
            if r.get("waiting") and not r.get("reason"):
                detail += f' {r["t"]-since:.1f}s'
            yield f'{r["t"]:6.2f}s {event[0]:18} {event[1] or "?"} {armed} h={height} flow={flow} {battery} {detail}'.rstrip()
            last_event, last_print = event, r["t"]


def metrics(run):
    """Estimates only. A trace-level observation cannot qualify physical tracking."""
    run = Path(run)
    evidence = integrity(run)
    modes, failsafe = _logged_modes(run) if evidence == _RUN_VERIFIED else (None, None)
    raw = list(rows(run))
    if not raw or any(b["t"] <= a["t"] for a, b in zip(raw, raw[1:])):
        raise ValueError("empty or unordered trace")
    summary = read_summary(run)
    if not summary:
        raise ValueError("missing run summary")
    legs = []
    for name, part in groupby(raw, key=phase):
        block = list(part)
        end = block[-1]["t"]
        tracked = [r for r in block if r.get("pos_ned") and r.get("target_ned")]
        errors = [math.dist(r["pos_ned"][:2], r["target_ned"][:2]) for r in tracked]
        legs.append(dict(phase=name, from_s=block[0]["t"], last_s=end, rows=len(block),
                         samples=len(tracked), peak_xy_error_m=max(errors, default=None)))
    for leg, after in zip(legs, legs[1:]):
        leg["last_s"] = after["from_s"]
    tracked_legs = [leg for leg in legs if leg["samples"]]
    worst = max(tracked_legs, key=lambda leg: leg["peak_xy_error_m"], default={})
    hold_errors = [leg["peak_xy_error_m"] for leg in tracked_legs if leg["phase"].startswith("HOLD")]
    active = [r for r in raw if r.get("recipe_record")]
    initial = (active[0]["recipe_record"]["input"]["home_ned"] if active else None)
    flow = [r for r in active if type(r.get("flow_healthy_in_flight")) is bool]
    gap = max((b["t"]-a["t"] for a,b in zip(raw, raw[1:])), default=None)
    first = next((r for r in active if r["recipe_record"]["input"]["advance"]), None)
    # SIH enters the recipe only after the separate CLIMB phase.
    rise = [r for r in raw if initial and r.get("pos_ned") and (first is None or r["t"] <= first["t"])
            and (r.get("recipe_record") or r["phase"] == "CLIMB")]
    heights = [initial[2]-r["pos_ned"][2] for r in rise]
    # A missing velocity mask is different from a zero feedforward.
    speeds = [(r.get("last_output") or {}).get("velocity_ned") for r in rise]
    deltas = [abs(a[2]-b[2]) for a,b in zip(speeds, speeds[1:]) if a and b]
    peak, sag = -math.inf, 0.
    for value in heights:
        peak = max(peak, value)
        sag = max(sag, peak-value)
    truth = summary.get("truth_motion", {})
    land = next((r["t"] for r in raw if r["phase"] == "LAND"), None)
    last = raw[-1]
    confirmed = last["phase"] == "DONE" and last.get("landed_disarmed") is True and last.get("armed") is False
    holds = summary.get("truth_hold_s") or {name: h["joint_s"] for name, h in summary.get("truth_holds", {}).items()}
    return dict(verification=summary.get("verification", "onboard trace"), evidence=evidence,
                passed=summary.get("passed", summary.get("mission_completed")), reason=summary.get("reason"),
                px4_armed_modes=modes, px4_failsafe=failsafe,
                elapsed_s=raw[-1]["t"]-raw[0]["t"], max_gap_ms=gap*1000 if gap else None,
                max_sensor_gap_ms=summary.get("max_sensor_gap_ms"),
                max_range_fusion_age_ms=summary.get("max_range_fusion_age_ms"),
                initial_wait_s=first["t"]-rise[0]["t"] if first and rise else None,
                peak_xy_error_m=worst.get("peak_xy_error_m"), peak_xy_phase=worst.get("phase"),
                peak_hold_xy_error_m=max(hold_errors, default=None),
                ascent_xy_drift_m=max((math.dist(initial[:2], r["pos_ned"][:2]) for r in rise), default=None),
                ascent_sag_m=sag if heights else None, peak_ff_delta_m_s=max(deltas, default=None),
                ff_withdrawals=sum(bool(a and not b) for a,b in zip(speeds,speeds[1:])) if any(speeds) else None,
                unhealthy_flow_samples=sum(not r["flow_healthy_in_flight"] for r in flow) if flow else None,
                truth_hold_s=holds or None, truth_ascent_drift_m=truth.get("ascent_xy_drift_m"),
                truth_turn_error_deg=truth.get("turn_error_deg") or None,
                arm_to_lift_s=truth.get("arm_to_lift_s"), descent_s=truth.get("descent_s"),
                contact_to_disarm_s=truth.get("contact_to_disarm_s"),
                land_to_disarm_s=truth.get("land_to_disarm_s"),
                land_to_confirmation_s=last["t"]-land if land is not None and confirmed else None,
                phases=legs)
