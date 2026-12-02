# -*- coding: utf-8 -*-
"""Compact inventory: skip nav-bar chrome (shapes in top strip)."""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from pptx import Presentation
from pptx.util import Emu

SRC = r"C:\0.PPT标杆库\修改2最终版11(1).pptx"
EMU = 914400.0
prs = Presentation(SRC)
pages = [int(x) for x in sys.argv[1:]]

NAV_WORDS = ("激活导入", "理论深耕", "现实观照", "知行转化", "课后总结", "教学三维",
             "问题驱动", "案例库更新", "生成型任务")


def alltext(sh):
    t = []
    if sh.has_text_frame:
        t.append(sh.text_frame.text)
    if sh.shape_type == 6:
        for c in sh.shapes:
            t.append(alltext(c))
    return " ".join(t)


def show(sh, path):
    st = str(sh.shape_type).split(" ")[0]
    x, y = round(sh.left / EMU, 2), round(sh.top / EMU, 2)
    w, h = round(sh.width / EMU, 2), round(sh.height / EMU, 2)
    extra = ""
    if st.startswith("PICTURE"):
        try:
            extra = " rid=" + str(sh._element.blipFill.blip.get(
                '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed'))
        except Exception:
            extra = " rid=?"
    print(f"[{path}] {st} ({x},{y}) {w}x{h} {sh.name}{extra}")
    if sh.has_text_frame:
        for pi, para in enumerate(sh.text_frame.paragraphs):
            if not para.text.strip():
                continue
            sizes = sorted({(r.font.size.pt if r.font.size else None) for r in para.runs},
                           key=lambda v: (v is None, v))
            fonts = sorted({(r.font.name or "-") for r in para.runs})
            print(f"   p{pi} sz={sizes} font={fonts} :: {para.text}")


for p in pages:
    s = prs.slides[p - 1]
    print(f"\n=========== P{p:02d} ===========")
    for i, sh in enumerate(s.shapes):
        txt = alltext(sh)
        top = sh.top / EMU
        if top < 1.05 and any(w in txt for w in NAV_WORDS):
            continue
        if str(sh.shape_type).startswith("LINE") or sh.name.startswith("直接连接符"):
            continue
        show(sh, f"{i:02d}")
        if sh.shape_type == 6:
            for j, c in enumerate(sh.shapes):
                if str(c.shape_type).startswith("LINE"):
                    continue
                show(c, f"{i:02d}.{j:02d}")
