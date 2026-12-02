# -*- coding: utf-8 -*-
"""Crop/resize chosen photos to the exact aspect each slide slot needs."""
import sys, io, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image, ImageOps

RAW = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\images\raw"
OUT = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\images"
os.makedirs(OUT, exist_ok=True)

# name, src, aspect(w/h), long_edge, crop(keepL,keepT,keepR,keepB), sharpen
JOBS = [
    # 03 张国臂掖 — 两张图 5.60x3.19
    ("01-gulou.jpg",       "gulou_03.jpg",     1.755, 1500, (0.02, 0.00, 0.98, 1.00), True),
    ("02-qilian.jpg",      "qilian_00.jpg",    1.755, 1500, (0.00, 0.06, 1.00, 1.00), True),
    # 04 设问 — 竖幅 5.73x6.59
    ("03-qilian-tall.jpg", "qilian_05.jpg",    0.870, 1100, (0.10, 0.00, 0.90, 1.00), True),
    # 08 前门后院 — 3.87x2.58
    ("04-fuyintang.jpg",   "fuyintang_01.jpg", 1.500, 1300, (0.00, 0.00, 0.97, 0.85), True),
    ("05-hall.jpg",        "memorial_04.jpg",  1.500, 1300, (0.02, 0.02, 0.98, 0.91), True),
    # 12 牺牲 — 满版 13.33x6.67
    ("06-relief.jpg",      "memorial_07.jpg",  2.000, 2000, (0.03, 0.00, 0.97, 1.00), True),
    # 13 守护者 — 宽幅 13.33x2.01 / 内嵌 4.11x2.00
    ("07-grass-wide.jpg",  "grass_00.jpg",     6.630, 2600, (0.06, 0.42, 0.94, 0.96), True),
    ("08-yugu3.jpg",       "yugu_03.jpg",      2.055, 1200, (0.02, 0.00, 0.98, 0.97), True),
    # 14 老奶奶 — 5.79x3.94
    ("09-herd.jpg",        "grass_02.jpg",     1.470, 1400, (0.00, 0.00, 1.00, 0.90), True),
    ("10-yugu4.jpg",       "yugu_04.jpg",      1.470, 1400, (0.00, 0.00, 1.00, 1.00), True),
    # 16 纪念馆 — 5.94x3.36 (两张同规格)
    ("11-memorial-ext.jpg", "memorial_03.jpg", 1.770, 1400, (0.02, 0.06, 0.98, 0.94), True),
    # 17 宣讲队 — 卡片内图约 2.1:1
    ("12-grass.jpg",       "grass_00.jpg",     2.100, 1400, (0.00, 0.20, 1.00, 0.95), True),
    # 21 石榴花开 — 满版 16:9
    ("13-shiliu.jpg",      "shiliu_02.jpg",    1.778, 2000, (0.00, 0.00, 1.00, 1.00), True),
]

made = []
for name, src, aspect, long_edge, keep, sharp in JOBS:
    p = os.path.join(RAW, src)
    im = Image.open(p).convert("RGB")
    im = ImageOps.exif_transpose(im)
    W, H = im.size
    kl, kt, kr, kb = keep
    im = im.crop((int(W * kl), int(H * kt), int(W * kr), int(H * kb)))
    W, H = im.size
    # crop to target aspect, centred
    if W / H > aspect:
        newW = int(H * aspect)
        x0 = (W - newW) // 2
        im = im.crop((x0, 0, x0 + newW, H))
    else:
        newH = int(W / aspect)
        y0 = int((H - newH) * 0.4)
        im = im.crop((0, y0, W, y0 + newH))
    im = im.resize((long_edge, max(1, int(long_edge / aspect))), Image.LANCZOS)
    if sharp:
        from PIL import ImageEnhance
        im = ImageEnhance.Contrast(im).enhance(1.06)
        im = ImageEnhance.Color(im).enhance(1.04)
    dst = os.path.join(OUT, name)
    im.save(dst, quality=92, optimize=True)
    made.append(name)
    print(f"{name:22s} {src:20s} -> {im.size}  {os.path.getsize(dst)//1024}KB")

print("\n", len(made), "images")
