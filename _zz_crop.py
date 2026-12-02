# -*- coding: utf-8 -*-
"""Crop a region of a template render for close inspection.
python _zz_crop.py <page> <x0> <y0> <x1> <y1> <out.jpg>   (coords in 1600x900 space)
"""
import sys, io, glob, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image

DIR = r"D:\0.computer\1.Python\ppt-helper\_tpl_new\renders"
p = int(sys.argv[1])
x0, y0, x1, y1 = [int(v) for v in sys.argv[2:6]]
out = sys.argv[6]
f = [x for x in glob.glob(os.path.join(DIR, "*.PNG"))
     if ''.join(c for c in os.path.basename(x) if c.isdigit()) == str(p)][0]
im = Image.open(f).convert("RGB")
c = im.crop((x0, y0, x1, y1))
scale = max(1, int(1500 / max(c.width, 1)))
if scale > 1:
    c = c.resize((c.width * scale, c.height * scale), Image.LANCZOS)
c.save(out, quality=95)
print("->", out, c.size, "from", os.path.basename(f), im.size)
