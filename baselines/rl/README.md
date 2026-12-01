# RL baseline handoff

## Purpose

This line develops learned flight and contact policies through the current
Two-Stage PPO research route. Teacher, imitation and distillation studies are
historical experiments, not mandatory architecture. PX4 firmware, VIO, camera
calibration and real-flight qualification remain separate responsibilities.

## Current implementation

- Local repository: [`components/rm27_RL/`](../../components/rm27_RL/README.md);
  use its current SPEC/DESIGN and activity plan to select a task, not a historical
  branch name. The separately documented 4090 `phase4-meaningful` baseline is a
  different consumer identity; local results do not qualify that baseline.
- Cross-component adapters: `rm27_exchange/`; retained root policy experiments
  are under `rm27/experiments/`. `rm27/integration/` delegates scene composition
  to the shared simulator.
- Local implementation: `components/rm27_RL/src/rm27_contact_rl/` and `configs/`;
  the component's `.agents/docs/SPEC.md` and `.agents/docs/DESIGN.md` identify
  current tasks. Shared Physics comes from Sim in this working checkout;
  historical published revisions may instead retain `packages/physics/`.

## Configuration, checks and evidence

- Configurations: `components/rm27_RL/configs/` and root
  `configs/contact_phase3/`, `configs/contact_teacher*.json`.
- Component checks: `components/rm27_RL/tests/`.
- Root integration checks: `tests/test_contact_*.py`, policy and deployment
  tests that explicitly consume the learned-policy interfaces.
- Generated evidence: component `artifacts/` and root
  `artifacts/distill-*`, `artifacts/teacher-*`, `artifacts/phase3-*`.

## Verified and unresolved

- Verified: the repository has reproducible software and simulation paths for
  the recorded RL studies; each report identifies its own run and evaluation
  set.
- Unresolved: learned-policy results remain simulation evidence. They do not
  establish PX4 deployment, camera/VIO robustness, motor identification or
  real-aircraft safety.
- Keep checkpoint provenance, seed, train/evaluation split, plant revision and
  truth-versus-estimated inputs with every new result.

## Start here

Read `components/rm27_RL/AGENTS.md`, then its `SPEC.md` and `DESIGN.md`. For a
root mission integration, read `docs/INTEGRATION.md` and the relevant current
experiment report before changing the adapter.
