"""Root compatibility modules must resolve to the same types as the component."""
from importlib import import_module


def test_legacy_vision_exports_are_identical():
    for old, new, names in (
        ("perception.planar_target", "geometry", "Camera Observation measure_square solve_plane"),
        ("perception.planar_target", "detectors.plate", "FixedGraphic"),
        ("perception.graphic_strip", "detectors.partial", "PrintedEdge"),
        ("perception.dock_tags", "detectors.april_tag", "DockTags TagFrame"),
        ("perception.downward_flow", "flow", "DownwardFlow Flow"),
        ("perception.flow_window", "flow", "FlowWindow WindowResult"),
        ("experiments.vision_lab.rectification", "rectification", "Rectifier RectifiedSource"),
    ):
        legacy = import_module("rm27." + old)
        implementation = import_module("rm27_tracking." + new)
        for name in names.split():
            assert getattr(legacy, name) is getattr(implementation, name)


def test_checkout_tracking_import_without_bootstrap(tmp_path):
    """No inherited PYTHONPATH, installed wheel or prior rm27 import."""
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-IS", "-c", """
from pathlib import Path
import sys
root = Path(sys.argv[1])
sys.path.insert(0, str(root))
import rm27_tracking
source = root / 'components/rm27_tracking_rk3576/src'
assert Path(rm27_tracking.__file__).resolve() == source / 'rm27_tracking/__init__.py'
import rm27
assert str(source) not in sys.path
""", str(root)], cwd=tmp_path, check=True)
