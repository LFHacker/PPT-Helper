from pptx import Presentation
from pptx.oxml.ns import qn
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v5.pptx"
prs=Presentation(P)
def walk(shapes):
    for sh in shapes:
        try: st=sh.shape_type
        except Exception: st=None
        if st==6 and hasattr(sh,"shapes"):
            yield from walk(sh.shapes); continue
        yield sh
lines=[]
for idx in (1,2,21):
    lines.append(f"===== 第{idx+1}页")
    for sh in walk(prs.slides[idx].shapes):
        if not getattr(sh,"has_text_frame",False): continue
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if not r.text.strip(): continue
                rPr=r._r.find(qn('a:rPr'))
                ea=rPr.find(qn('a:ea')) if rPr is not None else None
                lines.append(f"  {sh.name!r:16s} sz={r.font.size.pt if r.font.size else 'INHERIT'} font={ea.get('typeface') if ea is not None else None} txt={r.text[:18]!r}")
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_f2.txt","w",encoding="utf-8").write("\n".join(lines))
print("ok")
