"""Unified RM27 integration entry point; independent components stay versioned."""

# Existing root command/import paths remain supported during the workspace migration.
import sys as _sys
from pathlib import Path as _Path
_sim = _Path(__file__).resolve().parents[1] / "components/rm_uav_mujoco"
if _sim.is_dir() and str(_sim) not in _sys.path:
    _sys.path.insert(0, str(_sim))
