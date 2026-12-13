"""Run position recipe decisions against timestamped JSONL observations."""
import argparse
import hashlib
import json
from pathlib import Path
import math

try:
    from .mission_steps import MAX_STEP_S, MissionSteps, PositionStream, RecipeInput, validate
except ImportError:
    from mission_steps import MAX_STEP_S, MissionSteps, PositionStream, RecipeInput, validate


# This is a replay evidence bound, not a new flight or hover threshold.
# The nominal loop is 50 ms and MissionSteps caps a decision step at 100 ms.
MAX_DECISION_GAP_S = MAX_STEP_S


def _recorded_input(row, index, runtime):
    try:
        sample = RecipeInput.from_record(row)
        home_counter = row.get("home_reset_counter", sample.reset_counter)
        if (type(home_counter) is not int or home_counter < 0
                or "home_reset_counter" in row and runtime is not None and home_counter != runtime.reset_counter):
            raise ValueError("invalid or changed home_reset_counter")
        if runtime is not None:
            if not 0 < sample.t - runtime.last_time <= MAX_DECISION_GAP_S + 1e-9:
                raise ValueError("decision time gap or reversal")
            if (tuple(row["home_ned"]), row["yaw"]) != (runtime.home, runtime.yaw):
                raise ValueError("changed home or reference yaw")
        return sample
    except ValueError as exc:
        raise ValueError(f"input row {index} {exc}; cannot reconstruct") from exc


def replay(config, rows, output, *, expected=None, receipt_format=None):
    """Optionally compare each output to a separately recorded decision trace."""
    validate(config)
    decisions = iter(expected) if expected is not None else None
    output.mkdir(parents=True, exist_ok=False)
    (output / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    runtime = None
    previous = None
    terminal = False
    count = 0
    record = {}
    rows = iter(rows)
    with (output / "trace.jsonl").open("w") as trace, (output / "events.jsonl").open("w") as events:
        for row in rows:
            count += 1
            sample = _recorded_input(row, count, runtime)
            now = row["t"]
            if runtime is None:
                runtime = MissionSteps(config, row["home_ned"], row["yaw"], now,
                                       row.get("home_reset_counter", row["reset_counter"]))
            _, record = runtime.decide(sample)
            record.update(input=row, output_sent=False)
            if decisions is not None:
                wanted = next(decisions, None)
                if not isinstance(wanted, dict):
                    raise ValueError(f"missing expected decision at step {count}")
                for key in ("step", "t", "phase", "goal", "reason", "land", "success"):
                    if key == "success" and record["phase"] == "TAKEOVER" and key not in wanted:
                        continue
                    if key not in wanted or json.dumps(wanted[key], allow_nan=False) != json.dumps(record[key]):
                        raise ValueError(f"decision mismatch at step {count} field {key}")
            trace.write(json.dumps(record, allow_nan=False) + "\n")
            if record["phase"] != previous:
                events.write(json.dumps({"t": now, "phase": record["phase"], "reason": record["reason"]}) + "\n")
                previous = record["phase"]
            terminal = record["land"] or record["phase"] == "TAKEOVER"
            if terminal:
                if (record.get("success") or decisions is not None) and any(True for _ in rows):
                    raise ValueError(f"unexpected input after terminal step {count}")
                break
    if decisions is not None and (not terminal or any(True for _ in decisions)):
        raise ValueError("incomplete or trailing expected decision trace")
    summary = {"verification": "recorded-input decision replay", "rows": count,
               "receipt_check": receipt_format or "NOT_EVALUATED",
               "passed": bool(terminal and record.get("success", False)),
               "reason": record.get("reason"),
               "last_phase": previous, "hardware_execution": False,
               "max_decision_gap_s": MAX_DECISION_GAP_S,
               "compared_decisions": count if decisions is not None else 0}
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    sources = (Path(__file__), Path(__file__).with_name("mission_steps.py"))
    (output / "sources.json").write_text(json.dumps(
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}, indent=2) + "\n")
    return summary


class _TracePositions:
    """Cross-check transport receipts separately from replaying the decision core."""

    def __init__(self, config):
        self.config = config
        self.positions = PositionStream()
        self.last_sample_at = self.last_poll = None
        self.kind = self.clock_offset = None

    def check(self, row, record):
        kind = row.get("trace_format")
        if kind not in ("onboard-v1", "sih-v1") or self.kind not in (None, kind):
            raise ValueError("missing, unsupported or changed trace format")
        self.kind = kind
        held = row.get("held_position_sample") is True
        sih = kind == "sih-v1"
        if sih:
            if "position_source_ms" in row:
                raise ValueError("mixed SIH and onboard sources")
            self._check_sih(row, record, held)
        else:
            if held or "position_time_boot_ms" in row:
                raise ValueError("mixed SIH and onboard sources")
            self._check_onboard(row, record)
        if held:
            return
        kind = "SIH" if sih else "onboard"
        inputs = record["input"]
        if (row.get("armed") is not True or row.get("mode") != "OFFBOARD"
                or any(inputs.get(k) != row.get(k) for k in ("pos_ned", "armed", "mode"))):
            raise ValueError(f"{kind} source and decision disagree")
        stamp = row["position_time_boot_ms"] if sih else row["position_source_ms"]
        position = row.get("pos_ned")
        if not isinstance(position, (list, tuple)):
            raise ValueError("missing position")
        fresh = self.positions.accept(stamp, position)
        if self.positions.error or (sih and not fresh):
            raise ValueError(f"{kind} invalid position timeline")

    def _check_onboard(self, row, record):
        stamp = row.get("position_source_ms")
        inputs = record["input"]
        counter = row.get("xy_reset_counter")
        if (type(stamp) is not int or row.get("position_source_error", True) is not None
                or "home_reset_counter" not in inputs
                or stamp != inputs.get("position_source_ms")
                or "xy_reset_counter" not in row or counter != inputs.get("reset_counter")
                or counter is not None and type(counter) is not int):
            raise ValueError("onboard position source mismatch")
        # Outer receipt time is relative to launch. Decisions use the same monotonic
        # clock with a fixed offset, including when replayed on another machine.
        poll, decision = row.get("t"), inputs.get("t")
        if (any(type(t) not in (int, float) or not math.isfinite(t) or t < 0 for t in (poll, decision))
                or self.last_poll is not None and poll <= self.last_poll):
            raise ValueError("invalid onboard receipt timeline")
        if self.clock_offset is None:
            self.clock_offset = decision - poll
            if self.clock_offset < 0:
                raise ValueError("invalid onboard clock offset")
        if not math.isclose(decision - poll, self.clock_offset, rel_tol=0., abs_tol=1e-6):
            raise ValueError("onboard receipt and decision clocks disagree")
        self.last_poll = poll

    def _check_sih(self, row, record, held):
        poll = row.get("t")
        if (type(poll) not in (float, int) or not math.isfinite(poll)
                or self.last_poll is not None and (poll <= self.last_poll or
                                                   poll - self.last_sample_at > MAX_STEP_S + 1e-9)):
            raise ValueError("invalid SIH receipt timeline")
        self.last_poll = poll
        stamp = row.get("position_time_boot_ms")
        sender = [self.config["system_id"], self.config["component_id"]]
        if (type(stamp) is not int or stamp < 0 or row.get("source") != sender
                or row.get("armed") is not True or row.get("mode") != "OFFBOARD"):
            raise ValueError("invalid SIH source or authority")
        if held:
            if (record is not None or stamp != self.positions.stamp_ms
                    or list(self.positions.position) != row.get("pos_ned")):
                raise ValueError("invalid held SIH sample")
        else:
            if record.get("t") != stamp / 1000:
                raise ValueError("SIH source and decision disagree")
            self.last_sample_at = poll


def replay_trace(config, rows, output):
    """Compare the entire contiguous recorded position recipe, independently of transport."""
    decisions = []
    ended = False
    positions = _TracePositions(config)
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected trace row object")
        record = row.get("recipe_record")
        if row.get("held_position_sample") is True:
            if ended:
                raise ValueError("invalid held SIH sample after recipe")
            positions.check(row, record)
            continue
        if record is None:
            ended = bool(decisions)
            continue
        if ended or not isinstance(record, dict) or not isinstance(record.get("input"), dict):
            raise ValueError("incomplete or interrupted recipe record")
        positions.check(row, record)
        decisions.append(record)
    if not decisions:
        raise ValueError("missing recipe decision records")
    return replay(config, (r["input"] for r in decisions), output, expected=decisions, receipt_format=positions.kind)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recorded-trace", action="store_true", help="compare saved recipe decisions")
    args = parser.parse_args()
    try:
        with args.input.open() as source:
            check = replay_trace if args.recorded_trace else replay
            result = check(json.loads(args.config.read_text()), (json.loads(line) for line in source), args.output)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
