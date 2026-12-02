# -*- coding: utf-8 -*-
import sys, io, os, json
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from pptx import Presentation
from pptx.util import Emu

SRC = r"C:\0.PPT标杆库\修改2最终版11(1).pptx"
prs = Presentation(SRC)
print("slide size:", prs.slide_width, prs.slide_height,
      "=", prs.slide_width/914400, "x", prs.slide_height/914400, "in")
print("slides:", len(prs.slides))
EMU = 914400.0
for i, s in enumerate(prs.slides, 1):
    print(f"\n===== P{i:02d}  layout={s.slide_layout.name} shapes={len(s.shapes)}")
    for j, sh in enumerate(s.shapes):
        try:
            x, y, w, h = sh.left/EMU, sh.top/EMU, sh.width/EMU, sh.height/EMU
        except Exception:
            x = y = w = h = None
        pos = f"({x:.2f},{y:.2f}) {w:.2f}x{h:.2f}" if x is not None else "?"
        txt = ""
        if sh.has_text_frame:
            txt = sh.text_frame.text.replace("\n", " ⏎ ")[:70]
        st = sh.shape_type
        print(f"  [{j:02d}] {str(st):<22} name={sh.name[:28]:<28} {pos}  {txt}")
