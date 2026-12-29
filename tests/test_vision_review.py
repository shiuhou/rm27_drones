"""Check source export integrity and exclusion of machine-local payloads."""

import importlib.util
import json
from pathlib import Path
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("vision_review", ROOT / "deploy/prepare_vision_review.py")
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)


def test_export_roundtrip_preserves_uncommitted_source_and_modes(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    module = root / "module"
    module.mkdir()
    (module / "source.py").write_text("print('local unpublished source')\n")
    (module / "source.py").chmod(0o755)
    (module / ".git").mkdir()
    (module / ".git/config").write_text("private machine configuration")
    (module / "artifacts").mkdir()
    (module / "artifacts/camera.mp4").write_bytes(b"raw data")
    monkeypatch.setattr(review, "selected_roots", lambda path: ["module"])
    monkeypatch.setattr(review, "repository_identities", lambda path: {".": {"revision": "1" * 40, "dirty": True}})
    out = tmp_path / "delivery"
    result = review.export(root, out)
    assert result["source_files"] == 1
    with tarfile.open(result["archive"]) as archive:
        archive.extractall(tmp_path / "received", filter="data")
    source = tmp_path / "received/rm27-vision-review"
    manifest = review.verify(source)
    assert manifest["repositories"]["."]["dirty"] is True
    assert (source / "module/source.py").read_bytes() == (module / "source.py").read_bytes()
    assert manifest["files"]["module/source.py"]["mode"] == 0o755
    assert not (source / "module/.git").exists()
    assert not (source / "module/artifacts").exists()
    with pytest.raises(ValueError, match="new output"):
        review.export(root, out)
    (source / "module/source.py").write_text("tampered")
    with pytest.raises(ValueError, match="identity mismatch"):
        review.verify(source)


def test_selection_rejects_links_and_unknown_payloads(tmp_path):
    (tmp_path / "module").mkdir()
    (tmp_path / "outside.py").write_text("source")
    (tmp_path / "module/link.py").symlink_to(tmp_path / "outside.py")
    with pytest.raises(ValueError, match="symlink"):
        list(review.source_files(tmp_path, ["module"]))
    (tmp_path / "module/link.py").unlink()
    (tmp_path / "module/capture.mp4").write_bytes(b"video")
    with pytest.raises(ValueError, match="file type"):
        list(review.source_files(tmp_path, ["module"]))


def test_verify_rejects_extra_files_and_path_escape(tmp_path):
    manifest = {"schema": review.SCHEMA, "source_kind": "working_tree_export", "files": {}}
    path = tmp_path / review.MANIFEST
    path.write_text(json.dumps(manifest))
    (tmp_path / "extra.txt").write_text("unexpected")
    with pytest.raises(ValueError, match="file set mismatch"):
        review.verify(tmp_path)
    (tmp_path / "extra.txt").unlink()
    (tmp_path / "link").symlink_to(tmp_path.parent)
    with pytest.raises(ValueError, match="symlink"):
        review.verify(tmp_path)
    (tmp_path / "link").unlink()
    manifest["files"]["../outside.py"] = {}
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="invalid source path"):
        review.verify(tmp_path)


def test_extensionless_launcher_admission_is_path_and_interpreter_specific(tmp_path):
    directory = tmp_path / "onboard"
    directory.mkdir()
    launcher = directory / "mission"
    launcher.write_text("#!/usr/bin/env python3\n")
    assert list(review.source_files(tmp_path, ["onboard"])) == [launcher]
    launcher.write_text("#!/usr/bin/env python3 unexpected\n")
    with pytest.raises(ValueError, match="unexpected launcher"):
        list(review.source_files(tmp_path, ["onboard"]))
    launcher.rename(directory / "other")
    with pytest.raises(ValueError, match="unexpected source file type"):
        list(review.source_files(tmp_path, ["onboard"]))
