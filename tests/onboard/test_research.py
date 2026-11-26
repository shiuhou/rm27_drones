"""Exercise the PC research adapter's owner dispatch and scope guard."""
import importlib.util
from pathlib import Path
import sys
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("onboard_research", ROOT / "onboard/python/research.py")
research = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(research)


def arguments(mode):
    common = ["--detector", "/detector", "--detector-config", "/green.conf", "--output", "/new-run"]
    if mode == "live":
        common += ["--config", "/sim.json", "--firmware-source", "/sitl", "--instance", "86"]
    else:
        common += ["--recording", "/recording/manifest.json", "--expected-results", "/live/results.jsonl"]
    return research.parser().parse_args([mode] + common)


def test_live_calls_existing_owner(monkeypatch, tmp_path):
    owner = ModuleType("rm27_sim.autopilot.visual_heading")
    owner.load_config = lambda _: {"visual": {"mode": "heading"}}
    args = arguments("live")
    args.config = tmp_path / "input.json"
    args.config.write_text('{"visual": {"mode": "heading"}}')
    original = args.config.read_bytes()
    args.output = tmp_path / "output"
    calls = []

    def run(config, output, firmware, detector, detector_config, **options):
        calls.append((Path(config).read_bytes(), output, firmware, detector, detector_config, options))
        output.mkdir()
        return {"passed": True}

    owner.run = run
    metrics = ModuleType("research_metrics")
    metrics.analyze_run = lambda _: {"status": "PASS"}
    monkeypatch.setitem(sys.modules, metrics.__name__, metrics)
    monkeypatch.setitem(sys.modules, owner.__name__, owner)
    assert research.execute(args)["passed"]
    assert calls == [(original, args.output, Path("/sitl"), Path("/detector"),
                      Path("/green.conf"), {"instance": 86})]
    assert (args.output / "effective-config.json").read_bytes() == original
    assert (args.output / "metrics.json").is_file()



@pytest.mark.parametrize("mode", ["standoff", "passive"])
def test_nav_entry_rejects_other_control_modes(monkeypatch, mode, tmp_path):
    owner = ModuleType("rm27_sim.autopilot.visual_heading")
    owner.load_config = lambda _: {"visual": {"mode": mode}}
    owner.run = lambda *args, **kwargs: pytest.fail("unexpected SITL launch")
    monkeypatch.setitem(sys.modules, owner.__name__, owner)
    args = arguments("live")
    args.config = tmp_path / "input.json"
    args.config.write_text("{}")
    with pytest.raises(ValueError, match="heading"):
        research.execute(args)


def test_replay_calls_exact_detector_verifier(monkeypatch):
    owner = ModuleType("rm27_sim.replay.vision_validation")
    calls = []
    owner.verify = lambda *args: calls.append(args) or {"passed": True}
    monkeypatch.setitem(sys.modules, owner.__name__, owner)
    assert research.execute(arguments("replay"))["passed"]
    assert calls == [(Path("/recording/manifest.json"), Path("/live/results.jsonl"),
                      Path("/detector"), Path("/green.conf"), Path("/new-run"))]


def test_live_uses_same_snapshot_for_validation_and_execution(monkeypatch, tmp_path):
    args = arguments("live")
    args.config = tmp_path / "config.json"
    args.config.write_text('{"visual": {"mode": "heading"}}')
    args.output = tmp_path / "output"
    owner = ModuleType("rm27_sim.autopilot.visual_heading")

    def validate(path):
        import json
        values = json.loads(path.read_text())
        args.config.write_text('{"visual": {"mode": "standoff"}}')
        return values

    def run(path, output, *_args, **_options):
        assert '"heading"' in path.read_text()
        output.mkdir()
        return {"passed": True}

    owner.load_config, owner.run = validate, run
    metrics = ModuleType("research_metrics")
    metrics.analyze_run = lambda _: {}
    monkeypatch.setitem(sys.modules, owner.__name__, owner)
    monkeypatch.setitem(sys.modules, metrics.__name__, metrics)
    assert research.execute(args)["passed"]
    assert '"heading"' in (args.output / "effective-config.json").read_text()
