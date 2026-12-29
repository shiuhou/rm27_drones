"""Saved data only. Evaluate the local coordinate change without moving the plant."""
import argparse
from pathlib import Path
import json
from types import SimpleNamespace

import numpy as np

from .evaluate import distribution, lines
from .flight_sensors import write
from .plate_local import PlateLocal
from .scene import ORIGIN, STEP


def recalculate(folder):
    rig = json.loads((folder/"optics.json").read_text())["mount"]
    local = PlateLocal(rig)
    events = {r["decision"]["received_ns"]:r for r in lines(folder/"observations.jsonl")}
    target, candidates = None, []
    packets = lines(folder/"sensor_packets.jsonl")
    for s, d in zip(packets, lines(folder/"decisions.jsonl"), strict=True):
        i = s["index"]
        if i != d["index"]:
            raise ValueError("missing sample")
        t = ORIGIN+i*STEP
        event = events.get(t)
        packet = SimpleNamespace(index=i, imu=np.array(s["imu"]))
        e, diagnostic = local.update(packet, d.get("vio_input", d["estimate"]), d["status"], [event] if event else [], target)
        if e is None:
            continue
        if target is None and d["phase"] == "TERMINAL":
            target = SimpleNamespace(position=np.asarray(e["anchor"]["p"]))
        if diagnostic.get("delta") is not None:
            candidates.append(dict(t=d["t"], i=i, delta=diagnostic["delta"], R=e["R"],
                                   support=e["anchor"]["support"], age_ms=diagnostic["age_ns"]/1.e6))
    return candidates


def run(folder, out):
    candidates = recalculate(folder)
    # Open physical evidence only after the candidate outputs have been computed.
    truth = list(lines(folder/"physics.jsonl"))
    setup = json.loads((folder/"offline.json").read_text())
    committed = json.loads((folder/"route.json").read_text())
    if committed["terminal_adopted_s"] is None:
        raise ValueError("no adoption to study")
    target = np.array(setup["target"]["armor_surface_center_m"])
    n = np.array(setup["target"]["armor_normal"])
    n /= np.linalg.norm(n)
    plan = next(e for e in committed["events"] if e["phase"] == "QUERY")
    old_target = np.array(plan["target"]["position"])
    old = list(lines(folder/"decisions.jsonl"))
    before, after = [], []
    out.mkdir()
    with (out/"pairs.jsonl").open("x") as file:
        for c in candidates:
            i = c["i"]
            raw = old[i].get("vio_input", old[i]["estimate"])
            if c["t"] < committed["terminal_adopted_s"] or raw is None:
                continue
            p = truth[i]
            R = np.array(p["R"])
            baseline = old_target-raw["p"]
            a, b = [1000*(R@np.array(c["R"]).T@d-(target-p["p"])) for d in (baseline, c["delta"])]
            write(file, dict(t=c["t"], before_mm=a, after_mm=b, normal_before_mm=n@a,
                             normal_after_mm=n@b, age_ms=c["age_ms"]))
            before.append(a)
            after.append(b)
    stat = {key: dict(position_mm=distribution(np.linalg.norm(vals, axis=1)),
                      normal_mm=distribution(np.abs(vals@n))) for key, vals in (("committed", before), ("local", after))}
    (out/"summary.json").write_text(json.dumps(stat, indent=2)+"\n")
    print(stat)


def reacquire(folder, out, *, lock_plate=False, plate_velocity=False):
    """Replay clipped prints with the original IMU and delivery clocks. No extra flight time."""
    import cv2
    from rm27_tracking.detectors.partial import PrintedEdge
    from .optics import ar0234
    from .replay import encode
    from .scale import BLACK_M
    from .scene import graphic

    reg, optics, route = (json.loads((folder/f"{s}.json").read_text())
                          for s in ("registration", "optics", "route"))
    if (not reg.get("printed_edge") or not reg.get("entry_local") or reg["profile"] != "AR0234_NOMINAL_H92"
            or reg["width"] != ar0234().width or optics["delay_ns"] != 10*STEP):
        raise ValueError("unmatched clipped-print experiment")
    cv2.setNumThreads(1)
    detector = PrintedEdge(graphic(), BLACK_M, .01)
    local = PlateLocal(optics["mount"], direct_graphic=True, plate_velocity=plate_velocity)
    entry = next(e for e in route["events"] if e["phase"] == "LEAD_IN")
    query = next(e for e in route["events"] if e["phase"] == "QUERY")
    switches = {entry["t"]: entry["anchor"], route["terminal_adopted_s"]: query["target"]}
    events = iter(lines(folder/"observations.jsonl"))
    packets, decisions = (lines(folder/name) for name in ("sensor_packets.jsonl", "decisions.jsonl"))
    first_change = target = None
    out.mkdir()
    with (out/"delivery.jsonl").open("x") as stream:
        for i, (s, d) in enumerate(zip(packets, decisions, strict=True)):
            if i != s["index"] or i != d["index"]:
                raise ValueError("invalid packet order")
            batch = []
            if i and i % 10 == 0:
                event = next(events)
                r = event["native"]
                if (r["optical_frame"] != i-10 or r["seq"] != i//10-1
                        or r["ts"] != ORIGIN+(i-10)*STEP or event["decision"]["received_ns"] != ORIGIN+i*STEP):
                    raise ValueError("invalid image clocks")
                if "strip_status" in r:
                    full = r.get("full_board", r["board"])
                    if ((i-10)*STEP*1e-9 < route["release_s"]+.15-1e-9 or d["withheld"]
                            or event["decision"]["status"] == "withheld" or full["status"] != "unseen"):
                        raise ValueError("inadmissible clipped-print exposure")
                    image = cv2.imread(str(folder/f"camera/front_{i-10:05d}.png"))
                    obs = detector.detect(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), ar0234())
                    board = encode(obs) if obs.status == "pose" else full
                    event = dict(event, native=dict(r, strip_status=obs.status, board=board))
                batch.append(event)
            packet = SimpleNamespace(index=i, imu=np.array(s["imu"]))
            e, detail = local.update(packet, d["vio_input"], d["status"], batch, target,
                                     masked=lock_plate and d["withheld"])
            if d["t"] in switches:  # references take effect on the next sensor tick
                target = SimpleNamespace(position=np.array(switches[d["t"]]["position"]),
                                         normal=np.array(switches[d["t"]]["normal"]))
            if first_change is None and (d["local"].get("decision") != detail.get("decision") or "lock" in detail):
                first_change = i
            if first_change is None:
                if (e is None) != (d["estimate"] is None):
                    raise ValueError("unexpected availability change")
                if e is not None:
                    for k in ("p", "v", "R"):
                        np.testing.assert_allclose(e[k], d["estimate"][k], atol=1e-12, rtol=0)
            if d["t"] >= route["release_s"]:
                write(stream, dict(t=d["t"], original=d["local"], candidate=detail,
                                   source=e["source"] if e else None, vio_usable=d["status"]["usable"]))
    if next(events, None) is not None:
        raise ValueError("extra or undelivered exposure")
    print("first changed local decision", first_change, "last recorded sensor tick", i)


def check_lock(folder, out):
    """Audit a finished lock trial without changing the flight result or Q gates."""
    route = json.loads((folder/"route.json").read_text())
    config = json.loads((folder/"registration.json").read_text())
    if not (folder/"native/seal.json").exists() or not config.get("lock_plate"):
        raise ValueError("expected a sealed plate lock trial")
    query, = [r for r in route["events"] if r["phase"] == "QUERY"]
    target = query["target"]
    rows = list(lines(folder/"decisions.jsonl"))
    events = {r["decision"]["received_ns"]: r for r in lines(folder/"observations.jsonl")}
    mask = [d["index"] for d in rows if d["withheld"]]
    if not mask or mask != list(range(mask[0], mask[-1]+1)):
        raise ValueError("missing or discontinuous blackout")
    fixes = []
    velocity_updates = []
    confirmed = None
    for d in rows[mask[0]:]:
        i = d["index"]
        t = ORIGIN+i*STEP
        local, state = d["local"], d["estimate"]
        if state is None:
            if d["stop"] is None:
                raise ValueError("missing state without stop")
            continue
        frame = events.get(t)
        if d["withheld"]:
            if (state["source"] not in ("locked_imu", "graphic_imu")
                    or local.get("lock") != "masked"
                    or (frame and frame["decision"]["status"] != "withheld")):
                raise ValueError("vision leaked into blackout")
        if local["decision"] == "accepted":
            if (not frame or frame["decision"]["status"] == "withheld"
                    or frame["native"]["board"]["status"] != "pose"
                    or not mask[-1] < frame["native"]["optical_frame"] == i-10
                    or frame["native"]["ts"] != t-10*STEP):
                raise ValueError("invalid return exposure")
            fixes.append(i)
        if local.get("velocity_update") == "accepted":
            if (not config.get("plate_velocity") or state["source"] != "graphic_imu"
                    or d["status"]["usable"] or fixes[-3:] != [i-20, i-10, i]
                    or (velocity_updates and velocity_updates[-1] >= i-20)
                    or local["velocity_exposure_ns"] != t-10*STEP):
                raise ValueError("missing fresh independent velocity support")
            velocity_updates.append(i)
        anchor = state["anchor"]
        if anchor:
            if anchor["p"] != target["position"] or anchor["n"] != target["normal"]:
                raise ValueError("plate moved")
            if fixes and anchor["age_ns"] != (i-fixes[-1]+10)*STEP:
                raise ValueError("renewed without measurement")
        if local.get("lock") == "confirmed" and confirmed is None:
            if fixes[-2:] != [i-10, i]:
                raise ValueError("unconfirmed return")
            confirmed = i
    setup = json.loads((folder/"offline.json").read_text())
    center = np.array(setup["target"]["armor_surface_center_m"])
    normal = np.array(setup["target"]["armor_normal"])
    errors = {}
    for d, p in zip(rows, lines(folder/"physics.jsonl"), strict=True):
        e, i = d["estimate"], d["index"]
        if i != p["index"]:
            raise ValueError("clock mismatch")
        if i < mask[0] or e is None:
            continue
        # Compare relative vectors in body axes. No position/yaw fit to saved motion.
        a, b = np.asarray(e["R"]).T, np.asarray(p["R"]).T
        dp = a@(np.asarray(target["position"])-e["p"]) - b@(center-p["p"])
        dv = a@e["v"] - b@p["v"]
        dn = (a@target["normal"])@(b@normal)
        phase = d["local"]["lock"]
        errors.setdefault(phase, []).append([np.linalg.norm(dp)*1000, np.linalg.norm(dv),
                                             np.rad2deg(np.arccos(np.clip(dn, -1., 1.)))])
    result = dict(mask_s=[rows[mask[0]]["t"], rows[mask[-1]]["t"]+STEP*1e-9],
                  first_return_s=rows[fixes[0]]["t"] if fixes else None,
                  velocity_updates=len(velocity_updates),
                  confirmed_s=rows[confirmed]["t"] if confirmed else None,
                  errors={key: {name: distribution(col) for name, col in zip(
                      ("relative_mm", "velocity_m_s", "normal_deg"), np.array(samples).T)}
                          for key, samples in errors.items()})
    out.mkdir()
    (out/"lock.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--reacquire", action="store_true")
    mode.add_argument("--check-lock", action="store_true")
    p.add_argument("--plate-velocity", action="store_true")
    p.add_argument("--lock-plate", action="store_true")
    a = p.parse_args()
    if a.plate_velocity and not a.lock_plate:
        p.error("--plate-velocity requires --lock-plate")
    if a.reacquire:
        reacquire(a.folder, a.out, lock_plate=a.lock_plate, plate_velocity=a.plate_velocity)
    elif a.lock_plate:
        p.error("--lock-plate requires --reacquire")
    elif a.check_lock:
        check_lock(a.folder, a.out)
    else:
        run(a.folder, a.out)
