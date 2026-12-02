# -*- coding: utf-8 -*-
"""Dump media + text inventory with absolute coordinates for selected pages."""
import sys, io, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from pptx import Presentation
from pptx.util import Emu

SRC = r"C:\0.PPT标杆库\修改2最终版11(1).pptx"
PAGES = [int(x) for x in sys.argv[1:]] or [12]
EMU = 914400.0
prs = Presentation(SRC)

def walk(shapes, ox=0.0, oy=0.0, depth=0, path=""):
    for i, sh in enumerate(shapes):
        try:
            x, y, w, h = sh.left / EMU, sh.top / EMU, sh.width / EMU, sh.height / EMU
        except Exception:
            x = y = w = h = 0.0
        ax, ay = ox + x, oy + y
        tag = f"{path}{i:02d}"
        st = str(sh.shape_type).split(" ")[0]
        txt = ""
        if sh.has_text_frame and sh.text_frame.text.strip():
            txt = sh.text_frame.text.replace("\n", " / ")[:64]
        print(f"{'  '*depth}[{tag}] {st:<16} ({ax:6.2f},{ay:6.2f}) {w:5.2f}x{h:5.2f}  {sh.name[:22]:<22} {txt}")
        if sh.shape_type == 6:   # group
            walk(sh.shapes, ax, ay, depth + 1, tag + ".")

for p in PAGES:
    s = prs.slides[p - 1]
    print(f"\n########## P{p:02d} ({len(s.shapes)} top-level shapes)")
    walk(s.shapes)
