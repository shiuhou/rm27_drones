"""Offline sensing checks for completed flights."""
from collections import Counter
import numpy as np
from scipy.spatial.transform import Rotation
from rm27_non_rl.sensor_mission.assets import read
from rm27_non_rl.sensor_mission.evaluate import require, groups
from ..flight_sensors import DT, write
from ..scene import ORIGIN


def stats(a):
    if not len(a):
        return {"count": 0}
    return dict(count=len(a), p50=np.median(a), p95=np.percentile(a, 95), maximum=max(a), last=a[-1])


def range_list(mask):
    return [[round(i*DT, 6), round(j*DT, 6)] for i, j in groups(mask)]


def verify_reacquisition(folder, registration, rows, readings):
    """Recheck the new admissions against actual saved pixels and decision time."""
    import cv2
    from rm27_tracking.detectors.partial import PrintedEdge
    from ..optics import ar0234
    from ..scale import BLACK_M
    from ..scene import graphic

    strips = [r for r in readings if r["native"].get("strip_status") == "pose"]
    independent = [r for r in rows if r.get("local", {}).get("independent_graphic")]
    if not strips and not independent:
        return
    require(registration.get("printed_edge") and registration["entry_local"], "unregistered graphic path")
    detector = PrintedEdge(graphic(), BLACK_M, .01)
    camera = ar0234(registration["width"])
    release = read(folder/"route.json")["release_s"]
    for event in strips:
        r = event["native"]
        i = r["optical_frame"]
        require(i == r["seq"]*10 and release is not None and i*DT >= release+.15-1e-9
                and not rows[i]["withheld"] and r["full_board"]["status"] == "unseen",
                "invalid clipped-print exposure")
        gray = cv2.cvtColor(cv2.imread(str(folder/f"camera/front_{i:05d}.png")), cv2.COLOR_BGR2GRAY)
        obs = detector.detect(gray, camera)
        require(obs.status == "pose" and len(obs.corners) >= 6
                and np.allclose(obs.position, r["board"]["position"], atol=1e-8, rtol=0)
                and np.allclose(obs.R_cb, r["board"]["R_cb"], atol=1e-8, rtol=0),
                "clipped measurement not reproduced")
        if rows[i+10]["local"].get("strip"):
            old = rows[i+9]["estimate"]["anchor"]
            require(old and old["age_ns"]+5_000_000 <= 500_000_000, "lost lock before strip")


def sensing(out, rows, physical, setup, readings):
    # One fixed translation and heading from the fixture at release.
    # This is evaluation-only and cannot erase drift after takeoff.
    Q = np.asarray(setup["local_to_world"])
    start = np.array(physical[500]["p"])
    target = np.asarray(setup["target"]["armor_surface_center_m"])
    normal = np.asarray(setup["target"]["armor_normal"])
    normal /= np.linalg.norm(normal)
    errors, dist, angle, flow = [], [], [], []
    fresh = np.zeros(len(rows), dtype=bool)
    board = fresh.copy()
    local_only = fresh.copy()
    valid_exposures = {x["native"]["ts"] for x in readings
                       if x["decision"]["status"] != "withheld" and x["native"]["board"]["status"] == "pose"}
    phases = {}
    with (out/"accuracy.jsonl").open("x") as f:
        for i, (d, p) in enumerate(zip(rows, physical, strict=True)):
            require(i == d["index"] == p["index"] and abs(i*DT-p["t"]) < 1e-9
                    and d["t"] == p["t"], "bad physical clock")
            s, e = d["status"], d["estimate"]
            raw = d.get("vio_input", e)
            if i > 0:
                require(np.allclose(p["held"], rows[i-1]["motors"], atol=1e-12, rtol=0), "command trace")
            r = dict(i=i, t=i*DT, phase=d["phase"], usable=s["usable"], withheld=bool(d.get("withheld")),
                     actual_local=Q.T@(p["p"]-start), velocity_local=Q.T@p["v"])
            if raw:
                pe = raw["p"]-r["actual_local"]
                ve = raw["v"]-r["velocity_local"]
                dR = Q@raw["R"]@np.asarray(p["R"]).T
                ae = np.degrees(Rotation.from_matrix(dR).magnitude())
                r.update(error_mm=pe*1e3, dv=ve, rotation_deg=ae, age_ms=s.get("age_ms"))
                if s["usable"]:
                    fresh[i] = True
                    errors.append([np.linalg.norm(pe)*1e3, np.linalg.norm(ve), ae])
                if "residual_m_s" in s.get("flow", {}):
                    flow.append(s["flow"]["residual_m_s"])
            if e:
                phases.setdefault(d["phase"], [d["t"], d["t"]])[1] = d["t"]
                a = e.get("anchor")
                if e["source"] == "graphic_imu":
                    independent = (s["reasons"] == ["VISUAL_CORRECTION_STALE", "VISUAL_STREAM_STOPPED"]
                                   and d["local"].get("independent_graphic") and a
                                   and a["age_ns"] <= 100_000_000)
                    require(not s["usable"] and (s["reasons"] == ["VISUAL_CORRECTION_STALE"] or independent),
                            "invalid raw state for chart")
                    require(a and a["support"] >= 3 and 0 < a["age_ns"] <= 500_000_000
                            and ORIGIN+i*5_000_000-a["age_ns"] in valid_exposures,
                            "missing independent metric support")
                    local_only[i] = True
                if "metric_path_usable" in s:
                    require(bool(fresh[i] or local_only[i]) == s["metric_path_usable"], "metric support flag")
                if a:
                    board[i] = True
                    dp = np.asarray(e["R"]).T@(np.array(a["p"])-e["p"])-np.asarray(p["R"]).T@(target-p["p"])
                    dn = np.asarray(e["R"]).T@a["n"] @ (np.asarray(p["R"]).T@normal)
                    ang = np.degrees(np.arccos(np.clip(dn, -1., 1.)))
                    dist.append(np.linalg.norm(dp)*1e3)
                    angle.append(ang)
                    r.update(board_error_mm=dp*1e3, normal_deg=ang, board_age_ms=a["age_ns"]/1e6)
            write(f, r)
    n = len(readings)
    require(all(r["native"]["seq"] == i and r["native"]["ts"] == ORIGIN+50_000_000*i and
                r["decision"]["received_ns"] == r["native"]["ts"]+50_000_000
                for i, r in enumerate(readings)) and n == (len(rows)-1)//10, "camera time or loss")
    gate = Counter(r["decision"]["status"] for r in readings)
    lamps = Counter(r["native"]["green"]["kind"] for r in readings)
    plates = Counter(r["native"]["board"]["status"] for r in readings)
    flow_status = Counter(r["status"]["flow"]["status"] for r in rows if "flow" in r["status"])
    first = int(np.argmax(fresh)) if np.any(fresh) else len(rows)
    metrics = dict(exposures=n, camera_gate=gate, lamp=lamps, graphic=plates, phases=phases,
                   independent_graphic_ticks=sum(bool(r.get("local", {}).get("independent_graphic"))
                                                 for r in rows),
                   strip_observations=Counter(r["native"]["strip_status"] for r in readings
                                              if "strip_status" in r["native"]),
                   first_usable_s=first*DT if first < len(rows) else None,
                   lost_windows_s=range_list((np.arange(len(fresh)) >= first) & ~fresh),
                   graphic_imu_s=range_list(local_only), board_windows_s=range_list(board), flow=flow_status,
                   flow_residual_m_s=stats(flow), position_mm=stats([e[0] for e in errors]),
                   velocity_m_s=stats([e[1] for e in errors]), attitude_deg=stats([e[2] for e in errors]),
                   board_body_mm=stats(dist), normal_deg=stats(angle),
                   startup_clipping=sum(bool(r.get("clipped")) for r in rows[:600]),
                   clipping_after_3s=sum(bool(r.get("clipped")) for r in rows[600:]),
                   departure_displacement_m=Q.T@(np.asarray(physical[min(1100, len(rows)-1)]["p"])-start))
    return metrics, fresh | local_only, Q, start
