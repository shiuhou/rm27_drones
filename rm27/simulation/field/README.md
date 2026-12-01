# Field assets

`rmuc2026_battlefield_mjcf/` is the historical upstream battlefield used by
`configs/scene.json` and frozen runs. Preserve its pinned revision for replay.

Current development selects the RMUC2027 runtime bundle in
`components/rm_mjcf/rmuc2027_moving_base_mjcf/` through `configs/field.json`;
`configs/scene_v2.json` is the explicit Ver2 dock scene. Composition belongs to
`rm27_sim.integration`; root entry points are compatibility wrappers. Do not edit
upstream models to add task objects. Visual presence alone establishes neither
collision semantics nor navigation or contact acceptance on the new terrain.
