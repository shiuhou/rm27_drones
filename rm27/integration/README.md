# Integration compatibility entry points

These modules delegate scene composition, dock/base/aircraft conversion and
model checks to [`rm27_sim.integration`](../../components/rm27_sim/rm27_sim/integration/).
Existing `python -m rm27` commands remain supported; this directory does not
own a second scene implementation. Cross-component contract adapters and
handover orchestration live in [`rm27_exchange/`](../../rm27_exchange/).

The delegated Ver2 conversion and validation entries preserve the historical
150 g model selected by `configs/drone_v2.json`; `configs/drone.json` retains
an older 180 g proxy. The current canonical native verification baseline is
ASM2 v1.0.0 (142 g), identified in the [shared aircraft catalog](../../data/shared_aircraft/README.md).
These assets and their experiment results are not interchangeable. Ver2 commands
and limits remain in [DRONE_V2_SIMULATION](../../docs/DRONE_V2_SIMULATION.md).
