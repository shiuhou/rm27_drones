"""Figures for matched exposure sensitivity and level approach to the AprilTag."""
import argparse
from pathlib import Path

from PIL import Image

from .presentation import AMBER, CORAL, MUTED, SKY, TEAL, WHITE, frameset, patch, rows, text


def mount(root, out):
    base = root/"mounts01"
    photos = rows(base/"measurements.jsonl")
    measures = {(r["mount"], r["tick"]): r["measurement"] for r in photos}
    image, d = frameset(1600, 968)
    text(d, 32, 35, "RM27    /    AR0234    •    機身上的安裝位置", 21, TEAL, True)
    text(d, 1562, 35, "92° 水平視角    /    同一下傾角 12°    /    1920 × 1080", 21, MUTED, right=True)
    text(d, 32, 100, "後移並抬高鏡頭，能更晚看清固定圖案", 40, WHITE, True)
    text(d, 1562, 101, "第一趟實際運動重建，僅比較光學效果", 21, SKY, right=True)
    for j, (key, label) in enumerate([("x60_z8_d12", "原位置    前 60 mm，上 8 mm"),
                                      ("x30_z25_d12", "候選位置    前 30 mm，上 25 mm")]):
        y = 163+j*336
        text(d, 32, y, label, 24, WHITE, True)
        hits = [r["t"] for r in photos if r["mount"] == key and r["measurement"]["status"] == "pose"]
        text(d, 1562, y, f"選取的 50 張中有 {len(hits)} 張可估姿態     /     最後一次 {max(hits):.2f} s",
             21, TEAL, right=True)
        for k, tick in enumerate([5100, 5130, 5160, 5200]):
            x, Y = 32+k*388, y+29
            patch(d, x, Y, 372, 263)
            with Image.open(base/key/f"{tick:05d}.png") as exposure:
                image.paste(exposure.resize((372, 209), Image.Resampling.LANCZOS), (x, Y))
            m = measures[key, tick]
            good = m["status"] == "pose"
            text(d, x+15, Y+235, f"{tick*.005:.2f} s", 21, WHITE)
            text(d, x+355, Y+235, "可估姿態" if good else "圖案不完整" if k < 3 else "失視", 21,
                 TEAL if good else AMBER, True, right=True)
    text(d, 32, 837, "首觸在 25.9826 s 發生。兩個位置都未能持續看到圖案，仍須靠其他感測跨過遮擋。", 23, WHITE)
    text(d, 32, 889, "尺寸以機體質心為基準。這裡只移動光心，還沒加入相機外殼、質量和安裝公差。", 20, MUTED)
    text(d, 32, 929, "末次成功前也可能漏檢。下排在 25.75 s 未能估姿態，25.80 s 再次成功。", 20, MUTED)
    image.save(out/"mount.png")


def parking(root, out):
    from .lens_study import BEHIND, ABOVE
    archive = root/"parking92"
    records = rows(archive/"visibility.jsonl")
    image, d = frameset(1600, 938)
    text(d, 32, 40, "RM27    /    機庫頂面    •    AprilTag 36h11    /    ID 27", 21, TEAL, True)
    text(d, 1563, 40, "80 mm 黑框    /    高度與後退距離以機體質心計", 21, MUTED, right=True)
    text(d, 32, 106, "前鏡頭能在什麼位置看見停機標籤？", 40, WHITE, True)
    text(d, 1563, 107, "水平飛行姿態    /    鏡頭下傾 12°    /    向右距離增加", 21, MUTED, right=True)
    palette = [(TEAL, "完整姿態"), (SKY, "僅解碼"), ("#364A5B", "未解碼"), (CORAL, "幾何干涉")]
    for j, (color, label) in enumerate(palette):
        x = 36+j*172
        d.rectangle([x, 159, x+24, 180], fill=color)
        text(d, x+35, 169, label, 20, WHITE)
    text(d, 1563, 169, "同一個水平位置與高度各取一張合成曝光，沒有機體運動", 20, MUTED, right=True)
    for j, (key, mount_name) in enumerate([("original", "原位置"), ("raised", "後移並抬高")]):
        left, top = 32+777*j, 219
        patch(d, left, top, 755, 545)
        group = [q for q in records if not q["parked"] and q["mount"] == key]
        valid = [q for q in group if q["contacts"] == 0]
        got = sum(q["status"] == "pose" for q in valid)
        text(d, left+20, top+32, mount_name, 26, WHITE, True)
        text(d, left+732, top+32, f"完整姿態    {got} / {len(valid)} 無干涉位置", 20, TEAL, True, right=True)
        x0, y0 = left+72, top+73
        for q in group:
            xi = BEHIND.index(q["behind_m"])
            yi = ABOVE[::-1].index(q["above_m"])
            col = 3 if q["contacts"] else 0 if q["status"] == "pose" else 1 if q["decoded"] else 2
            x, y = x0+xi*60, y0+yi*43
            d.rounded_rectangle([x, y, x+54, y+37], radius=4, fill=palette[col][0])
            if xi == 0:
                text(d, x-14, y+17, str(round(q["above_m"]*100)), 18, MUTED, right=True)
            if yi == len(ABOVE)-1:
                text(d, x+10, y+60, str(round(q["behind_m"]*100)), 18, MUTED)
        text(d, left+19, top+504, "上方為離頂面高度 ↑", 19, MUTED)
        text(d, left+731, top+504, "後退距離 →     單位 cm", 19, MUTED, right=True)
    text(d, 32, 808, "例如後退 50 cm、高 32 cm，視野和直接停在標籤上方不同。零距離那列是飛機正下方。", 22, WHITE)
    text(d, 32, 857, "圖中只比較可視性。斜視時即使解碼成功，法線仍可能有歧義。起飛前標籤被機腹遮住。", 20, MUTED)
    text(d, 32, 898, "臨時機庫頂蓋    /    142 g 仿真機體    /    水平 92° 名義鏡頭    /    未測真實畸變與鏡頭對焦", 19, MUTED)
    image.save(out/"parking.png")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("kind", choices=("parking", "mount"))
    a = p.parse_args()
    folder = a.root/"figures"
    if (folder/(a.kind+".png")).exists():
        raise FileExistsError(a.kind)
    {"mount":mount, "parking":parking}[a.kind](a.root, folder)
