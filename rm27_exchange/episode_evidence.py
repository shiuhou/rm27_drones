"""Read-only integrity checks for Stage 1 results. No policy or simulator imports."""
from pathlib import Path
import math

import numpy as np

from .validation import read_json


def check_episode(path):
    """Verify the recorded arrays and accounting without awarding a task result."""
    path = Path(path)
    summary = read_json(path / "summary.json")
    config = read_json(path / "config.json")["rl"]
    if summary.get("execution_status", "COMPLETE") != "COMPLETE":
        raise ValueError("not a complete episode")
    if not config.get("task_id") or config["task_id"] != summary.get("task_id"):
        raise ValueError("task identity mismatch")
    dt = config["physics_dt_s"]
    if type(dt) not in (int, float) or not math.isfinite(dt) or dt <= 0:
        raise ValueError("invalid physics step")
    with np.load(path / "trajectory.npz", allow_pickle=False) as archive:
        required = {"initial_integration_state", "time_s", "physics_substeps", "qpos", "qvel",
                    "motor_state_N", "motor_commands_N", "observation", "action_requested_ctbr", "reward"}
        if required.difference(archive.files) or len(set(archive.files)) != len(archive.files):
            raise ValueError("missing or duplicate trajectory arrays")
        times, steps = archive["time_s"], archive["physics_substeps"]
        if times.ndim != 1 or not times.size or steps.shape != times.shape or steps.dtype.kind not in "iu":
            raise ValueError("invalid time or step array")
        for key in required:
            values = archive[key]
            if values.dtype.kind not in "iuf" or not values.size or not np.isfinite(values).all():
                raise ValueError(f"invalid or nonfinite {key}")
            if key == "initial_integration_state":
                if values.ndim != 1:
                    raise ValueError("invalid initial state")
                continue
            rank = 1 if key in ("time_s", "reward", "physics_substeps") else 2
            if values.ndim != rank or len(values) != len(times):
                raise ValueError(f"trajectory shape mismatch for {key}")
        if archive["action_requested_ctbr"].shape[1] != 4:
            raise ValueError("expected four requests per frame")
        if steps[0] != 0 or np.any(steps[1:] <= 0):
            raise ValueError("invalid initial or subsequent step count")
        delta = np.diff(times.astype(float))
        if np.any(delta <= 0) or not np.allclose(delta, dt * steps[1:], atol=1e-12, rtol=0):
            raise ValueError("trajectory interval mismatch")
        total = sum(map(int, steps))
        count = summary.get("completed_physics_intervals")
        if type(count) is not int or total != count:
            raise ValueError("summary interval count mismatch")
        elapsed = summary.get("episode_elapsed_s")
        if type(elapsed) not in (float, int) or not math.isclose(
                float(times[-1]) - float(times[0]), elapsed, abs_tol=1e-9, rel_tol=0):
            raise ValueError("summary elapsed time mismatch")
        return {"data_integrity": "VERIFIED", "frames": len(times), "intervals": total,
                "task_assessment": "NOT_RUN", "policy_replay": "NOT_RUN"}
