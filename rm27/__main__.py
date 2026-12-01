"""Compatibility entry; root maintenance subcommands run locally, simulation delegates to rm27_sim."""
import importlib
import runpy
import sys


def _run_root_cli():
    if len(sys.argv) > 1 and sys.argv[1] in ("doctor", "artifacts-gc"):
        subcmd = sys.argv[1]
        sys.argv = [f"{sys.argv[0]} {subcmd}", *sys.argv[2:]]
        if subcmd == "doctor":
            from .integration.doctor import main as submain
        else:
            from .experiments.artifacts_gc import main as submain
        raise SystemExit(submain())
    runpy.run_module("rm27_sim.__main__", run_name="__main__")


if __name__ == "__main__":
    _run_root_cli()
else:
    sys.modules[__name__] = importlib.import_module("rm27_sim.__main__")
