---
name: rm27-milestone-review
description: >-
  Use when reviewing Codex changes, a feature branch, or a major milestone completion in RM27 before merging.
  Performs a read-only-first code, architecture, scientific-honesty, and test audit against AGENTS.md and docs/MILESTONES.md.
---

# RM27 Milestone & Code Review

Run this review after a major Codex development round or milestone before merging changes into the main checkout.

## Rules

- **Read-only first:** Inspect diffs, files, and tests first; do not edit code or merge until the user confirms the findings (unless the user explicitly asks to fix issues immediately).
- **Evidence over claims:** Only report symbol names, file paths, and test counts directly observed in files and command outputs from this session.

## Audit Steps

1. **Scope & Diff Inspection**
   - Inspect `git status`, `git diff`, and `git log` on the target branch/worktree.
   - Compare modified paths against any dirty working tree in the main checkout (`/home/shiuhou/Projects/rm27_drones`) and check `.gitmodules` / submodule gitlink drift to flag overwrite risks before merging.

2. **Architecture & Code Quality Check**
   - Verify new simulation, scene, or mission execution code lives in `components/rm27_sim/` (or the owning component) rather than duplicating into the frozen 180 g root `rm27/`.
   - Flag hardcoded machine paths (`/home/...`), runtime `sys.path` edits, bare `assert` statements in production pipelines, duplicated XML/Plant/config helpers, monolithic functions mixing I/O with state machines, and uncached schema validators.
   - Flag redundant source-file copies into output folders (e.g., `runtime_sources/`) when `provenance.json` SHA-256 digests suffice.

3. **Scientific Honesty & Milestone Gate Audit**
   - Cross-check claims against [AGENTS.md](../../../AGENTS.md), [docs/MILESTONES.md](../../../docs/MILESTONES.md), and [contracts/v0.1.0/README.md](../../../contracts/v0.1.0/README.md).
   - Verify `GROUND_TRUTH`, synthetic estimates, or scheduled releases are never presented as sensor-closed-loop or real-aircraft accuracy.
   - Verify vehicle/field regimes (`180 g / RMUC2026`, `Ver2 150 g`, `ASM2 142 g`, `quad-132p6g`) are kept separate.
   - Verify claimed numbers match `summary.json` (`passed: true`), denominators, failure counts, and actual test outputs without hiding `FAIL`, `BLOCKED`, or `SKIP` results.

4. **Verification Run**
   - Run relevant offline checks using `/home/shiuhou/venvs/mujoco/bin/python`:
     - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/test_*.py -q`
     - Portable contract tests under `tests/contracts/`
     - Affected component suites (e.g., `PYTHONPATH=components/rm27_non_rl ... pytest components/rm27_non_rl/tests -q`)
   - Report exact pass/skip/fail/blocked scopes separately.

## Output Format

Present findings grouped into:
1. **Blockers (Must Fix Before Merge)**
2. **Quality & Maintainability Debt (Recommended)**
3. **Merge & Conflict Risk Assessment**
4. **Verified Test Results & Uncovered Scope**
