# -*- coding: utf-8 -*-
"""Contact sheet from explicit page numbers: python _tplsheet.py out.jpg 1 2 12 11"""
import sys, io, os, glob
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image, ImageDraw, ImageFont

DIR = r"D:\0.computer\1.Python\ppt-helper\_tpl_new\renders"
files = glob.glob(os.path.join(DIR, "*.PNG"))
byno = {}
for f in files:
    base = os.path.splitext(os.path.basename(f))[0]
    digits = ''.join(ch for ch in base if ch.isdigit())
    if digits:
        byno[int(digits)] = f

out = sys.argv[1]
nos = [int(x) for x in sys.argv[2:]]
cols = 2 if len(nos) <= 4 else 3
tw = 700 if len(nos) <= 4 else 470
pad, lab = 8, 26
th = int(tw * 9 / 16)
rows = (len(nos) + cols - 1) // cols
W = cols * (tw + pad) + pad
H = rows * (th + lab + pad) + pad
sheet = Image.new("RGB", (W, H), (240, 240, 240))
d = ImageDraw.Draw(sheet)
font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 18)
for i, n in enumerate(nos):
    r, c = divmod(i, cols)
    x = pad + c * (tw + pad)
    y = pad + r * (th + lab + pad)
    f = byno.get(n)
    if not f:
        d.text((x + 8, y + 8), "P%d missing" % n, fill=(200, 0, 0), font=font)
        continue
    im = Image.open(f).convert("RGB").resize((tw, th), Image.LANCZOS)
    sheet.paste(im, (x, y))
    d.text((x + 4, y + th + 3), "P%02d" % n, fill=(0, 0, 0), font=font)
sheet.save(out, quality=90)
print("->", out, sheet.size)
