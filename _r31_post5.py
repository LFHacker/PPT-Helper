# -*- coding: utf-8 -*-
"""后处理：①把 3 张实拍按量好的矩形插进模板图位；②统一封面/结尾 4~6 个大字的字体。"""
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.oxml.ns import qn
import os

PROJ=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao"
SRC=os.path.join(PROJ,"out","deck_v4.pptx")
DST=os.path.join(PROJ,"out","deck_v5.pptx")
IMG=os.path.join(PROJ,"images","processed")

prs=Presentation(SRC)

def add_pic(slide, path, L,T,W,H):
    slide.shapes.add_picture(path, Inches(L), Inches(T), Inches(W), Inches(H))
    print(f"  + {os.path.basename(path)}  L={L} T={T} W={W} H={H}")

print("插图：")
add_pic(prs.slides[7],  os.path.join(IMG,"08_card.jpg"),   0.952, 2.110, 3.005, 4.355)  # P08 重点难点
add_pic(prs.slides[11], os.path.join(IMG,"12_card.jpg"),   0.952, 2.110, 3.005, 4.355)  # P12 议题一
add_pic(prs.slides[13], os.path.join(IMG,"14_panel.jpg"), 10.000, 3.310, 2.300, 3.030)  # P14 议题二

TITLE_FONT = "方正北魏楷书_GBK"
def force_font(slide, names):
    n=0
    def walk(shapes):
        for sh in shapes:
            try: st=sh.shape_type
            except Exception: st=None
            if st==6 and hasattr(sh,"shapes"):
                yield from walk(sh.shapes); continue
            yield sh
    for sh in walk(slide.shapes):
        if sh.name not in names: continue
        if not getattr(sh,"has_text_frame",False): continue
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if not r.text.strip(): continue
                r.font.name=TITLE_FONT
                rPr=r._r.get_or_add_rPr()
                for tag in ("a:ea","a:cs"):
                    el=rPr.find(qn(tag))
                    if el is None:
                        el=rPr.makeelement(qn(tag),{}); rPr.append(el)
                    el.set("typeface", TITLE_FONT)
                n+=1
    return n

print("统一大标题字体：")
print("  封面 6 字:", force_font(prs.slides[0],  {"矩形 66","矩形 67","矩形 68","矩形 63","矩形 64","矩形 65"}), "个 run")
print("  结尾 4 字:", force_font(prs.slides[21], {"矩形 66","矩形 68","矩形 28","矩形 29"}), "个 run")

prs.save(DST)
print("已保存", DST, os.path.getsize(DST))

