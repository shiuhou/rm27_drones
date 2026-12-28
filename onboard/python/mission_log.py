"""Local mission evidence. No hardware imports or implicit latest-run writes."""
import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROUTE_SOURCES = ("actions.py", "mission_steps.py")
LINK_SOURCES = (*ROUTE_SOURCES, "mission_mavlink.py")


def sha256(path):
    with Path(path).open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest()


def write_json(path, data):
    text = json.dumps(data, indent=2, allow_nan=False, ensure_ascii=False)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(text + "\n")


def save_inputs(output, config, *sources, allow_launcher=False):
    """Accept a launcher's prewritten config only if it describes this exact run."""
    output.mkdir(parents=True, exist_ok=allow_launcher)
    for name in ("trace.jsonl", "summary.json", "sources.json", "manifest.json"):
        if (output/name).exists() or (output/name).is_symlink():
            raise FileExistsError(f"run already exists in {output}")
    path = output/"config.json"
    if allow_launcher and path.is_file():
        stored = json.dumps(json.loads(path.read_text()), sort_keys=True) if not path.is_symlink() else None
        if stored != json.dumps(config, sort_keys=True):
            raise ValueError("output config differs from requested run")
    else:
        write_json(path, config)
    paths = [path, Path(__file__), *(HERE/source for source in sources)]
    pins = {p.name: sha256(p) for p in paths}
    write_json(output/"sources.json", pins)
    return pins


def manifest(folder, paths):
    files = {str(p.relative_to(folder)): sha256(p) for p in paths if p.is_file()}
    write_json(folder/"manifest.json", files)


def finish(folder, summary):
    """Only hash a completed trace, after its writer has closed."""
    write_json(folder/"summary.json", summary)
    names = ("config.json", "sources.json", "summary.json", "trace.jsonl", "events.jsonl", "SHA256SUMS")
    manifest(folder, (folder/name for name in names))


def verify(folder, required):
    """Check recorded bytes. A historical run without hashes stays unverified."""
    index = folder/"manifest.json"
    if not index.exists():
        return False
    pins = json.loads(index.read_text())
    if not isinstance(pins, dict) or not set(required) <= pins.keys():
        raise ValueError("incomplete run manifest")
    for name, expected in pins.items():
        path = folder/name
        if (not path.resolve().is_relative_to(folder.resolve()) or path.is_symlink()
                or not path.is_file() or sha256(path) != expected):
            raise ValueError(f"recorded file changed: {name}")
    return True
