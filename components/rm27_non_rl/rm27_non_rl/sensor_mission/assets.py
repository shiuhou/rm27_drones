"""Read registered scenario inputs and write trial receipts."""

import json, hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent


def workspace_root():
    """Resolve only the owning checkout, never an unrelated ancestor of a venv."""
    component = HERE.parent.parent
    root = component.parent.parent
    if component != root / "components/rm27_non_rl" or not (root / "components/rm27_sim").is_dir():
        raise FileNotFoundError("RM27 workspace with Non-RL and Sim sources required for registered assets")
    return root


def __getattr__(name):
    # Source-based experiment scripts import ROOT. Standalone I/O needs no checkout.
    if name == "ROOT":
        return workspace_root()
    raise AttributeError(name)


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def scene_directory(registration):
    """New private runs load their isolated MJB. Legacy receipts retain their original location."""
    root = workspace_root()
    source = root / registration["source"]
    if registration.get("isolated_scene") is True:
        return Path(registration["source_snapshot"]) / source.relative_to(root)
    return source
