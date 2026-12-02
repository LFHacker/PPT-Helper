# -*- coding: utf-8 -*-
"""模板 23 页基底：删第19页说明页，另复制 5 页供复用（rId 安全重映射）。"""
import copy
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SRC = r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
DST = r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template23.pptx"

def delete_slide(prs, idx):
    lst = prs.slides._sldIdLst
    ids = list(lst)
    r_id = ids[idx].get(f"{{{RNS}}}id")
    prs.part.drop_rel(r_id)
    lst.remove(ids[idx])

def duplicate_slide(prs, idx):
    src = prs.slides[idx]
    new = prs.slides.add_slide(src.slide_layout)
    for sh in list(new.shapes):
        sh._element.getparent().remove(sh._element)
    # 先搬关系，记录 旧rId -> 新rId
    rid_map = {}
    for rId, rel in src.part.rels.items():
        if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
            continue
        new_rid = new.part.rels._add_relationship(rel.reltype, rel.target_part, False)
        rid_map[rId] = new_rid
    # 再搬形状，并按映射改写 r:embed / r:link / r:id
    for sh in src.shapes:
        el = copy.deepcopy(sh._element)
        for node in el.iter():
            for k, v in list(node.attrib.items()):
                if k.startswith("{%s}" % RNS) and v in rid_map:
                    node.set(k, rid_map[v])
        new.shapes._spTree.append(el)
    if src.has_notes_slide:
        try:
            new.notes_slide.notes_text_frame.text = src.notes_slide.notes_text_frame.text
        except Exception:
            pass
    return new

prs = Presentation(SRC)
delete_slide(prs, 18)                      # 删掉“稻壳儿模板使用说明”页
for tplno in (5, 6, 8, 13, 16):            # 这 5 页要被用两次
    duplicate_slide(prs, tplno - 1)
prs.save(DST)

chk = Presentation(DST)
print("总页数", len(chk.slides._sldIdLst))
for i, sl in enumerate(chk.slides, 1):
    nimg = sum(1 for r in sl.part.rels.values() if "image" in r.reltype)
    txt = sum(1 for s in sl.shapes if getattr(s, "has_text_frame", False) and s.text_frame.text.strip())
    print(f"  P{i:02d} shapes={len(sl.shapes)} imgs={nimg} textshapes={txt}")
