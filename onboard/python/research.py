"""Host research entry for the existing non-contact simulation owner."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "components/rm_uav_mujoco"


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    live = modes.add_parser("live", help="Rendered-camera heading in isolated PX4 SITL")
    live.add_argument("--config", type=Path, required=True)
    live.add_argument("--firmware-source", type=Path, required=True)
    live.add_argument("--instance", type=int, required=True)
    replay = modes.add_parser("replay", help="Exact recorded pixels and detector results, without SITL")
    replay.add_argument("--recording", type=Path, required=True)
    replay.add_argument("--expected-results", type=Path, required=True)
    for command in (live, replay):
        command.add_argument("--detector", type=Path, required=True)
        command.add_argument("--detector-config", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
    return cli


def execute(args):
    # This checkout adapter assembles owner packages. It is a PC research entry.
    sys.path.insert(0, str(SIM))
    if args.mode == "live":
        from rm27_sim.autopilot.visual_heading import load_config, run

        with tempfile.TemporaryDirectory(prefix="rm27-nav-") as temporary:
            effective = Path(temporary) / "config.json"
            effective.write_bytes(args.config.read_bytes())
            values = load_config(effective)
            if values["visual"]["mode"] != "heading":
                raise ValueError("Onboard NAV-01 requires the heading simulation profile")
            result = run(effective, args.output, args.firmware_source,
                         args.detector, args.detector_config, instance=args.instance)
            (args.output / "effective-config.json").write_bytes(effective.read_bytes())
        from research_metrics import analyze_run

        metrics = analyze_run(args.output)
        (args.output / "metrics.json").write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
        return result
    from rm27_sim.replay.vision_validation import verify

    return verify(args.recording, args.expected_results, args.detector,
                  args.detector_config, args.output)


def main():
    args = parser().parse_args()
    result = execute(args)
    print(json.dumps({"passed": result["passed"], "status": result["status"],
                      "scope": result.get("scope"),
                      "localization": result.get("flight", {}).get("visual_experiment", {}).get("localization"),
                      "summary": str(args.output.resolve() / "summary.json")}))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
