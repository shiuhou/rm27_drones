"""Onboard mission workbench. Local files and isolated SITL only."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from . import mission_log as log, mission_metrics as review, mission_replay, mission_steps

ROOT = log.HERE.parents[1]
RUNS = ROOT/"artifacts/flights"
PROFILES = dict(hover="ground_flow_hover", forward="forward_hover", roundtrip="roundtrip",
                custom="custom", waypoints="waypoints", green_standoff="green_standoff")


def config_for(name, edits=()):
    from .simple_hover import validate_config

    path = ROOT/f"configs/rk3576/{PROFILES[name]}.json" if name in PROFILES else Path(name)
    cfg = json.loads(path.read_text())
    for edit in edits:
        key, sep, raw = edit.partition("=")
        parts = key.split(".")
        owner = cfg
        if len(parts) == 3 and parts[0] == "actions" and parts[1].isdecimal():
            owner = cfg["actions"][int(parts[1])]
        elif key not in {"forward_speed_m_s", "forward_distance_m", "target_height_m", "hover_s", "mission_timeout_s"}:
            raise ValueError(f"not a numeric route setting: {key}")
        if not sep or not isinstance(owner, dict) or type(owner.get(parts[-1])) not in (int, float):
            raise ValueError(f"unknown route number: {key}")
        owner[parts[-1]] = float(raw)
    validate_config(cfg)
    return cfg


def path_for(args):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    label = getattr(args, "backend", args.command)
    name = Path(getattr(args, "route", "run")).stem
    category = "sitl" if args.command == "sitl" else "offline"
    out = args.output or RUNS/category/f"{stamp}-{label}-{name}-{uuid4().hex[:8]}"
    if out.exists():
        raise FileExistsError(f"output already exists: {out}")
    print(out, flush=True)
    return out


def batch(output, cases, run, *, verification="mission batch"):
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for label in cases:
        try:
            result = run(label, output/label)
        except (ValueError, OSError, ImportError, KeyError, RuntimeError) as error:
            result = dict(passed=False, reason=str(error))
        passed = result.get("passed") is True
        print(label, "PASS" if passed else "FAIL", result.get("reason") or "", flush=True)
        results.append(dict(name=label, passed=passed, mission_passed=result.get("mission_passed", passed),
                            reason=result.get("reason")))
    count = sum(row["passed"] for row in results)
    summary = dict(verification=verification, passed=bool(results) and len(results) == count, count=len(results),
                   passed_count=count, results=results)
    log.write_json(output/"summary.json", summary)
    return summary


def sitl(args, out):
    from rm27.experiments import asm2_mission, sih_roundtrip

    if args.backend == "sih":
        if args.set or args.synthetic_map:
            raise ValueError("SIH requires the original unmodified comparison route")
        if args.route not in ("roundtrip", "custom"):
            raise ValueError("SIH requires roundtrip or custom")
        def run(_, path):
            return sih_roundtrip.run(args.route, path, args.firmware/"build/px4_sitl_default")
    else:
        cfg = config_for(args.route, args.set)
        def run(_, path):
            return asm2_mission.run(cfg, path, args.firmware, synthetic_map=args.synthetic_map)
    if args.repeat == 1:
        return run(None, out)
    return batch(out, (f"trial-{i:03}" for i in range(1, args.repeat+1)), run)


def show(runs):
    data = [review.metrics(path) for path in runs]
    for i, row in enumerate(data, 1):
        print(f'[{i}] {row["verification"]} | {runs[i-1]}')
    for key in data[0]:
        if key in ("phases", "verification"):
            continue
        values = [r[key] for r in data]
        if all(v is None for v in values):
            continue
        print(f"{key:<25}", "  ".join(str(round(v, 4) if type(v) is float else v if v is not None else "?")
                                         for v in values))
    for i, row in enumerate(data, 1):
        print(f"[{i}]", " → ".join(f'{p["phase"]} {p["last_s"]-p["from_s"]:.2f}s' for p in row["phases"]))
    if len(runs) == 2:
        for name, before, after in review.config_diff(*runs):
            print(name, before, "→", after)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(required=True, dest="command")
    commands.add_parser("list")
    for action in ("check", "simulate", "sitl", "batch", "monitor", "report", "compare", "replay", "shadow", "bundle"):
        sub = commands.add_parser(action)
        if action in ("check", "simulate", "sitl"):
            sub.add_argument("route", help="named route or JSON path")
            sub.add_argument("--set", action="append", default=[], metavar="KEY=NUMBER")
        if action == "batch":
            sub.add_argument("--faults", action="store_true", help="check expected reactions to injected faults")
        if action == "simulate":
            sub.add_argument("--fault", default="none", help="synthetic injection, see onboard/MISSIONS.md")
            sub.add_argument("--observe", help="synthetic target ID for wait_until")
        if action == "sitl":
            sub.add_argument("--backend", choices=("sih", "asm2"), required=True)
            sub.add_argument("--synthetic-map", action="store_true", help="use a simulated mapped bearing for green_standoff")
            sub.add_argument("--firmware", type=Path, default=Path(os.environ.get(
                "RM27_PX4_SOURCE", ROOT/"components/rm27_drone_px4/artifacts/deps/PX4-Autopilot")))
            sub.add_argument("--repeat", type=int, default=1)
        if action in ("report", "compare", "monitor", "replay", "shadow"):
            sub.add_argument("run", type=Path)
        if action == "compare":
            sub.add_argument("other", type=Path)
        if action == "monitor":
            sub.add_argument("--follow", action="store_true")
        if action in ("simulate", "batch", "sitl", "replay", "shadow", "bundle"):
            sub.add_argument("--output", type=Path)
    args = p.parse_args(argv)
    try:
        command = args.command
        if command == "list":
            for name, stem in PROFILES.items():
                print(f"{name:18} configs/rk3576/{stem}.json")
            return 0
        if command in ("check", "simulate"):
            cfg = config_for(args.route, args.set)
            if command == "check":
                plan = mission_steps.validate(cfg)
                print(f"設定有效 | 起飛 {plan.launch.height:g}m | 連線與准入未評估")
                for name, step in plan.steps:
                    print(f"{name:18}", step or cfg["target"]["id"])
                return 0
        if command in ("report", "compare"):
            show([args.run, args.other] if command == "compare" else [args.run])
            return 0
        if command == "monitor":
            for line in review.timeline(args.run, args.follow):
                print(line, flush=True)
            return 0
        if command == "sitl" and args.repeat <= 0:
            p.error("repeat must be positive")
        out = path_for(args)
        if command == "shadow":
            return subprocess.call([sys.executable, "-B", log.HERE/"mission_shadow.py",
                                    review.location(args.run), "--output", out])
        if command == "bundle":
            from deploy.rk3576.mission_bundle import build
            result = build(out, PROFILES)
        elif command == "replay":
            print(review.integrity(args.run))
            result = mission_replay.replay_trace(review.read_config(args.run), review.rows(args.run), out,
                                                 original=review.read_summary(args.run))
            original = {True: "PASS", False: "FAIL", None: "未知"}[result.get("original_run_passed")]
            print("原任務", original, result.get("original_reason") or "")
            sent = result["compared_setpoints"]
            frames = f"{sent} 筆一致" if sent else "未核對"
            terminal = "PASS" if result["passed"] else "FAIL"
            print(f'決策 {result["compared_decisions"]} 筆一致 | 位置輸出 {frames} | 決策終態 {terminal}')
            return int(not result["passed"])
        elif command == "sitl":
            result = sitl(args, out)
        else:
            from .mission_bench import EXPECTED, exercise, simulate
            if command == "batch" and args.faults:
                result = batch(out, EXPECTED, lambda name, path: exercise(name, path, config_for),
                               verification="synthetic fault responses")
            elif command == "batch":
                result = batch(out, PROFILES, lambda name, path: simulate(config_for(name), path))
            else:
                result = simulate(cfg, out, fault=args.fault, observed_id=args.observe)
        status = result["passed"] is True
        print("PASS" if status else "FAIL", result.get("verification", "batch"),
              result.get("phase", ""), result.get("reason") or "")
        return int(not status)
    except (KeyError, IndexError, ImportError, OSError, TypeError, ValueError, OverflowError,
            RuntimeError, subprocess.SubprocessError) as error:
        p.exit(1, f"{args.command}: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
