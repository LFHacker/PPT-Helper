# -*- coding: utf-8 -*-
"""Full inventory: text (full), run sizes/colors, picture geometry+rel. For chosen pages."""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from pptx import Presentation
from pptx.util import Emu

SRC = r"C:\0.PPT标杆库\修改2最终版11(1).pptx"
EMU = 914400.0
prs = Presentation(SRC)
pages = [int(x) for x in sys.argv[1:]]

def emu_in(v):
    try:
        return round(v / EMU, 2)
    except Exception:
        return None

def show(sh, path):
    st = str(sh.shape_type).split(" ")[0]
    x, y = emu_in(sh.left), emu_in(sh.top)
    w, h = emu_in(sh.width), emu_in(sh.height)
    extra = ""
    if st.startswith("PICTURE"):
        try:
            blip = sh._element.blipFill.blip
            extra = " rid=" + str(blip.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed'))
        except Exception:
            extra = " rid=?"
    print(f"[{path}] {st} ({x},{y}) {w}x{h} name={sh.name}{extra}")
    if sh.has_text_frame:
        for pi, para in enumerate(sh.text_frame.paragraphs):
            runs = []
            for r in para.runs:
                sz = r.font.size.pt if r.font.size else None
                col = None
                try:
                    if r.font.color and r.font.color.type is not None:
                        col = str(r.font.color.rgb)
                except Exception:
                    col = "theme"
                runs.append((r.text, sz, col, r.font.bold, r.font.name))
            if runs or para.text.strip():
                print(f"   p{pi} align={para.alignment} :: {runs}")

for p in pages:
    s = prs.slides[p - 1]
    print(f"\n==================== P{p:02d} ====================")
    for i, sh in enumerate(s.shapes):
        show(sh, f"{i:02d}")
        if sh.shape_type == 6:
            for j, c in enumerate(sh.shapes):
                show(c, f"{i:02d}.{j:02d}")
                if c.shape_type == 6:
                    for k, cc in enumerate(c.shapes):
                        show(cc, f"{i:02d}.{j:02d}.{k:02d}")
