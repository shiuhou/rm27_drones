"""Compatibility entry; root integration utilities coexist with rm27_sim.integration."""
import importlib
import importlib.util
import runpy

if __name__ == "__main__":
    runpy.run_module("rm27_sim.integration", run_name="__main__")
elif importlib.util.find_spec("rm27_sim") is not None:
    _sim_integration = importlib.import_module("rm27_sim.integration")
    for _p in _sim_integration.__path__:
        if _p not in __path__:
            __path__.append(_p)
