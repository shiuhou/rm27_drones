"""Render an exited, scored full-field run. Never advance the plant or change its evidence."""
import argparse
from contextlib import closing
from functools import lru_cache
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np
from PIL import Image

from rm27.perception.planar_target import Camera
from .facility import place
from .field_camera import Lens, Print, prints
from .presentation import (AMBER, CORAL, MUTED, SKY, TEAL, WHITE,
                           frameset, patch, read, rows, text, video)
from .roof import load_roof
from .scale import tag_image
from .scene import Floor


PHASE = dict(PARKED="機庫待命", LIFT="起飛", HOVER="懸停", TRANSIT="跨場飛行",
             ACQUIRE_PLATE="鎖定固定圖案", LEAD_IN="調整進場", TERMINAL="末段進場",
             RELEASE="嘗試分離", RECOVERY="回正與減速", CONTINUATION="續飛", HOLD="定點保持")
SIZE = 1584, 858
W, H = 756, 426
CAM = Camera(W, H, 760., 760., (W-1)*.5, (H-1)*.5)


def look_at(direction):
    f = direction/np.linalg.norm(direction)
    r = np.cross(f, [0., 0., 1.])
    r /= np.linalg.norm(r)
    return np.column_stack([r, np.cross(f, r), f])


def exterior(lens, model, data, row, Q):
    p = np.array(row["p"])
    place(model, data, p, np.array(row["R"]))
    t = row["t"]
    # Keep the plate and the airframe in the same frame through contact.
    a = np.clip((t-20.)/4.5, 0., 1.)
    b = np.clip((t-3.)/2., 0., 1.)*(1.-a)
    offset = (1.-a-b)*np.array([-.24, -.395, .20])+b*np.array([-.48, -.35, .20])
    offset += a*np.array([-.121, -.326, .082])
    eye = p+Q@offset
    focus = p+Q@np.array([.036+.08*b, 0., -.022])
    bgr, _ = lens.frame(data, eye, look_at(focus-eye))
    return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))


def indices(n, contact, end):
    # Actual sampled states, not interpolated poses. 20 frames per wall second.
    for i in range(0, min(n, 440), 40):
        yield i, 4.
    i = 440
    while i < n-1:
        dt = (1 if abs(i-contact) < 65 else 3 if abs(i-contact) < 210 else
              40 if 1100 < i < 4320 else 20 if i > end+360 else 10)
        yield i, dt*.1
        i += dt
    yield n-1, 0.


def render(root, name, out, preview):
    folder = root/name
    result = read(root/(name+"-eval")/"evaluation.json")
    motion = result["physical"]
    setup, spec = read(folder/"offline.json"), read(folder/"registration.json")
    decisions, physical = rows(folder/"decisions.jsonl"), rows(folder/"physics.jsonl")
    if (len(physical) != len(decisions) or result["sensor_result"] != read(folder/"result.json")
            or abs(physical[-1]["t"]-motion["end_s"]) > 1e-6):
        raise ValueError("mismatched flight")
    m, mapping, receipt = load_roof(root/"roof", root/"field1")
    if setup["model_sha256"] != receipt["compiled_sha256"]:
        raise ValueError("wrong scene")
    data = mj.MjData(m)
    Q = np.asarray(setup["local_to_world"])
    decals = [Print("27", np.array(setup["start_deck_m"]), Q@Floor.R_id, tag_image())]
    decals += prints(data, mapping, ids=())
    m.vis.headlight.ambient[:] = .54  # external viewing light only
    m.vis.headlight.diffuse[:] = .63
    readings = {r["native"]["optical_frame"]:r for r in rows(folder/"observations.jsonl")}
    count = len(physical)
    contact = motion.get("first_contact_s", 1e6)
    event = motion["imu_event_s"]
    separation = motion.get("separation_s")
    holds = motion.get("stable_s")
    milestones = [("首觸", contact, "Q_contact"), ("分離", separation, "Q_separation"),
                  ("穩定", holds[1] if holds else None, "Q_stable"),
                  ("續飛", None, "continuation"), ("保持", None, "hold")]
    last = round(motion["end_s"]*200)
    plan = list(indices(count, round(contact*200), round(min(contact, 26.)*200)))
    if preview:
        plan = [(i, 1.) for i in (0, 720, 3000, 4540, 4940, 5130, round(contact*200)) if i < last]+[(last, 0.)]

    @lru_cache(maxsize=1)
    def front(i):
        with Image.open(folder/f"camera/front_{i:05d}.png") as im:
            return im.convert("RGB").resize((W, H), Image.Resampling.LANCZOS)

    with closing(Lens(m, CAM, decals)) as lens:
        for i, factor in plan:
            p, control = physical[i], decisions[i]
            t = p["t"]
            phase = PHASE[control["phase"]]
            if control["stop"]:
                phase = "試驗結束"
            canvas, d = frameset(*SIZE)
            text(d, 25, 34, f"RM27    /    {name.upper()}     •     {phase}", 29, WHITE, True)
            label = ("原安裝位置" if spec.get("mount", "original") == "original" else "後移 30 mm，抬高 17 mm")
            text(d, 1558, 34, f"AR0234     92° 水平視角    /    下傾 {spec['pitch']:g}°    /    {label}", 21, MUTED, right=True)
            for x, heading in [(24, "機體外觀    /    由物理記錄重建"), (804, "機載前視    /    該幀辨識延遲 50 ms")]:
                patch(d, x, 70, W, H+96)
                text(d, x+16, 96, heading, 21, TEAL, True)
            text(d, 761, 96, f"{t:.3f} s     {factor:g}×" if factor else f"{t:.3f} s", 21, WHITE, right=True)
            captured = i-i%10
            text(d, 1543, 96, f"{.005*captured:.3f} s     20 Hz", 21, WHITE, right=True)
            canvas.paste(exterior(lens, m, data, p, Q), (24, 121))
            canvas.paste(front(captured), (804, 121))
            v = np.linalg.norm(p["v"])
            tilt = np.degrees(np.arccos(np.clip(p["R"][2][2], -1., 1.)))
            text(d, 41, 568, f"速度   {v:.3f} m/s      傾角   {tilt:.1f}°      高度   {p['p'][2]:.3f} m", 20, WHITE)
            item = readings.get(captured)
            if item is not None:
                board = item["native"]["board"]
                label = {"pose":"可估姿態", "center":"僅中心"}.get(board["status"], "無完整姿態")
                if board["status"] == "pose":
                    pts = np.asarray(board["corners"])*np.array([W/1920, H/1080])+[804, 121]
                    if item["native"].get("strip_status") == "pose":
                        label = "以可見圖案估姿態"
                        for x, y in pts:
                            d.ellipse([x-3, y-3, x+3, y+3], fill=TEAL)
                    else:
                        d.line(list(map(tuple, np.vstack((pts, pts[0])))), fill=TEAL, width=2)
                lamp = item["native"]["green"]
                if lamp["kind"] == "measured":
                    base = lamp["window"][:2]
                    cx, cy = (np.array(base)+lamp["xy"])*[W/1920, H/1080]+[804, 121]
                    d.ellipse((cx-10, cy-10, cx+10, cy+10), outline=AMBER, width=2)
                beacon = "直接量到" if lamp["kind"] == "measured" else "未量到"
                label = f"綠燈   {beacon}        圖案   {label}"
            else:
                label = "曝光已記錄，試驗結束前尚未送達"
            text(d, 820, 568, label, 20, WHITE)
            for k, (stage, when, key) in enumerate(milestones):
                x = 24+k*310
                done = i == last or (when is not None and when <= t+1e-8)
                status = motion[key] if done else "pending"
                mark, color = {"PASS":("通過",TEAL), "FAIL":("未通過",CORAL),
                               "NOT_REACHED":("未達",MUTED)}.get(status, ("等待", MUTED))
                patch(d, x, 611, 296, 66)
                text(d, x+16, 643, stage, 24, WHITE, True)
                text(d, x+274, 643, mark, 23, color, True, right=True)
            if i == last:
                msg = "機上結束原因    "+control["stop"] if control["stop"] else "試驗時間已到"
                color = AMBER
            elif control["withheld"]:
                msg, color = "接觸時段，隔離視覺修正", AMBER
            elif control["status"]["usable"]:
                msg, color = "OpenVINS 與 IMU 估測有效", SKY
            elif control["status"].get("metric_path_usable"):
                msg, color = "圖案與 IMU 短暫維持相對定位", AMBER
            else:
                msg, color = "等待 OpenVINS 初始化", MUTED
            text(d, 26, 716, msg, 22, color, True)
            if event is not None and event <= t+1e-9:
                text(d, 1558, 716, f"機上 IMU 送出事件   {event:.3f} s", 22, SKY, right=True)
            if contact <= t+1e-8:
                f = motion["first_records"][0]
                info = (f"首觸   {contact:.4f} s     法向   {f['normal_speed_m_s']:.3f} m/s"
                        f"     沿板   {f['tangent_speed_m_s']:.3f} m/s     首段   {motion['first_continuous_ms']:.1f} ms")
            else:
                info = "移動綠燈只用於出發前確認方向。末段以固定圖案估計板面。"
            text(d, 26, 765, info, 22, WHITE)
            text(d, 26, 815, "142 g 模型   •   臨時機庫頂蓋   •   80 mm 替代圖案   •   工作站 MuJoCo   •   無 PX4 或實機", 19, MUTED)
            text(d, 1558, 815, "物理量與分項結果僅在停機後計算", 19, MUTED, right=True)
            d.rectangle((0, 852, int(SIZE[0]*i/last), 857), fill=TEAL)
            if preview or i == last or i == int(np.ceil(contact*200)):
                canvas.save(out/f"{i:05d}.png")
            yield canvas
    if not preview:
        for _ in range(68):
            yield canvas


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("name")
    p.add_argument("out", type=Path)
    p.add_argument("--ffmpeg")
    p.add_argument("--preview", action="store_true")
    a = p.parse_args()
    a.out.mkdir()
    cv2.setNumThreads(1)
    stream = render(a.root, a.name, a.out, a.preview)
    if a.preview:
        for _ in stream:
            pass
    else:
        video(stream, SIZE, 20, a.out/"field", a.ffmpeg)
