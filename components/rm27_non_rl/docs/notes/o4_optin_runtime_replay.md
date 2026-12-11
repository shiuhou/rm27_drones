# O4 opt-in runtime replay

This replay exercises the tracked `completed_endpoint_hold=true` seam through
the handmade `FlightRuntime` and `PostRecoveryContinuation` fixture. It uses
delivered fixture estimates and the existing tracker; it does not integrate a
plant, call MuJoCo/native scoring, or use Ground Truth as controller input.

The replay compares the default-off and opt-in first continuation command,
then moves the fixture's delivered estimate to the registered continuation goal
and advances the runtime to the endpoint. It requires:

- first command rate and motor differences of zero between baseline and opt-in;
- completion after the registered hold;
- endpoint support lead capped to zero at the endpoint;
- `CONTINUATION_REFERENCE_DOMAIN_EXPIRED` after the endpoint.

The result is a runtime-seam check, not contact, recovery, continuation-flight,
PX4 or native evidence.

## Reproduce

```bash
cd /home/shiuhou/Projects/rm27_drones
PYTHONPATH=/home/shiuhou/Projects/rm27_drones \
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  components/rm27_non_rl/docs/notes/o4_optin_runtime_replay.py \
  --output components/rm27_non_rl/.agents/runs/o4_optin_runtime_replay_01/replay.json
```

Expected counters are `physics_steps=0`, `native_launches=0`,
`scorer_calls=0`, `truth_for_control=false`, `formal_authority=false`, and
`hardware_operations=0`.
