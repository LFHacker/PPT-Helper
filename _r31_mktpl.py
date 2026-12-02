# -*- coding: utf-8 -*-
"""把模板做成 23 页基底：删掉第19页说明页，再复制 5 页供复用。"""
import copy, json
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

SRC=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
DST=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template23.pptx"

def delete_slide(prs, idx):
    sldIdLst = prs.slides._sldIdLst
    ids = list(sldIdLst)
    r_id = ids[idx].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
    prs.part.drop_rel(r_id)
    sldIdLst.remove(ids[idx])

def duplicate_slide(prs, idx):
    src = prs.slides[idx]
    new = prs.slides.add_slide(src.slide_layout)
    for sh in list(new.shapes):
        sh._element.getparent().remove(sh._element)
    for sh in src.shapes:
        new.shapes._spTree.append(copy.deepcopy(sh._element))
    # 复制关系（图片/超链接等），保留原 rId
    for rId, rel in src.part.rels.items():
        if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
            continue
        new.part.rels.add_relationship(rel.reltype, rel.target_part, rId, rel.is_external)
    if src.has_notes_slide:
        try:
            new.notes_slide.notes_text_frame.text = src.notes_slide.notes_text_frame.text
        except Exception:
            pass
    return new

prs = Presentation(SRC)
print("原始页数", len(prs.slides.__iter__.__self__._sldIdLst))
# 1) 删说明页（第19页，index 18）
delete_slide(prs, 18)
print("删说明页后", len(prs.slides._sldIdLst))
# 2) 复制需要复用的页：模板页 5,6,8,13,16（删页后 index 不变，因都在18之前）
for tplno in (5,6,8,13,16):
    duplicate_slide(prs, tplno-1)
print("复制后", len(prs.slides._sldIdLst))
prs.save(DST)

# 3) 校验：页数、每页形状数、图片关系
chk = Presentation(DST)
for i, sl in enumerate(chk.slides, 1):
    nimg = sum(1 for r in sl.part.rels.values() if "image" in r.reltype)
    print(i, len(sl.shapes), "imgs", nimg)
