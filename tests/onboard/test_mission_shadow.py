"""Passive admission checks are portable. Exact reference comparison uses local recordings."""
import gzip
import json
from pathlib import Path
import socket
import sys
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def shadow(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/"onboard/python"))
    import mission_shadow
    return mission_shadow


def row():
    from runtime_contracts import SourceIdentity, Timestamp, VehicleState, contract_to_dict
    vehicle = VehicleState(SourceIdentity("odometry", 2, 1, "estimator"),
                           Timestamp(900, "px4_boot", "first", "px4_odometry_timestamp_sample_us"))
    stamp = Timestamp(1000, "linux_monotonic", "second", "reference_control_decision")
    return dict(phase="REFERENCE", identity_status="PASS",
                state=dict(mode="OFFBOARD", armed=True, landed=False, navigation_valid=True, system_ok=True, rc_ok=True),
                reference_observation=dict(rate_handover_status="RELEASED", native_error=None,
                    native_selected_state=contract_to_dict(vehicle), native_selected_timestamp_ns=900,
                    native_age_bounds_s=[0., .01], decision_stamp=contract_to_dict(stamp)))


@pytest.mark.parametrize("key,value", [
    ("armed", False), ("navigation_valid", False), ("mode", "POSCTL"), ("system_ok", False),
    ("rc_ok", False), ("landed", True), ("rate_handover_status", "PENDING"),
    ("native_error", "expired"), ("native_selected_timestamp_ns", 1000),
    ("phase", "LAND"), ("identity_status", "FAIL"),
])
def test_shadow_refuses_unowned_or_ambiguous_inputs(shadow, key, value):
    data = row()
    for part in (data, data["state"], data["reference_observation"]):
        if key in part:
            part[key] = value
    with pytest.raises(ValueError):
        shadow.selected_state(data)


def test_shadow_never_admits_simulator_truth(shadow):
    data = row()
    data["reference_observation"]["native_selected_state"]["source"]["kind"] = "ground_truth"
    with pytest.raises(ValueError, match="selected state"):
        shadow.selected_state(data)


@patch.dict(sys.modules)
def test_archived_shadow_and_tampering_without_any_transport(shadow, tmp_path, monkeypatch):
    recording = ROOT/"artifacts/exports/ceo5060-px4-asm2-20261202/evidence/reference-04/mission"
    if not (recording/"trace.jsonl.gz").exists():
        pytest.skip("local reference-04 recording absent")
    # Test the recorded adapter, even if the host has another PX4 wheel installed.
    monkeypatch.syspath_prepend(str(recording.parents[2]/"runtime"))
    for name in list(sys.modules):
        if name == "rm27_px4_sitl" or name.startswith("rm27_px4_sitl."):
            del sys.modules[name]
    from reference_tracking import DEFAULT_CANDIDATE
    assert (DEFAULT_CANDIDATE/"runtime_sources").is_dir()

    def forbidden(*_, **__):
        pytest.fail("shadow attempted to create a socket")

    monkeypatch.setattr(socket, "socket", forbidden)
    result = shadow.run(recording, tmp_path/"shadow")
    assert result["passed"] and result["compared_decisions"] == 150 and result["max_age_s"] <= .09
    assert result["output_sent"] is result["hardware_execution"] is False
    assert all(not r["output_sent"] for r in map(json.loads, (tmp_path/"shadow/trace.jsonl").read_text().splitlines()))
    other = tmp_path/"recording"
    other.mkdir()
    (other/"summary.json").write_bytes((recording/"summary.json").read_bytes())
    with gzip.open(recording/"trace.jsonl.gz") as f:
        rows = list(map(json.loads, f))
    i = next(i for i,r in enumerate(rows) if r["phase"] == "REFERENCE")
    for case, message in (("packet", "mismatch"), ("epoch", "epoch"), ("truncated", "incomplete")):
        with (other/"trace.jsonl").open("w") as trace:
            for j, original in enumerate(rows):
                r = json.loads(json.dumps(original))
                if j == i+10:
                    if case == "packet":
                        r["actions"][0]["packet"]["thrust"] += .001
                    elif case == "epoch":
                        r["reference_observation"]["native_selected_state"]["source"]["epoch"] += 1
                    else:
                        break
                trace.write(json.dumps(r)+"\n")
        result = shadow.run(other, tmp_path/case)
        assert not result["passed"] and message in result["reason"]
    summary = json.loads((recording/"summary.json").read_text())
    sources = summary["reference"]["candidate"]["sources"]
    next(iter(sources.values()))["sha256"] = "0"*64
    (other/"summary.json").write_text(json.dumps(summary))
    result = shadow.run(other, tmp_path/"changed-source")
    assert not result["passed"] and "incompatible reference" in result["reason"]
