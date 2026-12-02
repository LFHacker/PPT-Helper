# -*- coding: utf-8 -*-
"""Sheet builder (unique name to avoid collisions).
python _zz_sheet.py <imgdir> <out.jpg> [cols] [thumb] [start] [count]
"""
import sys, io, os, glob, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image, ImageDraw, ImageFont


def nkey(s):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', s)]


def make(src, out, cols=4, tw=330, start=0, count=999):
    files = [f for f in glob.glob(os.path.join(src, "*"))
             if f.lower().endswith((".jpg", ".jpeg", ".png"))]
    files = [f for f in files if not os.path.basename(f).startswith("_")]
    files.sort(key=lambda p: nkey(os.path.basename(p)))
    files = files[start:start + count]
    if not files:
        print("none"); return
    im0 = Image.open(files[0])
    th = int(tw * im0.height / im0.width)
    lab = 24
    rows = (len(files) + cols - 1) // cols
    pad = 6
    W = cols * (tw + pad) + pad
    H = rows * (th + lab + pad) + pad
    sh = Image.new("RGB", (W, H), (238, 238, 238))
    dr = ImageDraw.Draw(sh)
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 15)
    for i, f in enumerate(files):
        c, r = i % cols, i // cols
        x = pad + c * (tw + pad)
        y = pad + r * (th + lab + pad)
        im = Image.open(f).convert("RGB").resize((tw, th), Image.LANCZOS)
        sh.paste(im, (x, y))
        dr.text((x + 3, y + th + 3), os.path.basename(f)[:30], fill=(0, 0, 0), font=font)
    sh.save(out, quality=88)
    print("->", out, sh.size, len(files))


if __name__ == "__main__":
    a = sys.argv[1:]
    make(a[0], a[1],
         int(a[2]) if len(a) > 2 else 4,
         int(a[3]) if len(a) > 3 else 330,
         int(a[4]) if len(a) > 4 else 0,
         int(a[5]) if len(a) > 5 else 999)
