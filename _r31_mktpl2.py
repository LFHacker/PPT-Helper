import copy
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
    for rId, rel in src.part.rels.items():
        if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
            continue
        new.part.rels._add_relationship(rel.reltype, rel.target_part, rId, rel.is_external)
    if src.has_notes_slide:
        try:
            new.notes_slide.notes_text_frame.text = src.notes_slide.notes_text_frame.text
        except Exception:
            pass
    return new

prs = Presentation(SRC)
delete_slide(prs, 18)
for tplno in (5,6,8,13,16):
    duplicate_slide(prs, tplno-1)
prs.save(DST)
chk = Presentation(DST)
print("总页数", len(chk.slides._sldIdLst))
for i, sl in enumerate(chk.slides, 1):
    nimg = sum(1 for r in sl.part.rels.values() if "image" in r.reltype)
    print(i, "shapes", len(sl.shapes), "imgs", nimg)
