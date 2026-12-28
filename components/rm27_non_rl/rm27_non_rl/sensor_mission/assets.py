"""Read registered scenario inputs and write trial receipts."""

import json, hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(parent for parent in HERE.parents if (parent / "components/rm27_sim").is_dir())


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
    source = ROOT / registration["source"]
    if registration.get("isolated_scene") is True:
        return Path(registration["source_snapshot"]) / source.relative_to(ROOT)
    return source
