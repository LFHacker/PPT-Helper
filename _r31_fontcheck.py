from pptx import Presentation
from pptx.oxml.ns import qn
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v1.pptx"
prs=Presentation(P)
def walk(shapes):
    for sh in shapes:
        try: st=sh.shape_type
        except Exception: st=None
        if st==6 and hasattr(sh,"shapes"):
            yield from walk(sh.shapes); continue
        yield sh
lines=[]
for idx in (2,0,21):
    sl=prs.slides[idx]
    lines.append(f"===== 第{idx+1}页")
    for sh in walk(sl.shapes):
        if not getattr(sh,"has_text_frame",False): continue
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if not r.text.strip(): continue
                rPr=r._r.find(qn('a:rPr'))
                ea = rPr.find(qn('a:ea')) if rPr is not None else None
                cs = rPr.find(qn('a:cs')) if rPr is not None else None
                lines.append(f"  {sh.name!r} txt={r.text[:22]!r} sz={r.font.size.pt if r.font.size else None} latin={r.font.name} ea={ea.get('typeface') if ea is not None else None} cs={cs.get('typeface') if cs is not None else None}")
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_fonts_on_slides.txt","w",encoding="utf-8").write("\n".join(lines))
print("ok", len(lines))
