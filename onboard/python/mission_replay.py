"""Run position recipe decisions against timestamped JSONL observations."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

try:
    from .mission_steps import MissionSteps, Observation, validate
except ImportError:
    from mission_steps import MissionSteps, Observation, validate


def replay(config, rows, output):
    validate(config)
    output.mkdir(parents=True, exist_ok=False)
    (output / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    runtime = None
    previous = None
    terminal = False
    count = 0
    record = {}
    with (output / "trace.jsonl").open("w") as trace, (output / "events.jsonl").open("w") as events:
        for row in rows:
            count += 1
            required = {"t", "pos_ned", "home_ned", "yaw", "position_valid", "reset_counter", "mode", "armed"}
            missing = required - row.keys()
            if missing:
                raise ValueError(f"input row {count} missing {sorted(missing)}; cannot reconstruct")
            now = row["t"]
            if runtime is None:
                runtime = MissionSteps(config, row["home_ned"], row["yaw"], now, row["reset_counter"])
            if row["mode"] != "OFFBOARD" or not row["armed"]:
                record = {"phase": "TAKEOVER", "reason": "control authority ended", "goal": None, "land": False}
            else:
                visual = Observation(**row["visual"]) if row.get("visual") else None
                decision = runtime.step(now, row["pos_ned"], valid=row["position_valid"],
                                        reset_counter=row["reset_counter"], visual=visual)
                record = asdict(decision)
            record.update(t=now, step=count, input=row, output_sent=False)
            trace.write(json.dumps(record, allow_nan=False) + "\n")
            if record["phase"] != previous:
                events.write(json.dumps({"t": now, "phase": record["phase"], "reason": record["reason"]}) + "\n")
                previous = record["phase"]
            terminal = record["land"] or record["phase"] == "TAKEOVER"
            if terminal:
                break
    summary = {"verification": "recorded-input decision replay", "rows": count,
               "passed": bool(terminal and record.get("success", False)),
               "reason": record.get("reason"),
               "last_phase": previous, "hardware_execution": False}
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    sources = (Path(__file__), Path(__file__).with_name("mission_steps.py"))
    (output / "sources.json").write_text(json.dumps(
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}, indent=2) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.input.open() as source:
            result = replay(json.loads(args.config.read_text()), (json.loads(line) for line in source), args.output)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
