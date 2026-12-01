# Simulation compatibility and historical sources

Current MuJoCo plant, rendering, replay and model implementations belong to
[`rm27_sim`](../../components/rm27_sim/README.md). Migrated modules here delegate
to that component; retained root experiments keep their documented scope.

The frozen G1 ArduPilot–MuJoCo baseline is indexed under
`rm27/autopilot/baselines/`; its evidence remains separate from current models.
`field/` preserves the old RMUC2026 upstream and `legacy/` isolates M0–M4 sources.
Current field selection uses `configs/field.json`; asset identities and compatibility
boundaries are described in the [repository map](../../docs/REPOSITORY_MAP.md).
