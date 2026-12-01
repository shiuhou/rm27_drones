---
name: rm27-repo-hygiene
description: >-
  Use periodically or after major milestones to audit RM27 cross-repo worktrees,
  keep report.md trimmed with docs/archive/, and safely reclaim redundant artifact or workspace disk space.
---

# RM27 Cross-Repo Hygiene, Docs & Space Audit

Run this workflow to prevent documentation bloat, orphaned worktrees, and disk-space accumulation across the RM27 root and sibling directories.

## Rules

- **Audit first, mutate only after confirmation:** Never delete directories, prune worktrees, or run `artifacts-gc --apply` outside the active worktree without first presenting the inventory and getting user confirmation.
- **Preserve provenance & data:** Never delete `summary.json`, `provenance.json`, raw flight logs (`.BIN`/`.ulg`), CAD sources, or datasets without explicit approval.

## Steps

1. **Workspace & Submodule Health**
   - Run `python -m rm27 doctor --json` (using `/home/shiuhou/venvs/mujoco/bin/python`) to inspect dependencies, `configs/*.json`, `contracts/v0.1.0/`, symlinks, and submodule initialization status.
   - Run `git worktree list` on root and active components (`rm27_sim`, `rm27_vio`, `rm27_drone_px4`) and `git status --short` on each to flag stale, detached, or dirty worktrees.

2. **Documentation & `report.md` Bloat Check**
   - Check `report.md` line count and sync against `docs/MILESTONES.md` and latest component results.
   - Ensure `report.md` stays concise, self-contained, and free of numbered copies (`report-v2`, etc.); propose moving verbose dated run logs or appendices verbatim into `docs/archive/`.
   - Verify no new duplication emerged across `README.md`, `START_HERE.md`, `docs/`, and `baselines/`.

3. **Artifact & External Directory Space Audit**
   - Run dry-run inventory:
     `python -m rm27 artifacts-gc --root <artifacts_dir> --prune-runtime-sources --compress-jsonl`
   - Before suggesting `--compress-jsonl --apply`, confirm downstream readers in that checkout support `.jsonl.gz` (e.g., `open_jsonl`).
   - Inspect parent sibling directories (e.g., `~/Projects/`) read-only for unreferenced research trees, retired hardware branches (such as M3C), duplicate archives, or unpacked zip copies, categorizing each as **Keep**, **Archive**, or **Safe to Delete**.

4. **Controlled Execution & Post-Check**
   - After user confirmation:
     - Remove registered git worktrees with `git worktree remove` (not raw `rm -rf`).
     - Run `artifacts-gc --apply` for approved cleanup actions.
     - Re-run `python -m rm27 doctor` and affected tests to confirm workspace integrity.
