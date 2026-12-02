# -*- coding: utf-8 -*-
"""Sheet from explicit image filenames.
python _zz_pick.py <out.jpg> <fname1> <fname2> ...
"""
import sys, io, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image, ImageDraw, ImageFont

RAW = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\images\raw"
out = sys.argv[1]
names = sys.argv[2:]
cols = 2
tw = 690
pad, lab = 8, 24
tiles = []
for n in names:
    p = os.path.join(RAW, n)
    im = Image.open(p).convert("RGB")
    th = int(tw * im.height / im.width)
    tiles.append((n, im.resize((tw, th), Image.LANCZOS)))
rows = (len(tiles) + cols - 1) // cols
rowh = [0] * rows
for i, (n, im) in enumerate(tiles):
    r = i // cols
    rowh[r] = max(rowh[r], im.height)
W = cols * (tw + pad) + pad
H = sum(h + lab + pad for h in rowh) + pad
sh = Image.new("RGB", (W, H), (240, 240, 240))
dr = ImageDraw.Draw(sh)
font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 17)
y = pad
for r in range(rows):
    for c in range(cols):
        i = r * cols + c
        if i >= len(tiles):
            continue
        n, im = tiles[i]
        x = pad + c * (tw + pad)
        sh.paste(im, (x, y))
        dr.text((x + 4, y + im.height + 3), n, fill=(0, 0, 0), font=font)
    y += rowh[r] + lab + pad
sh.save(out, quality=90)
print("->", out, sh.size)
