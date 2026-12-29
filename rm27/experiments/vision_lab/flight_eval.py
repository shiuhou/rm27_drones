"""Evaluate exited T14 runs only. No integration, control interface, frame fit or calibration.

This is a private, longer-route comparison. It shares native scoring rules for
surface kinematics and recovery, not the PX4 transport or the short navigation box.
"""
import argparse
from pathlib import Path
from rm27_non_rl.sensor_mission.assets import read
from rm27_non_rl.sensor_mission.evaluate import require
from .flight_sensors import write
from .evaluation.evidence import records
from .evaluation.sensing import sensing, verify_reacquisition, stats as stats, range_list as range_list
from .evaluation.physical import physical_run


def run(scene, roof, folder, out):
    result = read(folder/"result.json")
    require(result["status"] not in {"INCOMPLETE", "HARNESS_DEFECT"}, "not an exited usable trial")
    setup = read(folder/"offline.json")
    out.mkdir()
    decisions, physical, readings = [list(records(folder/f"{key}.jsonl"))
                                     for key in ("decisions", "physics", "observations")]
    require(len(decisions) > 500 and abs(decisions[-1]["t"]-result["t"]) < 1e-8, "truncated run")
    verify_reacquisition(folder, read(folder/"registration.json"), decisions, readings)
    measurements, fresh, Q, start = sensing(out, decisions, physical, setup, readings)
    motion = None
    if read(folder/"registration.json")["mode"] == "field_route":
        motion = physical_run(scene, roof, folder, setup, physical, decisions, fresh, Q, start)
    with (out/"evaluation.json").open("x") as f:
        write(f, dict(physical=motion, perception=measurements, sensor_result=result))
    print(folder.name, result["status"], measurements["position_mm"])
    if motion:
        print({k: v for k, v in motion.items() if k != "first_records"})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("scene", "roof", "folder", "out"):
        p.add_argument(key, type=Path)
    run(**vars(p.parse_args()))
