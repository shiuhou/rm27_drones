"""Views and comparisons from the synthetic lab archives. No camera or estimator access."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .green import frames


BG, CARD, WHITE, MUTED = "#0C151F", "#152431", "#F4F7F9", "#AFC2D3"
TEAL, SKY, CORAL, AMBER = "#60E4C1", "#80C9FF", "#FF8981", "#F7C376"


@lru_cache
def font(size, heavy=False):
    style = "Bold" if heavy else "Medium"
    return ImageFont.truetype(f"/usr/share/fonts/opentype/noto/NotoSansCJK-{style}.ttc", size, index=3)


def text(d, x, y, value, size=24, color=WHITE, heavy=False, right=False):
    d.text((x, y), value, fill=color, font=font(size, heavy), anchor="rm" if right else "lm")


def read(path):
    return json.loads(path.read_text())


def rows(path):
    return [json.loads(l) for l in path.read_text().splitlines()]


def patch(draw, x, y, width, height, fill=CARD):
    draw.rounded_rectangle([x, y, x+width, y+height], radius=10, fill=fill)


def frameset(w, h):
    scene = Image.new("RGB", (w, h), BG)
    return scene, ImageDraw.Draw(scene)


def video(stream, size, fps, path, ffmpeg):
    w, h = size
    path.parent.mkdir(exist_ok=True)
    if path.with_suffix(".mp4").exists():
        raise ValueError("new destination required")
    cmd = [ffmpeg, "-nostdin", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
           "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "fast", "-threads", "2",
           "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "faststart", str(path.with_suffix(".mp4"))]
    count = 0
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        try:
            for frame in stream:
                if frame.size != size or frame.mode != "RGB":
                    raise ValueError("unexpected frame size")
                proc.stdin.write(frame.tobytes())
                count += 1
        finally:
            proc.stdin.close()
    if proc.returncode or not count:
        raise ValueError("encoding failed")
    for suffix, encoder in ((".webm", ["-c:v", "libvpx-vp9", "-threads", "2", "-speed", "4",
                                        "-row-mt", "1", "-crf", "26", "-b:v", "0"]),
                            (".gif", ["-vf", "fps=5,scale=640:-2:flags=lanczos", "-loop", "0"])):
        subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-i", str(path.with_suffix(".mp4")),
                        *encoder, str(path.with_suffix(suffix))], check=True)
    for suffix in (".mp4", ".webm", ".gif"):
        # Decode the whole output to catch truncation and unreadable formats.
        subprocess.run([ffmpeg, "-nostdin", "-xerror", "-loglevel", "error", "-i",
                        str(path.with_suffix(suffix)), "-f", "null", "-"], check=True)
    print(path, count, fps)


def optics(root, out):
    image, d = frameset(1536, 1000)
    text(d, 38, 37, "RM27    /    相機安裝     •     全場靜態擺位", 21, TEAL, True)
    text(d, 1498, 37, "AR0234     1920 × 1080     HFOV 92°     VFOV 60.4°", 21, MUTED, right=True)
    text(d, 38, 102, "下傾 12° 能看到哪裡？", 44, WHITE, True)
    text(d, 1498, 106, "同一個名義針孔模型，尚未量測畸變與裝配誤差", 21, MUTED, right=True)
    top = {r["photo"]: r for r in rows(root/"top92/views-1920.jsonl")}
    stage = {r["photo"]: r for r in rows(root/"stage92/stages.jsonl")}
    trials = [
        ("parked_12_1920.png", "起飛前，標籤在機腹下方", "腳下 ID 27 不在視野內", "27"),
        ("return_50_12_1920.png", "退後 50 cm，高 32 cm", "可見機庫頂面與 ID 27", "27"),
        ("plate_150_12_1920.png", "距板 150 cm，高 50 cm", "能估出中心圖案的姿態", "plate"),
        ("stage_35_25_12.png", "距板 35 cm，高 25 cm", "下傾 12°，圖案被下緣截斷", "plate"),
        ("stage_35_25_20.png", "相同位置，改為下傾 20°", "可見完整圖案", "plate"),
        ("stage_35_16_12.png", "距板 35 cm，高 16 cm", "維持 12°，降低高度也可見", "plate")
    ]
    for i, (photo, desc, label, name) in enumerate(trials):
        x, y = 36+(i % 3)*494, 164+(i//3)*388
        patch(d, x, y, 478, 369)
        frame = Image.open(root/("top92" if photo in top else "stage92")/photo)
        image.paste(frame.resize((478, 269), Image.Resampling.LANCZOS), (x, y))
        obs = top[photo]["readout"][name] if photo in top else stage[photo]["methods"]["aligned"]
        if obs["status"] == "pose":
            cx, cy = np.array(obs["center"])*[478/1920, 269/1080]+[x, y]
            for dx, dy in [(-9, 0), (0, -9)]:
                d.line((cx+dx, cy+dy, cx-dx, cy-dy), fill=TEAL, width=2)
        text(d, x+14, y+299, desc, 23, WHITE, True)
        text(d, x+14, y+341, label, 20, TEAL if obs["status"] == "pose" else AMBER)
    text(d, 38, 961, "距離為水平距離，高度由機體中心相對頂面或板心量起。十字標示演算法量到的中心。", 20, MUTED)
    text(d, 1498, 961, "暫用 80 mm 印刷圖案", 20, MUTED, right=True)
    image.save(out/"ar0234.png")


def green(root, out):
    directory = root/"frozen/green"
    archive = read(directory/"summary.json")
    trace = {(r["case"], r["seq"], r["mode"]):r for r in rows(directory/"trace.jsonl") if r["seed"] == 73}
    modes = (("led", "原 LED"), ("chroma", "色差 + 時序追蹤"))
    cases = [("dim", "弱光"), ("glare", "鄰近反光"), ("small3", "小光點"), ("gap300", "遮擋 0.3 秒"),
             ("cross", "兩燈交錯"), ("identical_decoy", "外觀相同的干擾燈")]
    for i, (case, name) in enumerate(cases):
        for j, (bgr, target) in enumerate(frames(case, 73)):
            im, d = frameset(1344, 720)
            text(d, 24, 31, "RM27   /   綠燈追蹤    •    合成影像  20 Hz", 21, TEAL, True)
            text(d, 672, 31, f"{i+1} / {len(cases)}     {name}", 23, WHITE, True)
            text(d, 1320, 31, f"seed 73     {j+1:02d} / 48", 20, MUTED, right=True)
            for col, (mode, title) in enumerate(modes):
                x, y = 24+col*656, 117
                patch(d, x, 64, 640, 591)
                text(d, x+14, 90, title, 22, WHITE, True)
                r = trace[case, j, mode]
                if r["target"] != (None if target is None else list(target)):
                    raise ValueError("case identity mismatch")
                frame = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                im.paste(frame, (x, y))
                if r["kind"] == "measured":
                    px, py = np.asarray(r["xy"])+[x, y]
                    correct = r["error"] is not None and r["error"] <= 3.
                    color = TEAL if correct else CORAL
                    mark = "當幀命中" if correct else "誤報" if target is None else "量錯位置"
                    d.ellipse([px-24, py-24, px+24, py+24], outline=color, width=3)
                else:
                    mark = "僅預測" if r["kind"] == "predicted" else "無直接量測"
                    color = AMBER if target is not None else MUTED
                text(d, x+14, 626, mark, 21, color, True)
                group = archive[mode]["cases"][case]
                result = (f"命中 {group['hit']} / {group['visible']}" if group["visible"]
                          else f"誤報 {group['false']} / {group['absent']}")
                text(d, x+624, 626, "三組種子    "+result, 20, MUTED, right=True)
            text(d, 24, 685, "綠圈為直接命中（≤3 px），紅圈為誤報或錯認。預測不計命中。", 20, MUTED)
            text(d, 1320, 685, "同一曝光    •    僅供辨識比較", 20, MUTED, right=True)
            d.rectangle((0, 716, int(1344*(i*48+j+1)/288), 719), fill=TEAL)
            if j == 17:
                im.save(out/(case+".png"))
            yield im


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--ffmpeg", required=True)
    args = p.parse_args()
    args.out.mkdir()
    cv2.setNumThreads(1)
    optics(args.root, args.out)
    video(green(args.root, args.out), (1344, 720), 20, args.out/"green", args.ffmpeg)
