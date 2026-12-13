"""Unit tests for workspace doctor diagnostics."""

from pathlib import Path
import shutil

from rm27.integration.doctor import inspect_workspace

ROOT = Path(__file__).resolve().parents[1]


def test_doctor_passes_on_repository_root():
    report = inspect_workspace(ROOT)
    assert report["ok"] is True
    assert report["contracts"]["available"] is True
    assert report["contracts"]["schemas"] == 7
    assert not report["configs"]["invalid_json"]
    assert not report["configs"]["errors"]
    assert "active_development" in report["generations"]
    assert "frozen_root_baseline" in report["generations"]


def test_doctor_flags_invalid_json_and_missing_drone_config(tmp_path):
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "scene.json").write_text('{"drone_config": "configs/missing.json"}')
    (tmp_path / "configs" / "broken.json").write_text("{bad json")
    (tmp_path / "contracts/v0.1.0/schemas").mkdir(parents=True)

    report = inspect_workspace(tmp_path)
    assert report["ok"] is False
    assert len(report["configs"]["invalid_json"]) == 1
    assert any("missing.json" in err for err in report["configs"]["errors"])


def test_doctor_reads_requested_schema_bundle_not_imported_workspace(tmp_path):
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/test.json").write_text("{}")
    bundle = Path("contracts/v0.1.0/schemas")
    shutil.copytree(ROOT / bundle, tmp_path / bundle)
    report = inspect_workspace(tmp_path)
    assert report["ok"] and not report["asm2_inputs"]["available"]
    (tmp_path / bundle / "control.schema.json").unlink()
    assert not inspect_workspace(tmp_path)["ok"]
