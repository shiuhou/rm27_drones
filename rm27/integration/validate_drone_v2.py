"""Compatibility entry; implementation lives in rm_uav_mujoco."""
import importlib
import runpy
import sys
if __name__ == "__main__":
    runpy.run_module("rm27_sim.integration.validate_drone_v2", run_name="__main__")
else:
    sys.modules[__name__] = importlib.import_module("rm27_sim.integration.validate_drone_v2")
