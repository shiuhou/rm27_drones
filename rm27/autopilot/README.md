# Autopilot layer

This namespace retains the root project's historical ArduPilot/SITL boundary.
It contains adapters and launch contracts, while the ArduPilot source checkout
under `vendor/` and the verified G1 bridge under `baselines/` retain their
independent Git history.

Its legacy runners use ArduPilot. Current PX4 firmware adapters belong to
[`components/rm27_drone_px4/`](../../components/rm27_drone_px4/README.md),
simulation execution belongs to `components/rm27_sim/`, and the independent
FF1 mission belongs to [`onboard/`](../../onboard/README.md#pc-asm2-光流測距首飛驗證).
The recorded ASM2 142 g optical-flow/range PX4 SITL result is separate from
the frozen ArduPilot baseline and from real-aircraft qualification.
The [PX4 migration study](../../docs/PX4_MIGRATION_RESEARCH.md) preserves its
original board/protocol findings; its historical scope does not describe all
later PX4 work.
