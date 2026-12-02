# -*- coding: utf-8 -*-
"""Sheet of specific rendered pages: python _zz_pages.py out.jpg n1 n2 ...
(or with --dir to point elsewhere)
"""
import sys, io, os, glob
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image, ImageDraw, ImageFont

DIR = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\renders"
args = sys.argv[1:]
out = args[0]
nos = [int(x) for x in args[1:]]
cols = 2 if len(nos) <= 4 else 3
tw = 700 if len(nos) <= 4 else 470
pad, lab = 8, 26
th = int(tw * 9 / 16)
rows = (len(nos) + cols - 1) // cols
W = cols * (tw + pad) + pad
H = rows * (th + lab + pad) + pad
sh = Image.new("RGB", (W, H), (238, 238, 238))
dr = ImageDraw.Draw(sh)
font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 18)
files = {}
for f in glob.glob(os.path.join(DIR, "*.PNG")):
    d = ''.join(c for c in os.path.basename(f) if c.isdigit())
    if d:
        files[int(d)] = f
for i, n in enumerate(nos):
    r, c = divmod(i, cols)
    x = pad + c * (tw + pad)
    y = pad + r * (th + lab + pad)
    f = files.get(n)
    if not f:
        dr.text((x + 8, y + 8), "P%d missing" % n, fill=(200, 0, 0), font=font)
        continue
    im = Image.open(f).convert("RGB").resize((tw, th), Image.LANCZOS)
    sh.paste(im, (x, y))
    dr.text((x + 4, y + th + 3), "P%02d" % n, fill=(0, 0, 0), font=font)
sh.save(out, quality=92)
print("->", out, sh.size)
