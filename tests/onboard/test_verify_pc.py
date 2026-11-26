"""The daily entry must preserve old evidence and report real command failure."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("verify_pc", ROOT / "onboard/verify_pc.py")
verify_pc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_pc)
RELEASE_SPEC = importlib.util.spec_from_file_location("onboard_release", ROOT / "deploy/rk3576/release.py")
release = importlib.util.module_from_spec(RELEASE_SPEC)
RELEASE_SPEC.loader.exec_module(release)


def test_existing_output_is_refused_without_overwriting_evidence(tmp_path):
    marker = tmp_path / "summary.json"
    marker.write_text('{"status":"FAIL","reason":"original evidence"}\n')
    original = marker.read_bytes()
    result = subprocess.run([sys.executable, str(ROOT / "onboard/verify_pc.py"),
                             "--out", str(tmp_path)], capture_output=True, text=True, timeout=10)
    assert result.returncode == 2
    assert marker.read_bytes() == original
    assert sorted(path.name for path in tmp_path.iterdir()) == ["summary.json"]


def test_failing_command_is_not_reported_as_pass(tmp_path):
    report = {"checks": []}
    with pytest.raises(verify_pc.CheckFailed):
        verify_pc.checked(report, "broken", [sys.executable, "-c",
            "import sys; print('missing input', file=sys.stderr); sys.exit(7)"], cwd=tmp_path)
    check = report["checks"][0]
    assert (check["status"], check["returncode"]) == ("FAIL", 7)
    assert "missing input" in check["output_tail"]


def test_clean_environment_removes_inherited_python_imports(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setenv("PYTHONHOME", str(tmp_path))
    monkeypatch.setenv("LD_PRELOAD", str(tmp_path / "untrusted.so"))
    monkeypatch.setenv("PIP_TARGET", str(tmp_path / "outside-venv"))
    original = dict(os.environ)
    env = verify_pc.clean_environment()
    result = subprocess.run([sys.executable, "-c",
        "import json,os; print(json.dumps({key:os.environ.get(key) for key in "
        "['PYTHONPATH','PYTHONHOME','LD_PRELOAD','PIP_TARGET','PIP_CONFIG_FILE',"
        "'PYTHONNOUSERSITE','PYTEST_DISABLE_PLUGIN_AUTOLOAD']}))"],
        cwd=tmp_path, env=env, capture_output=True, text=True, check=True, timeout=10)
    assert json.loads(result.stdout) == {"PYTHONPATH": None, "PYTHONHOME": None,
        "LD_PRELOAD": None, "PIP_TARGET": None, "PIP_CONFIG_FILE": os.devnull,
        "PYTHONNOUSERSITE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    assert dict(os.environ) == original


def export_manifest(root):
    source = root / "onboard" / "source.cpp"
    source.parent.mkdir()
    source.write_text("int main() { return 0; }\n")
    identity = dict(revision="a" * 40, branch="review", dirty=True,
                    origin="https://github.com/example/source", gitlink=None)
    manifest = dict(schema="rm27.vision-review-source/1", source_kind="working_tree_export",
                    repositories={".": identity}, files={"onboard/source.cpp": dict(
                        sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                        size_bytes=source.stat().st_size, mode=source.stat().st_mode & 0o777)})
    path = root / "SOURCE_MANIFEST.json"
    path.write_text(json.dumps(manifest))
    return path, manifest, source


def test_source_export_preserves_declared_identity_and_checks_input_content(tmp_path):
    path, manifest, source = export_manifest(tmp_path)
    identities, digest = release.source_export(tmp_path, path, ["onboard/source.cpp"], [])
    assert identities == manifest["repositories"]
    assert digest == hashlib.sha256(path.read_bytes()).hexdigest()
    source.write_text("int main() { return 1; }\n")  # Equal size; content must still be checked.
    with pytest.raises(ValueError, match="source manifest mismatch"):
        release.source_export(tmp_path, path, ["onboard/source.cpp"], [])


@pytest.mark.parametrize("invalid", ["../outside.cpp", "/outside.cpp", "onboard/../outside.cpp",
                                    "onboard//source.cpp", "onboard\\source.cpp"])
def test_source_export_rejects_ambiguous_or_escaping_paths(tmp_path, invalid):
    path, manifest, source = export_manifest(tmp_path)
    manifest["files"][invalid] = manifest["files"].pop("onboard/source.cpp")
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="invalid source manifest path"):
        release.source_export(tmp_path, path, [], [])


def test_source_export_rejects_symlinks_missing_inputs_and_missing_component(tmp_path):
    path, manifest, source = export_manifest(tmp_path)
    with pytest.raises(ValueError, match="omits build inputs"):
        release.source_export(tmp_path, path, ["onboard/absent.cpp"], [])
    with pytest.raises(ValueError, match="repository identity"):
        release.source_export(tmp_path, path, [], ["components/tracking"])
    copy = tmp_path / "copy.cpp"
    source.rename(copy)
    source.symlink_to(copy)
    with pytest.raises(ValueError, match="forbids symlinks"):
        release.source_export(tmp_path, path, [], [])
