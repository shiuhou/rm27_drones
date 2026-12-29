"""Independent offline scoring. Only this side opens the synthetic reference."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from .board import angle_deg
from .scene import ORIGIN, Scene
from .runtime.fusion import rotation_wxyz
from .native import probe


def lines(path):
    with path.open() as file:
        for line in file:
            yield json.loads(line)


def distribution(samples):
    x = np.asarray([v for v in samples if v is not None], float)
    if not np.isfinite(x).all():
        raise ValueError("non-finite result")
    values = np.percentile(x, [50, 95, 100]).tolist() if x.size else [None]*3
    return dict(n=len(x), median=values[0], p95=values[1], maximum=values[2])


class Align:
    """Fix only translation and yaw at first current visual correction. No scale or trajectory fit."""
    def __init__(self, scene, row):
        m = scene.motion(row["ts"])
        state = row["state"]
        q = m.R @ rotation_wxyz(state["q_wxyz"]).T
        phi = np.arctan2(q[1, 0]-q[0, 1], q[0, 0]+q[1, 1])
        co, si = np.cos(phi), np.sin(phi)
        self.R = np.array([[co, -si, 0], [si, co, 0], [0., 0., 1.]])
        self.p = m.p-self.R@state["p"]
        self.t = row["ts"]

    def position_error(self, p, truth):
        return float(np.linalg.norm(self.p+self.R@p-truth)*1000)

    def rotation_error(self, R, truth):
        cosine = (np.trace(truth.T @ self.R @ R)-1)*.5
        return float(np.degrees(np.arccos(np.clip(cosine, -1., 1.))))


def metrics(frames, states, flow):
    valid = [s for s in states if s["usable"]]
    visible = [r for r in frames if r["graphic"]]
    ms = {"frames": len(frames), "visible": len(visible),
          "current": sum(r["admission"] == "accepted" for r in frames),
          "raw_updates": sum(r["updated"] for r in frames),
          "admission": dict(Counter(r["admission"] for r in frames)),
          "black": sum(r["black"] for r in frames),
          "updated_black": sum(r["black"] and r["updated"] for r in frames),
          "current_black": sum(r["black"] and r["admission"] == "accepted" for r in frames),
          "board_false": sum(not r["graphic"] and r.get("center_px") is not None for r in frames),
          "ticks": len(states), "usable": len(valid),
          "state_status": dict(Counter(r["status"] for r in states))}
    for k in ("native_mm", "native_v", "native_deg", "native_us", "age_us"):
        ms[k] = distribution(r.get(k) for r in frames)
    for k in ("center_px", "direct_mm", "normal_deg", "board_us"):
        ms[k] = distribution(r.get(k) for r in visible)
    for mode in ("led", "chroma"):
        ms[mode] = dict(visible=sum(r["lamp"] for r in frames),
                        hit=sum(r.get(mode, 999) <= 3 and r["lamp"] for r in frames),
                        wrong=sum(r.get(mode, 0) > 3 and r["lamp"] for r in frames),
                        absent=sum(not r["lamp"] for r in frames),
                        false=sum(mode in r and not r["lamp"] for r in frames))
    for k in ("hold_mm", "cv_mm", "imu_mm", "hold_v", "imu_v", "imu_deg", "anchor_mm",
              "anchor_deg", "visual_ms"):
        ms[k] = distribution(r.get(k) for r in valid)
    ms["bridged_mm"] = distribution(r.get("anchor_mm") for r in valid if r.get("anchor_age_ms", 0) > 120)
    ms["flow"] = {}
    for key in ("static", "moving", "range_loss", "texture_loss", "transition"):
        group = [r for r in flow if r["label"] == key]
        ms["flow"][key] = dict(n=len(group), accepted=sum(r.get("consistent", False) for r in group),
                               status=dict(Counter(r["status"] for r in group)),
                               errors=distribution(r.get("flow_m_s") for r in group),
                               residual=distribution(r.get("residual_m_s") for r in group))
    return ms


def score(base, run, estimate):
    data = json.loads((base/"reference.json").read_text())
    config = data["recipe"].copy()
    fps = config.pop("fps")
    scene = Scene(**config)
    evidence = json.loads((run/"receipt.json").read_text())
    schedule = json.loads((estimate/"schedule.json").read_text())
    if (evidence["sources"] != json.loads((base/"inputs/sha256.json").read_text())
            or evidence["sensor_sha256"] != schedule["sensor_sha256"]
            or evidence["observation_sha256"] != schedule["observation_sha256"]
            or probe.digest(run/"observations.jsonl") != evidence["observation_sha256"]
            or len(data["frames"]) != 10*fps or len(data["flow"]) != 400):
        raise ValueError("wrong reference or replay")
    rows = list(lines(run/"observations.jsonl"))
    events = list(lines(estimate/"events.jsonl"))
    origin = next((r for r, e in zip(rows, events, strict=True) if e["status"] == "accepted"), None)
    align = None if origin is None else Align(scene, origin)
    frames, states, flow = [], [], []
    for i, (r, e, tr) in enumerate(zip(rows, events, data["frames"], strict=True)):
        t = r["ts"]
        if not (i == r["seq"] == e["seq"] and t == e["ts"] == ORIGIN+round(i*1e9/fps)):
            raise ValueError("frame reference mismatch")
        if t < ORIGIN+4*10**9:
            continue
        entry = dict(ts=t, seq=i, updated=r["updated"], admission=e["status"], black=tr["dark"],
                     native_us=r["native_us"], age_us=r["age_us"], graphic=tr["graphic"],
                     lamp=tr["lamp"] is not None)
        if r["state"] and align is not None and t >= align.t:
            m = scene.motion(t)
            st = r["state"]
            entry.update(native_mm=align.position_error(st["p"], m.p),
                         native_v=float(np.linalg.norm(align.R@st["v"] - m.v)),
                         native_deg=align.rotation_error(rotation_wxyz(st["q_wxyz"]), m.R))
        for k, g in r.get("green", {}).items():
            if g["xy"] is not None:
                entry[k] = float(np.linalg.norm(np.subtract(g["xy"], tr["lamp"]))) if tr["lamp"] else -1.
        if "board" in r:
            b = r["board"]
            entry["board_us"] = r["board_us"]
            if b["center"] is not None:
                entry["center_px"] = float(np.linalg.norm(np.subtract(b["center"], tr["center"])))
            if b["position"] is not None:
                entry["direct_mm"] = float(1000*np.linalg.norm(np.subtract(b["position"], tr["position"])))
            if b["R_cb"] is not None:
                entry["normal_deg"] = angle_deg(-np.asarray(b["R_cb"])[:, 2], tr["normal"])
        frames.append(entry)
    for i, r in enumerate(lines(estimate/"state.jsonl")):
        t = r["ts"]
        if t != ORIGIN+i*10_000_000:
            raise ValueError("state coverage")
        if not ORIGIN+4e9 <= t < ORIGIN+10e9:
            continue
        x = dict(ts=t, usable=r["usable"], status="ok" if r["usable"] else r["reasons"][0])
        if "p" in r:
            m = scene.motion(t)
            x.update(visual_ms=r["age_ms"], hold_mm=align.position_error(r["hold"], m.p),
                     cv_mm=align.position_error(r["constant_velocity"], m.p),
                     imu_mm=align.position_error(r["p"], m.p), imu_deg=align.rotation_error(r["R"], m.R),
                     hold_v=float(np.linalg.norm(align.R@r["hold_v"] - m.v)),
                     imu_v=float(np.linalg.norm(align.R@r["v"] - m.v)))
            a = r["anchor"]
            if a["status"] == "projected":
                p, R = scene.geometry(t)
                x.update(anchor_mm=float(1000*np.linalg.norm(a["position"]-p)),
                         anchor_deg=angle_deg(a["normal"], -R[:, 2]), anchor_age_ms=a["age_ns"]/1e6)
        states.append(x)
    labels = data["flow"]
    for i, r in enumerate(lines(estimate/"flow.jsonl")):
        t = r["ts"]
        if t != ORIGIN+i*25_000_000:
            raise ValueError("flow clock")
        if t < ORIGIN+4e9:
            continue
        r["label"] = "transition" if labels[i-1] != labels[i] else labels[i]
        if "consistent" in r:
            dt = r["interval_ns"]
            actual = (scene.motion(t).p-scene.motion(t-dt).p)*1e9/dt
            v = np.array([*r["velocity_xy"], 0.])
            r["flow_m_s"] = float(np.linalg.norm((align.R@v-actual)[:2]))
        flow.append(r)
    if len(frames) != fps*6 or len(states) != 600 or len(flow) not in (0, 240):
        raise ValueError("incomplete score coverage")
    for name, a in (("frame_errors", frames), ("state_errors", states), ("flow_errors", flow)):
        with (estimate/(name+".jsonl")).open("x") as f:
            for r in a:
                f.write(json.dumps(r, allow_nan=False)+"\n")
    result = metrics(frames, states, flow)
    result["origin_ns"] = align.t if align else None
    with (estimate/"scores.json").open("x") as f:
        json.dump(result, f, allow_nan=False, indent=2)
    print(base.name, estimate.name, result["usable"],
          {k: round(result[k]["p95"], 2) if result[k]["n"] else None
           for k in ("hold_mm", "cv_mm", "imu_mm", "imu_v", "anchor_mm", "direct_mm")})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "run", "estimate"):
        p.add_argument(name, type=Path)
    score(**vars(p.parse_args()))
