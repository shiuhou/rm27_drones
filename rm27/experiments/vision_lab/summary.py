"""Aggregate locked validation streams. Report coverage separately from accepted-only errors."""
import argparse
from collections import Counter
import json
from pathlib import Path


from .evaluate import distribution, lines, metrics
from .native import probe


def pooled(paths):
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
        yield from lines(path)


def group(traces, name):
    folders = [x/name/"result" for x in traces]
    if not folders:
        raise ValueError("no inputs")
    for trace in traces:
        source = trace/name
        receipt = json.loads((source/"receipt.json").read_text())
        schedule = json.loads((source/"result/schedule.json").read_text())
        if (probe.digest(source/"observations.jsonl") != receipt["observation_sha256"]
                or receipt["observation_sha256"] != schedule["observation_sha256"]
                or receipt["sources"] != json.loads((trace/"inputs/sha256.json").read_text())):
            raise ValueError("changed samples or observations")
    rows = [list(pooled(folder/f"{key}_errors.jsonl" for folder in folders))
            for key in ("frame", "state", "flow")]
    if len(rows[1]) != len(folders)*600 or len(rows[2]) != len(folders)*240:
        raise ValueError("missing state or flow rows")
    result = metrics(*rows)
    result["runs"] = len(folders)
    return result


def paired(traces):
    shared = []
    left, right = [], []
    for trace in traces:
        trial = [json.loads((trace/name/"receipt.json").read_text()) for name in ("baseline", "candidate")]
        if trial[0]["sensor_sha256"] != trial[1]["sensor_sha256"]:
            raise ValueError("unpaired inputs")
        p, q = (lines(trace/name/"result/state_errors.jsonl") for name in ("baseline", "candidate"))
        diff = []
        for a, b in zip(p, q, strict=True):
            if a["ts"] != b["ts"]:
                raise ValueError("misaligned states")
            if a["usable"] and b["usable"]:
                left.append(a["imu_mm"])
                right.append(b["imu_mm"])
                diff.append(b["imu_mm"]-a["imu_mm"])
        shared.append(dict(id=trace.name, delta_mm=distribution(diff)))
    return dict(baseline=distribution(left), candidate=distribution(right), runs=shared)


def masked(traces):
    result = {}
    keys = ("hold_mm", "cv_mm", "imu_mm", "anchor_mm", "deg")
    rows = list(pooled(t/"blind/errors.jsonl" for t in traces))
    for mode in sorted({r["mode"] for r in rows}):
        summaries = {}
        for ms in sorted({r["elapsed_ms"] for r in rows}):
            g = [r for r in rows if r["mode"] == mode and r["elapsed_ms"] == ms]
            if len(g) != 3*len(traces):
                raise ValueError("missing masked intervals")
            summaries[ms] = dict(n=len(g), admitted=sum(r["usable"] for r in g),
                                 **{k: distribution(r.get(k) for r in g) for k in keys})
        result[mode] = summaries
    return result


def tags(frozen):
    raw, fitted = [list(lines(frozen/k/"scale.jsonl")) for k in ("raw", "fitted")]
    fields = ("target", "seed", "range_m", "width", "tilt_deg", "condition", "short_px")
    observed = []
    for a, b in zip(raw, fitted, strict=True):
        if any(a[k] != b[k] for k in fields):
            raise ValueError("unpaired tag trials")
        if a["target"] == "dock":
            if a["decoded"] != b["decoded"]:
                raise ValueError("refinement cannot change decoding")
            observed.append((a, b))
    result = dict(n=len(observed), decoded=sum(r["decoded"] for r, _ in observed))
    for i, key in enumerate(("raw", "fitted")):
        g = [pair[i] for pair in observed]
        result[key] = dict(poses=sum(r["pose"] for r in g), status=dict(Counter(r["status"] for r in g)),
                           paired_mm=distribution(pair[i]["position_mm"] for pair in observed
                                                  if all("position_mm" in x for x in pair)),
                           mm=distribution(r.get("position_mm") for r in g),
                           normal_deg=distribution(r.get("normal_deg") for r in g))
    return result


def run(frozen, out):
    out.mkdir()
    aggregate = {}
    for rig in ("wide", "reference"):
        for condition in ("clear", "degraded"):
            traces = [frozen/f"{seed}-{rig}-{fps}-{condition}" for seed in (73, 109, 157) for fps in (20, 30)]
            key = f"{rig}-{condition}"
            aggregate[key] = {"candidate": group(traces, "candidate")}
            if condition == "degraded":
                aggregate[key].update(baseline=group(traces, "baseline"), paired=paired(traces))
            else:
                aggregate[key]["mask"] = masked(traces)
    paced = {}
    for fps in (20, 30):
        for j in (1, 2, 3, 4):
            key = f"{fps}-{j}"
            f = frozen/"paced"/key
            data = json.loads((f/"receipt.json").read_text())
            raw = list(lines(f/"observations.jsonl"))
            if (data["observation_sha256"] != probe.digest(f/"observations.jsonl") or len(raw) != 10*fps
                    or data["state_mismatches"] or data["board_mismatches"]):
                raise ValueError(f"paced mismatch {key}")
            paced[key] = dict(with_tags=data["include_tags"], missed_slots=data["missed_slots"],
                              vio=data["vio_input"]["completed"], tracked=data["tracking"]["completed"],
                              false_tags=sum(bool(r.get("tag_ids")) for r in raw),
                              vio_ms=distribution(r["vio_elapsed_ns"]*1e-6 for r in raw),
                              track_ms=distribution(r["tracking_elapsed_ns"]*1e-6 for r in raw
                                                    if "tracking_elapsed_ns" in r))
    for filename, payload in (("streams", aggregate), ("host", paced), ("tags", tags(frozen))):
        (out/f"{filename}.json").write_text(json.dumps(payload, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("frozen", type=Path)
    p.add_argument("out", type=Path)
    run(**vars(p.parse_args()))
