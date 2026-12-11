# NR-0 Non-RL evaluation contract audit

**Status:** PASS, first implementation checkpoint  
**Scope:** private contract and adapter semantics only; no controller, scorer threshold, RL interface, native flight, hardware or authority change.

This audit implements the first accepted step from the evaluation-correction review. It checks the existing evaluator and adapter against the current Non-RL SPEC. The six cases below are contract cases, not flight results.

| Case | Source check | Expected decision | Reason |
|---|---|---|---|
| qualified complete native stream | `components/rm27_sim/tests/test_contact_adapter.py::test_complete_native_collision_stream_maps_all_four_terms` | all five Q terms `PASS` | lossless all-geometry stream with contact, clearance, separation and stable hold |
| incidental aircraft-part contact under v1 | `...::test_outcome_profile_keeps_incidental_aircraft_contact_diagnostic` | no automatic forbidden event | `rm27.contact_outcome.v1` records the part contact diagnostically |
| target-only interval stream | `...::test_complete_target_stream_does_not_claim_all_geometry_clearance` | `Q_contact`, `Q_clearance`, `Q_complete` `BLOCKED` | target-only coverage cannot establish all-geometry clearance |
| missing interval stream | `...::test_missing_stream_stays_blocked` | `Q_complete` `BLOCKED` | absent raw coverage is fail-closed |
| private outcome timing mapping | `...::test_private_px4_outcome_times_map_separation_and_recovery` | all five Q terms `PASS` in scoped private mapping | source identity and private profile are retained; this is not formal authority |
| malformed or masked evaluation | `tests/contracts/fixtures/evaluation-forbidden-masked.json`, `evaluation-incomplete-coverage.json` | semantic contract rejection | forbidden events and incomplete coverage cannot be hidden by aggregate PASS |

The legacy profile remains the default for historical callers. The v1 outcome profile does not create an aircraft-part blacklist, and this audit does not relabel historical legacy results. `Q_complete` remains the conjunction of contact, clearance, separation and stable recovery under the existing contract; continuation is reported separately.

## First checkpoint result

The repository already contains the required adapter and semantic checks for the first five cases. The focused regression command and result are recorded in the adjacent ignored run directory:

`components/rm27_non_rl/.agents/runs/nr0_evaluation_contract_audit_01/`

The malformed/masked cases are retained as contract negatives. The focused run completed with **11 passed** and **285 semantic subtests passed**. A PASS from this audit means the evaluator semantics are wired and fail closed; it does not qualify a mission, a held-out family, a PX4 flight or hardware.

