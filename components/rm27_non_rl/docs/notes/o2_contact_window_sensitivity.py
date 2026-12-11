#!/usr/bin/env python3
"""Offline contact-window sensitivity map for the NR-0/O2 checkpoint.

This module consumes saved native *evaluation* records only.  It never feeds a
perturbation to a controller, never reads the native ``truth`` fields, and
never reruns physics.  Normal position offsets are converted to an equivalent
event-time shift using the recorded first-contact normal speed.  This is a
diagnostic local linearization, not a swept-volume or reachability result.

The native adapter streams used here intentionally have no registered contact
patch frame/half-size and the PX4 raw-information age is unknown.  Tangential
position and formal estimator-freshness conclusions therefore remain
``BLOCKED``/``UNKNOWN`` instead of being inferred from the aircraft trace.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Any


DEFAULT_RUN = Path(
    "components/rm27_non_rl/.agents/runs/"
    "n1_long_fc1_px4_response_01/state_path"
)
CASES = {
    "success_adapter_02": "contact_m5_native_adapter_02",
    "failed_continuation_lease_03": "contact_m5_native_lease_03",
}

THRESHOLDS = {
    "normal_speed_max_m_s": 0.4,
    "tangent_speed_max_m_s": 0.25,
    "attitude_error_max_deg": 18.0,
    "surface_normal_error_max_deg": 20.0,
    "measurement_freshness_max_s": 0.2,
}


def _read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _first_contact_records(contacts: list[dict[str, Any]]) -> tuple[float, list[dict[str, Any]]]:
    """Return the earliest designated contact-pad event and its records.

    The native stream names the intended rear contact pad
    ``contact_rear_000``.  Aircraft-part membership is deliberately not used
    as a failure predicate; it only selects the event whose metrics describe
    the intended contact attempt.
    """

    events = []
    for event in contacts:
        records = [
            record
            for record in event.get("records", ())
            if record.get("aircraft") == "contact_rear_000"
        ]
        if records:
            events.append((float(event["time_s"]), records))
    if not events:
        raise ValueError("no designated contact_rear_000 event in contacts.json")
    return min(events, key=lambda item: item[0])


def _metric_max(records: list[dict[str, Any]], key: str) -> float:
    values = [float(record[key]) for record in records if record.get(key) is not None]
    if not values:
        raise ValueError(f"missing metric {key}")
    return max(values)


def _metric_min(records: list[dict[str, Any]], key: str) -> float:
    values = [float(record[key]) for record in records if record.get(key) is not None]
    if not values:
        raise ValueError(f"missing metric {key}")
    return min(values)


def _case(run_root: Path, case_id: str, directory: str) -> dict[str, Any]:
    path = run_root / directory / "path_inverse"
    contacts = _read_json(path / "contacts.json")
    intervals = _read_jsonl_gz(path / "contact_intervals.jsonl.gz")
    summary = _read_json(path / "summary.json")
    outcome = _read_json(path / "contact_outcome.json")
    first_time, first_records = _first_contact_records(contacts)
    active = [row for row in intervals if row.get("active_contact")]
    if not active:
        raise ValueError(f"{case_id}: contact interval stream has no active rows")
    stream = intervals[0]
    window_start = min(float(row["interval_start_s"]) for row in active)
    window_end = max(float(row["interval_end_s"]) for row in active)
    first = {
        "normal_speed_m_s": _metric_max(first_records, "normal_speed_m_s"),
        "tangent_speed_m_s": _metric_max(first_records, "tangent_speed_m_s"),
        "attitude_error_deg": _metric_max(first_records, "attitude_error_deg"),
        "surface_normal_error_deg": _metric_max(first_records, "surface_normal_error_deg"),
        "normal_speed_min_m_s": _metric_min(first_records, "normal_speed_m_s"),
    }
    model = summary.get("model", {})
    identity = {
        "source": summary.get("source"),
        "scene_sha256": model.get("scene_sha256"),
        "mass_kg": model.get("mass_kg"),
        "mujoco": model.get("mujoco"),
        "estimator": model.get("estimator"),
        "profile": outcome.get("profile"),
        "frame_id": stream.get("frame_id"),
        "clock_id": stream.get("clock_id"),
        "clearance_scope": stream.get("clearance_scope"),
        "clearance_metric": stream.get("clearance_metric"),
        "stream_sha256": _sha256(path / "contact_intervals.jsonl.gz"),
        "truth_for_control": summary.get("truth_for_control", False),
        "formal_authority": outcome.get("formal_authority", False),
    }
    return {
        "case_id": case_id,
        "directory": directory,
        "path": str(path),
        "first_contact_s": first_time,
        "contact_window_start_s": window_start,
        "contact_window_end_s": window_end,
        "contact_window_width_ms": 1000.0 * (window_end - window_start),
        "first": first,
        "identity": identity,
        "native_summary": {
            "status": summary.get("status"),
            "passed": summary.get("passed"),
            "failure": summary.get("failure"),
            "contact_recovery_passed": outcome.get("contact_recovery_passed"),
            "continuation_passed": (outcome.get("continuation") or {}).get("passed"),
        },
    }


def _first_failure(metrics: dict[str, Any]) -> str | None:
    if not metrics["window_ok"]:
        return "CONTACT_WINDOW_TIMING"
    if metrics["normal_speed_m_s"] < 0.0 or metrics["normal_speed_m_s"] > THRESHOLDS["normal_speed_max_m_s"]:
        return "NORMAL_SPEED"
    if metrics["tangent_speed_m_s"] > THRESHOLDS["tangent_speed_max_m_s"]:
        return "TANGENT_SPEED"
    if metrics["attitude_error_deg"] > THRESHOLDS["attitude_error_max_deg"]:
        return "ATTITUDE"
    if metrics["surface_normal_error_deg"] > THRESHOLDS["surface_normal_error_max_deg"]:
        return "SURFACE_NORMAL"
    return None


def _row(case: dict[str, Any], mode: str, value: float, unit: str, **updates: Any) -> dict[str, Any]:
    first = case["first"]
    result = {
        "case_id": case["case_id"],
        "mode": mode,
        "offset": value,
        "unit": unit,
        "first_contact_s": case["first_contact_s"],
        "window_width_ms": case["contact_window_width_ms"],
        "normal_speed_m_s": first["normal_speed_m_s"],
        "tangent_speed_m_s": first["tangent_speed_m_s"],
        "attitude_error_deg": first["attitude_error_deg"],
        "surface_normal_error_deg": first["surface_normal_error_deg"],
        "window_ok": False,
        "qualified_contact": False,
        "formal_usable": False,
        "first_failing_gate": None,
        "interpretation": "DIAGNOSTIC_ONLY",
    }
    explicit_failure = "first_failing_gate" in updates
    result.update(updates)
    if not explicit_failure:
        result["first_failing_gate"] = _first_failure(result)
    result["qualified_contact"] = result["first_failing_gate"] is None
    return result


def _timing_row(case: dict[str, Any], mode: str, offset_s: float, *, freshness_unknown=False) -> dict[str, Any]:
    effective = case["first_contact_s"] + offset_s
    ok = case["contact_window_start_s"] - 1e-12 <= effective <= case["contact_window_end_s"] + 1e-12
    row = _row(
        case,
        mode,
        offset_s * 1000.0,
        "ms",
        effective_event_s=effective,
        window_ok=ok,
        freshness_unknown=bool(freshness_unknown),
        interpretation="DIAGNOSTIC_ONLY" if freshness_unknown else "RECORDED_PREFIX_REPLAY",
    )
    return row


def build_map(run_root: Path) -> dict[str, Any]:
    cases = [_case(run_root, case_id, directory) for case_id, directory in CASES.items()]
    rows: list[dict[str, Any]] = []
    for case in cases:
        # Timing and delay use the same recorded event window but retain their
        # causal labels in the output.
        for offset_ms in (-20, -10, -5, -2, 0, 2, 5, 10, 20):
            rows.append(_timing_row(case, "timing", offset_ms / 1000.0))
        for delay_ms in (0, 5, 10, 20, 40, 100, 200, 250):
            rows.append(_timing_row(case, "estimator_delay", delay_ms / 1000.0, freshness_unknown=True))
        # Normal position offset is a local event-time equivalent only.  A
        # zero normal approach speed cannot be mapped and is fail-closed.
        speed = case["first"]["normal_speed_m_s"]
        for offset_mm in (-5, -2, -1, 0, 1, 2, 5):
            if speed <= 1e-9:
                rows.append(_row(case, "position_normal", offset_mm, "mm",
                                 window_ok=False, interpretation="BLOCKED_ZERO_NORMAL_SPEED"))
            else:
                rows.append(_timing_row(case, "position_normal", -offset_mm / 1000.0 / speed))
                rows[-1]["offset"] = offset_mm
                rows[-1]["unit"] = "mm"
                rows[-1]["equivalent_timing_ms"] = rows[-1]["effective_event_s"] * 1000.0 - case["first_contact_s"] * 1000.0
                rows[-1]["interpretation"] = "DIAGNOSTIC_LOCAL_LINEARIZATION"
        # Tangential position needs the registered pad frame/half-size, which
        # is absent from both native registrations.  Keep the requested axis
        # visible in the map without fabricating a gate result.
        for offset_mm in (-5, 0, 5):
            rows.append(_row(case, "position_tangent", offset_mm, "mm",
                             first_failing_gate="CONTACT_PATCH_FRAME_UNAVAILABLE",
                             interpretation="BLOCKED_MISSING_CONTACT_PATCH_FRAME"))
        # Attitude bias is evaluated against the original contact limits only.
        # This remains a recorded-prefix metric perturbation, not a new flight.
        for offset_deg in (-20, -10, -5, 0, 5, 10, 20):
            rows.append(_row(
                case, "attitude", offset_deg, "deg",
                attitude_error_deg=abs(case["first"]["attitude_error_deg"] + offset_deg),
                surface_normal_error_deg=abs(case["first"]["surface_normal_error_deg"] + offset_deg),
                window_ok=True,
                interpretation="DIAGNOSTIC_METRIC_PERTURBATION",
            ))
    return {
        "schema": "rm27.non_rl.o2_contact_window_sensitivity.v1",
        "scope": "OFFLINE_RECORDED_PREFIX_REPLAY_NO_PHYSICS",
        "formal_authority": False,
        "truth_for_control": False,
        "thresholds": THRESHOLDS,
        "cases": cases,
        "rows": rows,
        "limitations": [
            "Normal position offset is converted to an event-time equivalent using recorded first-contact speed.",
            "Tangential position is BLOCKED because native registration has no contact-patch frame/half-size.",
            "Estimator raw measurement age is unknown; delay rows are diagnostic and never formal freshness PASS.",
            "No row reruns dynamics, collision geometry, actuator response, or recovery.",
            "Both cases are exposed/private development-family evidence, not held-out trials.",
        ],
    }


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = sorted({key for row in rows for key in row})
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _plot(path: Path, result: dict[str, Any]) -> None:
    try:
        import matplotlib.pyplot as plt
    except Exception as exc:  # pragma: no cover - optional artifact helper
        (path.with_suffix(".plot_unavailable.txt")).write_text(str(exc), encoding="utf-8")
        return
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), constrained_layout=True)
    for case in result["cases"]:
        label = case["case_id"]
        case_rows = [row for row in result["rows"] if row["case_id"] == label]
        timing = [row for row in case_rows if row["mode"] == "timing"]
        axes[0, 0].plot([row["offset"] for row in timing], [row["qualified_contact"] for row in timing], marker="o", label=label)
        normal = [row for row in case_rows if row["mode"] == "position_normal"]
        axes[0, 1].plot([row["offset"] for row in normal], [row["qualified_contact"] for row in normal], marker="o", label=label)
        attitude = [row for row in case_rows if row["mode"] == "attitude"]
        axes[1, 0].plot([row["offset"] for row in attitude], [row["qualified_contact"] for row in attitude], marker="o", label=label)
        delay = [row for row in case_rows if row["mode"] == "estimator_delay"]
        axes[1, 1].plot([row["offset"] for row in delay], [row["qualified_contact"] for row in delay], marker="o", label=label)
    axes[0, 0].set_title("Timing offset (ms)")
    axes[0, 1].set_title("Normal position equivalent (mm)")
    axes[1, 0].set_title("Attitude bias (deg)")
    axes[1, 1].set_title("Estimator delay (ms; freshness unknown)")
    for ax in axes.flat:
        ax.set_xlabel("perturbation")
        ax.set_ylabel("qualified contact (1/0)")
        ax.set_ylim(-0.1, 1.1)
        ax.grid(True, alpha=0.3)
    axes[0, 0].legend(fontsize=8)
    fig.suptitle("NR-0/O2 contact-window sensitivity — diagnostic only")
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-root", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build_map(args.run_root)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "sensitivity_map.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    _write_csv(args.output / "sensitivity_map.csv", result["rows"])
    _plot(args.output / "sensitivity_map.png", result)
    receipt = {
        "schema": result["schema"],
        "scope": result["scope"],
        "cases": [case["case_id"] for case in result["cases"]],
        "row_count": len(result["rows"]),
        "physics_steps": 0,
        "native_launches": 0,
        "formal_authority": False,
        "truth_for_control": False,
    }
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
