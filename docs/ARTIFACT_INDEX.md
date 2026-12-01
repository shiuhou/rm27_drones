# Artifact index

This is a read-only inventory of the local `artifacts/` directory. It is an orientation aid, not an approval to delete or move runs. Generated from the checkout on 2026-10-16.

## Inventory

- Directories: **356**
- Total size: **48.91 GiB**
- With `summary.json`: **305**
- `passed: true`: **241**
- `passed: false`: **64**
- No判定結果（沒有 summary 或無 passed 欄位）: **51**

`passed: true` is evidence for that recorded run only; it does not certify the current implementation or a real flight.

## Name groups

| Prefix | Count |
|---|---:|
| `distill` | 49 |
| `contact` | 34 |
| `phase3` | 34 |
| `dart` | 27 |
| `corridor` | 26 |
| `micro` | 23 |
| `armor` | 21 |
| `phase5` | 21 |
| `teacher` | 21 |
| `maneuver` | 16 |
| `phase4` | 15 |
| `cad` | 9 |
| `base` | 8 |
| `route` | 8 |
| `isolated` | 7 |
| `drone` | 6 |
| `dock` | 5 |
| `marker` | 5 |
| `vsl` | 4 |
| `ver2` | 2 |
| `ardupilot` | 1 |
| `log` | 1 |
| `mjcf_staging` | 1 |
| `my` | 1 |
| `new` | 1 |
| `profile` | 1 |
| `px4` | 1 |
| `reorg` | 1 |
| `reports` | 1 |
| `requirements` | 1 |
| `s0` | 1 |
| `slam` | 1 |
| `smooth` | 1 |
| `whole` | 1 |

## Largest directories

| Directory | Size (MiB) | Summary | Passed |
|---|---:|---|---|
| `s0-batch-01` | 1873.3 | yes | true |
| `base-preview-v2` | 1092.1 | no | unknown |
| `whole-teacher-01` | 1040.7 | yes | true |
| `slam-recovery-audit-20260922` | 965.4 | yes | true |
| `route-flight-reviewed` | 932.2 | yes | true |
| `route-flight-03` | 930.2 | yes | true |
| `contact-v2-confirmatory-20260924` | 668.6 | yes | true |
| `maneuver-confirmatory-01` | 573.1 | yes | true |
| `phase5-sitl-correct-all-01` | 559.4 | yes | true |
| `phase5-sitl-correct-velocity-01` | 559.4 | yes | false |
| `phase5-sitl-correct-attitude-01` | 559.4 | yes | false |
| `phase5-sitl-correct-position-01` | 559.4 | yes | false |
| `phase4-unshaped-truth-01` | 558.8 | yes | true |
| `phase4-unshaped-telemetry-01` | 558.1 | yes | false |
| `phase5-sitl-externalnav-01` | 553.6 | yes | true |
| `contact-arena-selected-v2-20260923` | 540.9 | yes | true |
| `contact-arena-full-v2-20260923` | 540.9 | yes | true |
| `contact-arena-development-01` | 540.9 | yes | true |
| `contact-arena-20260923-042018` | 540.5 | yes | false |
| `marker-smooth-flight-study-20260930-final` | 529.2 | yes | true |

## Runs without `summary.json`

- `_local` (local diagnostic and standalone visual files)
- `ardupilot-research-inventory-20261010-01`
- `base-audit`
- `base-comparison`
- `base-preview-v2`
- `base-target-blue-v1`
- `base-target-v1`
- `base-target-v2`
- `base-target-v3`
- `base-target-v4`
- `cad-drone-v2-annotated-20261013-01`
- `cad-drone-v2-coreboard-minimal-20261013-01`
- `contact-v2-development`
- `dart-interception-aligned-halfstep-20261009-v1`
- `dart-interception-aligned-render-20261009-v1`
- `dart-interception-dock-render-20261007-v1`
- `dart-interception-dock-render-20261007-v2`
- `dart-interception-render-20261007-v1`
- `dart-interception-render-20261007-v2`
- `dart-interception-render-20261007-v3`
- `dart-interception-render-20261007-v4`
- `dart-interception-render-20261007-v5`
- `dart-interception-render-20261007-v6`
- `dart-interception-render-20261007-v7`
- `dart-interception-render-20261007-v8`
- `distill-comparison-01`
- `distill-comparison-final-01`
- `dock-final`
- `dock-profile-01`
- `dock-v1`
- `dock-v2`
- `drone-cad-20260916`
- `drone-v2-runtime-20261013-01`
- `drone-v2-runtime-20261013-02`
- `isolated-dock-base-20260916`
- `isolated-dock-base-20260916-v2`
- `micro-flight-20260912-154117`
- `mjcf_staging`
- `new-dock`
- `phase3-frozen-01`
- `px4-migration-research-20261010-01`
- `reorg-check-20260920`
- `reports`
- `requirements-progress-report-20261011-01`
- `route-20260912-221535`
- `route-analysis-03`
- `ver2-user-dock-20261013-01`
- `vsl-1a-0921-20260921`
- `vsl-1a-0921-20260921b`
- `vsl-2-0921-canonical-20260921`
- `vsl-2-0921-canonical-20260921b`

## Cleanup boundary

- Keep original run directories until their evidence role is reviewed.
- Do not infer disposability from age, name, size or `passed: false` alone.
- Before any move or deletion, record the selected paths and verify root and nested Git status separately.

## Local model deduplication — 2026-11-23

User-approved cleanup shared 133 historical `.mjb` paths in 10 SHA-256-identical
groups across root `artifacts/` and `components/rm27_sim/artifacts/`, releasing
29.26 GiB. Only duplicate models at least 1 MiB were selected. Paths and model
bytes are preserved; 123 copies now use hard links, with all 133 paths read-only
(`0444`). The dated inventory above remains a pre-cleanup snapshot.

The filesystem does not support copy-on-write cloning. These hard links share
contents, permissions and timestamps: **do not run `chmod +w` on a shared model
and then edit it in place**. To modify one model, make an independent copy,
make that copy writable and atomically replace only the intended path. New
experiments should continue using new output directories.

Verification: all 133 path hashes remained identical and ordinary write opens
were refused; all 10 distinct models loaded before and after cleanup using
MuJoCo 3.12.0 and the existing replay loader where applicable, with identical
model dimensions, timestep and mass summaries. No physics stepping, new flight
run or full replay campaign was performed. Recorded traces and result files
were retained.
