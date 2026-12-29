"""Use the same IMU and launch alignment to compare frame processing and native builds.

No commands. Estimator output is sealed to disk before the offline error pass.
Only the observation mask and a fixed 50 ms delivery clock are reproduced.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from .runtime.fusion import Perception
from .evaluate import distribution, lines
from .runtime.startup import DELAY, InertialStart, RELEASE_TICK
from .flight_sensors import write
from .scene import ORIGIN, STEP


def localize(folder, responses, path):
    optics = json.loads((folder/"optics.json").read_text())
    runtime = Perception(optics["mount"])
    launch = InertialStart()
    readings = iter(lines(folder/"observations.jsonl"))
    incoming = iter(lines(responses))
    admissions = Counter()
    alignment = None
    with path.open("x") as f:
        for i, packet in enumerate(lines(folder/"sensor_packets.jsonl")):
            now, imu = ORIGIN+i*STEP, np.asarray(packet["imu"])
            if packet["index"] != i or not np.isfinite(imu).all():
                raise ValueError("invalid IMU stream")
            runtime.inertial(now, i, imu)
            if alignment is None:
                launch.update(i, imu)
            if i >= 10 and i % 10 == 0:
                recorded, current = next(readings), next(incoming)
                row = current.get("localization", current.get("arm"))
                if (row["ts"]+DELAY != now or row["seq"] != i//10-1
                        or row["imu_end_ns"] != row["ts"]+STEP or row["ts"] != recorded["native"]["ts"]):
                    raise ValueError("misaligned source input")
                status = recorded["decision"]["status"]
                if status != "withheld":
                    status = runtime.camera(now, row)["status"]
                admissions[status] += 1
            out = runtime.state(now)
            result = dict(index=i, usable=out["usable"], reasons=out["reasons"])
            if i >= RELEASE_TICK and out["usable"]:
                R = np.asarray(out["R"])
                if alignment is None:
                    alignment = launch.align(out)
                    result.update(initial_dv=float(np.linalg.norm(launch.v-alignment[1]@out["v"])))
                shift, yaw = alignment
                result.update(p=shift+yaw@out["p"], R=yaw@R, v=yaw@out["v"], age_ms=out["age_ms"])
            else:
                result["usable"] = False
            write(f, result)
    if next(readings, None) is not None or next(incoming, None) is not None:
        raise ValueError("extra observations")
    return admissions


def evaluate(folder, states):
    setup = json.loads((folder/"offline.json").read_text())
    Q = np.array(setup["local_to_world"])
    rows = list(lines(states))
    actual = list(lines(folder/"physics.jsonl"))
    start = actual[RELEASE_TICK]["p"]
    valid = np.array([r["usable"] for r in rows])
    first = int(valid.argmax()) if np.any(valid) else len(rows)
    starts = np.flatnonzero(np.diff(np.r_[True, valid[first:], True].astype(int)) == -1)+first
    stops = np.flatnonzero(np.diff(np.r_[True, valid[first:], True].astype(int)) == 1)+first
    holes = [[x*.005, y*.005] for x, y in zip(starts.tolist(), stops.tolist(), strict=True)]
    values, keyframes = [], {}
    for i, (row, pose) in enumerate(zip(rows, actual, strict=True)):
        if row["index"] != i or pose["index"] != i:
            raise ValueError("unsynchronized evaluation")
        if not row["usable"]:
            continue
        difference = Q@row["p"]+start-pose["p"]
        velocity = Q@row["v"]-pose["v"]
        rot = Rotation.from_matrix(Q@row["R"]@np.array(pose["R"]).T)
        values.append(dict(position_mm=float(np.linalg.norm(difference)*1e3),
                           velocity_m_s=float(np.linalg.norm(velocity)), attitude_deg=float(np.degrees(rot.magnitude()))))
        if i in (first, 1100, 4600, 4988, 5200, len(rows)-1):
            keyframes[str(i*.005)] = values[-1]
    return dict(first_delivery_s=first*.005 if first < len(rows) else None, gaps_s=holes,
                initial_imu_disagreement_m_s=rows[first].get("initial_dv") if first < len(rows) else None,
                valid_ticks=int(valid.sum()), expected_after_start=len(rows)-first,
                errors={key:distribution(x[key] for x in values) for key in values[0]} if values else {},
                checkpoints=keyframes)


def run(folder, responses, out, check=False):
    out.mkdir()
    states = out/"states.jsonl"
    counts = localize(folder, responses, states)
    if check:
        for r, d in zip(lines(states), lines(folder/"decisions.jsonl"), strict=True):
            if r["usable"] != d["status"]["usable"]:
                raise ValueError("availability mismatch")
            if r["usable"]:
                for k in ("p", "v", "R"):
                    np.testing.assert_allclose(r[k], d["vio_input"][k], atol=1e-12, rtol=0)
    result = dict(admissions=counts, matched_flight_vio=check, **evaluate(folder, states))
    (out/"health.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(out.name, counts, result["first_delivery_s"], result["gaps_s"],
          result["initial_imu_disagreement_m_s"], result["errors"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("folder", "responses", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--check", action="store_true")
    run(**vars(parser.parse_args()))
