"""Unit tests for safe artifact auditing, compression, and pruning."""

import gzip
import json
import os
import time

from rm27.experiments.artifacts_gc import audit_artifacts, prune_artifacts


def test_prune_artifacts_dry_run_and_selective_execution(tmp_path):
    # 1. Passing run with valid provenance.json + redundant runtime_sources/ + large jsonl
    pass_run = tmp_path / "run_pass"
    (pass_run / "runtime_sources").mkdir(parents=True)
    (pass_run / "runtime_sources" / "mod.py").write_text("x = 1\n")
    (pass_run / "provenance.json").write_text(json.dumps({"mod.py": "a" * 64}))
    (pass_run / "summary.json").write_text(json.dumps({"passed": True}))
    (pass_run / "frames.jsonl").write_text('{"frame":1}\n' * 50)

    # 2. Run with runtime_sources/ but NO provenance.json (must NOT be pruned)
    no_prov = tmp_path / "run_no_prov"
    (no_prov / "runtime_sources").mkdir(parents=True)
    (no_prov / "runtime_sources" / "mod.py").write_text("x = 2\n")
    (no_prov / "summary.json").write_text(json.dumps({"passed": True}))

    # 3. Old failed run (should only be deleted with --prune-failed-days and apply=True)
    old_fail = tmp_path / "run_old_fail"
    old_fail.mkdir()
    (old_fail / "summary.json").write_text(json.dumps({"passed": False}))
    old_time = time.time() - 10 * 86400
    os.utime(old_fail, (old_time, old_time))

    # 4. Old unclassified run (must NEVER be deleted by prune_failed_days)
    old_unclassified = tmp_path / "run_unclassified"
    old_unclassified.mkdir()
    (old_unclassified / "notes.txt").write_text("keep me")
    os.utime(old_unclassified, (old_time, old_time))

    # Dry-run first
    dry = prune_artifacts(
        tmp_path,
        apply=False,
        prune_runtime_sources=True,
        compress_jsonl=True,
        prune_failed_days=7,
        min_jsonl_bytes=100,
    )
    assert dry["applied"] is False
    assert dry["actual_reclaimed_bytes"] == 0
    assert (pass_run / "runtime_sources").is_dir()
    assert (pass_run / "frames.jsonl").is_file()
    assert old_fail.is_dir()

    # Apply
    applied = prune_artifacts(
        tmp_path,
        apply=True,
        prune_runtime_sources=True,
        compress_jsonl=True,
        prune_failed_days=7,
        min_jsonl_bytes=100,
    )
    assert applied["applied"] is True
    assert applied["actual_reclaimed_bytes"] > 0
    assert not (pass_run / "runtime_sources").exists()
    assert not (pass_run / "frames.jsonl").exists()
    assert (pass_run / "frames.jsonl.gz").is_file()
    with gzip.open(pass_run / "frames.jsonl.gz", "rt", encoding="utf-8") as stream:
        assert stream.readline() == '{"frame":1}\n'
    assert (no_prov / "runtime_sources" / "mod.py").is_file()
    assert not old_fail.exists()
    assert old_unclassified.is_dir()

    inventory = audit_artifacts(tmp_path)
    assert inventory["run_count"] == 3
