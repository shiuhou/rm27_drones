# Root configuration

This directory contains the selected RM27 scene, vehicle, target, dynamics,
hardware and experiment configurations. Configuration files are reviewed
inputs to `rm27/`; they are not scratch output.

Keep measured values, engineering estimates and unknowns explicitly labeled.
Do not copy simulated gains or provisional dynamics into real hardware files.

The current shared aircraft is **ASM2 v1.0.0**. Its MuJoCo model paths and
hashes are in [the aircraft index](../data/shared_aircraft/aircraft.json).
`drone_v2.json` records the 150 g Ver2 CAD aircraft and `scene_v2.json` selects it
for the existing Ver2 development dock build.
`field.json` selects the repaired moving-base RMUC2027 field and pins its runtime hashes.
The slide holds center by default; motion requires an explicit target command.
`drone.json`, `dynamics_provisional.json` and `scene.json` retain the historical
180 g research proxy, so old experiments are not silently reinterpreted.
`real_hardware.json` records the latest user statements separately from either
simulation's unmeasured inertia, propulsion and contact assumptions.
