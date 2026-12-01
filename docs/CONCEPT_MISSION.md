# Smooth mission concept animation

This independent animation illustrates dock takeoff → base target touch → separation → return near the dock. It does not run a controller, SITL or physics integration. The approach is one uninterrupted segment, with no intermediate stop or reversal. Roll and pitch stay zero; position and yaw use quintic easing with continuous velocity and acceleration at phase boundaries. Touch is staged geometrically without impact response. The return ends in a hover, not a landing.

The scene is copied from the existing dart-interception binary model. Its original files are not modified. The dart is hidden. The aircraft and scene are historical visualization assets, not the current Ver2 engineering baseline. The forward camera is illustrative, not a calibrated hardware camera.

From `/home/shiuhou/Projects/rm27_drones`, open the animation on a graphical desktop:

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.concept_mission view artifacts/concept-mission-continuous-20261018 --camera fpv
```

Space pauses; `1` selects following view, `2` overview, `6` first person. Playback stops at the final hover; relaunch to replay.

The output directory includes `fpv.mp4`, `follow.mp4`, selected PNG frames, the independent `model.mjb`, sampled poses in `animation.npz`, and `summary.json`. A passing summary verifies animation output only, not aircraft capability.

To regenerate into a **new** directory:

```bash
MUJOCO_GL=egl /home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.concept_mission build --output artifacts/concept-mission-new
```

The source model must exist at `artifacts/dart-interception-aligned-20261009-v1/model.mjb`. Local artifacts are not stored in Git.
