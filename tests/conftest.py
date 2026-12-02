"""Root pytest configuration: keep root packages ahead of subdirectory scripts."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import research  # noqa: E402,F401 — prevent onboard/python/research.py from shadowing root package
