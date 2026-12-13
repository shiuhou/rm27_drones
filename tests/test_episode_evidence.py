import json

import numpy as np
import pytest

from rm27_exchange.episode_evidence import check_episode


@pytest.mark.parametrize("defect", [None, "qpos", "reward", "time_s", "initial_integration_state",
                                    "count", "step", "initial", "tail", "shape", "partial"])
def test_episode_integrity_never_promotes_a_verdict(tmp_path, defect):
    arrays = {k: np.zeros((2, 4)) for k in ("qpos", "qvel", "motor_state_N", "motor_commands_N",
                                             "observation", "action_requested_ctbr")}
    arrays.update(initial_integration_state=np.zeros(8), time_s=np.array([0., .001]),
                  reward=np.zeros(2), physics_substeps=np.array([0, 1]))
    result = dict(task_id="test", completed_physics_intervals=1, episode_elapsed_s=.001, passed=False)
    if defect in arrays:
        arrays[defect][-1] = np.nan
    if defect == "count":
        result["completed_physics_intervals"] = 9001
    if defect == "step":
        arrays["physics_substeps"][1] = 2
    if defect == "initial":
        arrays["physics_substeps"][0] = 9000
    if defect == "tail":
        arrays["motor_state_N"] = arrays["motor_state_N"][:1]
    if defect == "shape":
        arrays["reward"] = np.zeros((2, 1))
    if defect == "partial":
        result["execution_status"] = "PARTIAL"
    np.savez(tmp_path / "trajectory.npz", **arrays)
    (tmp_path / "config.json").write_text(json.dumps({"rl": dict(task_id="test", physics_dt_s=.001)}))
    (tmp_path / "summary.json").write_text(json.dumps(result))
    if defect:
        with pytest.raises(ValueError):
            check_episode(tmp_path)
    else:
        evidence = check_episode(tmp_path)
        assert evidence["intervals"] == 1 and evidence["task_assessment"] == "NOT_RUN"
