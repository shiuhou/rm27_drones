"""Audit and safely prune/compress local experiment artifacts without losing provenance."""

import argparse
import gzip
import json
from pathlib import Path
import shutil
import time


def open_jsonl(run_dir, filename="frames.jsonl"):
    """Open `<run_dir>/<filename>` or its `.gz` companion for text reading."""
    plain = Path(run_dir) / filename
    if plain.is_file():
        return plain.open(encoding="utf-8")
    compressed = plain.with_suffix(plain.suffix + ".gz")
    if compressed.is_file():
        return gzip.open(compressed, "rt", encoding="utf-8")
    return plain.open(encoding="utf-8")


def _read_verdict(run_dir):
    for filename in ("summary.json", "audit.json", "target.json"):
        candidate = run_dir / filename
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, filename
        if isinstance(payload, dict) and "passed" in payload:
            return payload["passed"], filename
        return None, filename
    return None, None


def _dir_size(path):
    total = 0
    count = 0
    for entry in path.rglob("*"):
        if entry.is_file() and not entry.is_symlink():
            total += entry.stat().st_size
            count += 1
    return total, count


def _valid_provenance(run_dir):
    prov = run_dir / "provenance.json"
    if not prov.is_file():
        return False
    try:
        data = json.loads(prov.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and bool(data)


def audit_artifacts(root_dir, *, min_jsonl_bytes=1024 * 1024):
    """Inventory run directories under `root_dir` without modifying files."""
    root_dir = Path(root_dir).resolve()
    runs = []
    total_bytes = 0
    now = time.time()
    if not root_dir.is_dir():
        return {"root": str(root_dir), "exists": False, "total_bytes": 0, "runs": []}

    for child in sorted(root_dir.iterdir()):
        if not child.is_dir() or child.is_symlink():
            continue
        size, file_count = _dir_size(child)
        total_bytes += size
        passed, verdict_file = _read_verdict(child)
        runtime_sources = child / "runtime_sources"
        prunable_sources_bytes = (
            _dir_size(runtime_sources)[0]
            if runtime_sources.is_dir() and _valid_provenance(child)
            else 0
        )
        large_jsonl = [
            {"path": str(p.relative_to(child)), "bytes": p.stat().st_size}
            for p in sorted(child.rglob("*.jsonl"))
            if p.is_file()
            and not p.is_symlink()
            and p.stat().st_size >= min_jsonl_bytes
            and not p.with_suffix(".jsonl.gz").exists()
        ]
        age_days = max(0.0, (now - child.stat().st_mtime) / 86400.0)
        runs.append(
            {
                "name": child.name,
                "bytes": size,
                "files": file_count,
                "age_days": round(age_days, 2),
                "passed": passed,
                "verdict_file": verdict_file,
                "prunable_runtime_sources_bytes": prunable_sources_bytes,
                "compressible_jsonl": large_jsonl,
            }
        )
    return {
        "root": str(root_dir),
        "exists": True,
        "run_count": len(runs),
        "total_bytes": total_bytes,
        "runs": runs,
    }


def _compress_jsonl_file(path):
    gz_path = path.with_suffix(".jsonl.gz")
    if gz_path.exists():
        return 0
    original_bytes = path.stat().st_size
    with path.open("rb") as src, gzip.open(gz_path, "wb") as dst:
        shutil.copyfileobj(src, dst)
    # Verify compressed archive can be read back before removing the original.
    with gzip.open(gz_path, "rb") as check:
        while check.read(1024 * 1024):
            pass
    compressed_bytes = gz_path.stat().st_size
    path.unlink()
    return max(0, original_bytes - compressed_bytes)


def prune_artifacts(
    root_dir,
    *,
    apply=False,
    prune_runtime_sources=False,
    compress_jsonl=False,
    prune_failed_days=None,
    min_jsonl_bytes=1024 * 1024,
):
    """Audit and optionally prune/compress redundant artifact payloads.

    Dry-run by default (`apply=False`). Passing runs and unclassified directories
    are never deleted by `--prune-failed-days`.
    """
    if prune_failed_days is not None and prune_failed_days < 0:
        raise ValueError("prune_failed_days must be non-negative")
    inventory = audit_artifacts(root_dir, min_jsonl_bytes=min_jsonl_bytes)
    root_path = Path(inventory["root"])
    actions = []
    estimated_reclaim_bytes = 0
    actual_reclaimed_bytes = 0

    for run in inventory["runs"]:
        run_dir = root_path / run["name"]
        if (
            prune_failed_days is not None
            and run["passed"] is False
            and run["age_days"] >= prune_failed_days
        ):
            actions.append(
                {
                    "action": "delete_failed_run",
                    "target": run["name"],
                    "bytes": run["bytes"],
                }
            )
            estimated_reclaim_bytes += run["bytes"]
            if apply:
                shutil.rmtree(run_dir)
                actual_reclaimed_bytes += run["bytes"]
            continue

        if prune_runtime_sources and run["prunable_runtime_sources_bytes"] > 0:
            src_dir = run_dir / "runtime_sources"
            size = run["prunable_runtime_sources_bytes"]
            actions.append(
                {
                    "action": "prune_runtime_sources",
                    "target": f"{run['name']}/runtime_sources",
                    "bytes": size,
                }
            )
            estimated_reclaim_bytes += size
            if apply:
                shutil.rmtree(src_dir)
                actual_reclaimed_bytes += size

        if compress_jsonl:
            for item in run["compressible_jsonl"]:
                jsonl_path = run_dir / item["path"]
                actions.append(
                    {
                        "action": "compress_jsonl",
                        "target": f"{run['name']}/{item['path']}",
                        "bytes": item["bytes"],
                    }
                )
                estimated_reclaim_bytes += item["bytes"]
                if apply:
                    actual_reclaimed_bytes += _compress_jsonl_file(jsonl_path)

    return {
        "applied": bool(apply),
        "root": inventory["root"],
        "run_count": inventory.get("run_count", 0),
        "total_bytes": inventory["total_bytes"],
        "estimated_reclaim_bytes": estimated_reclaim_bytes,
        "actual_reclaimed_bytes": actual_reclaimed_bytes,
        "actions": actions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts"))
    parser.add_argument("--apply", action="store_true", help="Execute planned actions (default: dry-run)")
    parser.add_argument(
        "--prune-runtime-sources",
        action="store_true",
        help="Remove duplicate runtime_sources/ copies when valid provenance.json exists",
    )
    parser.add_argument(
        "--compress-jsonl",
        action="store_true",
        help="Gzip uncompressed .jsonl files larger than --min-jsonl-mb",
    )
    parser.add_argument(
        "--prune-failed-days",
        type=float,
        help="Delete runs with explicit passed=false older than N days",
    )
    parser.add_argument("--min-jsonl-mb", type=float, default=1.0)
    args = parser.parse_args()
    result = prune_artifacts(
        args.root,
        apply=args.apply,
        prune_runtime_sources=args.prune_runtime_sources,
        compress_jsonl=args.compress_jsonl,
        prune_failed_days=args.prune_failed_days,
        min_jsonl_bytes=int(args.min_jsonl_mb * 1024 * 1024),
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
