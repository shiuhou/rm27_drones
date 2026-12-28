"""Open-loop command comparison on retained estimates. Does not advance the plant."""
import argparse
import json
from pathlib import Path

import numpy as np
from rm27_non_rl.asm2_contact_control import _limit_norm, _reference_angular_velocity
from rm27_non_rl.geometry import _compiled_contact_geometry
from rm27_sim.simulation import asm2

from .departure import state_at
from .evaluate import lines
from .field_route import FieldRoute, measured
from .flight_sensors import write
from .roof import load_roof


def recover(folder, meta, cfg, geometry, enabled):
    receipt = json.loads((folder/"route.json").read_text())
    if receipt["release_s"] is None:
        raise ValueError("missing release")
    r = FieldRoute(meta, cfg, geometry, release_lead=enabled)
    tracker = r.tracker
    r.release_t = receipt["release_s"]
    r.phase = "RELEASE"
    for row in lines(folder/"decisions.jsonl"):
        if row["stop"]:
            break
        t = row["t"]
        if row["phase"] == "PARKED":
            continue
        if t < r.release_t:
            if any(a["phase"] == "QUERY" and t == a["t"] for a in receipt["events"]):
                r.target = measured(t, row["estimate"])
            # Rebuild command-side motor lag and the reference-rate limiter
            # from already issued requests. Never use measured simulator motors.
            tracker.expected_activation += (1.-tracker.activation_decay)*(
                np.asarray(row["motors"])-tracker.expected_activation)
            a, j = map(np.asarray, row["pvaj"][2:])
            raw = _limit_norm(_reference_angular_velocity(a, j), tracker.rate_limit)
            tracker.reference_rate += _limit_norm(raw-tracker.reference_rate, tracker.reference_rate_step)
            continue
        if row["phase"] not in ("RELEASE", "RECOVERY") or t-r.release_t > .36:
            break
        e = {k: np.asarray(v) if k in ("p", "v", "R", "omega") else v
             for k, v in row["estimate"].items()}
        state = state_at(t, e)
        if r.initial_v is None:
            r.initial_v = state.velocity.copy()
        r.recover(state)
        action, motors, clipped = tracker.command(state, r.ref, t)
        command = np.r_[action.collective_force_N, action.body_rates_flu_rad_s]
        if not enabled:
            np.testing.assert_allclose(command, row["ctbr"], rtol=0, atol=1e-12)
            np.testing.assert_allclose(motors, row["motors"], rtol=0, atol=1e-12)
        gap = r.sample["clearance_gate"]
        if gap["blend_weight"] > 0 and not (gap["estimated_rotation_gap_m"] >= gap["required_gap_m"] >= .005):
            raise ValueError("unsafe arc")
        yield dict(t=t, ctbr=command, motors=motors, clipped=clipped,
                   rate_limited=tracker.rate_limited, gate=gap)


def run(scene, roof, folder, out):
    cfg = json.loads((folder/"gates.json").read_text())
    if json.loads((folder/"registration.json").read_text()).get("release_lead"):
        raise ValueError("requires unmodified reference requests")
    m, mapping, _ = load_roof(roof, scene)
    meta = json.loads((asm2.ROOT/"data/shared_aircraft/v1.0.0/models/plant.json").read_text())
    plant = asm2.Plant(m, meta, {})
    geometry = _compiled_contact_geometry(plant, asm2.ContactScorer(plant, mapping, meta, cfg))
    out.mkdir()
    report = {}
    for enabled in (False, True):
        rows = list(recover(folder, meta, cfg, geometry, enabled))
        name = "lead" if enabled else "recorded"
        with (out/(name+".jsonl")).open("x") as log:
            for r in rows:
                write(log, r)
        commands = np.array([r["ctbr"] for r in rows])
        motors = np.array([r["motors"] for r in rows])
        crossing = next((r["t"] for r in rows if r["ctbr"][2] >= 2.), None)
        report[name] = dict(rows=len(rows), peak_rate=float(np.linalg.norm(commands[:, 1:], axis=1).max()),
                            pitch_2_s=crossing, min_motor=float(motors.min()),
                            upper_motor_reserve_N=float(meta["max_rotor_thrust_N"]-motors.max()),
                            clipped=sum(bool(r["clipped"]) for r in rows))
    (out/"summary.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("scene", "roof", "folder", "out"):
        parser.add_argument(key, type=Path)
    run(**vars(parser.parse_args()))
