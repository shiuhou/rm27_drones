"""Compatibility entry for the standalone simulator."""
import importlib, runpy, sys
if __name__ == "__main__":
    runpy.run_module("rm27_sim.simulation.plot_micro_flight", run_name="__main__")
else:
    sys.modules[__name__] = importlib.import_module("rm27_sim.simulation.plot_micro_flight")
