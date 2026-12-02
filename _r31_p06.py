from pptx import Presentation
from pptx.oxml.ns import qn
for tag,P in (("v5",r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v5.pptx"),
              ("v7",r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v7.pptx")):
    prs=Presentation(P); sl=prs.slides[5]
    print("=====",tag)
    def walk(shapes):
        for sh in shapes:
            try: st=sh.shape_type
            except Exception: st=None
            if st==6 and hasattr(sh,"shapes"):
                yield from walk(sh.shapes); continue
            yield sh
    for sh in walk(sl.shapes):
        if not getattr(sh,"has_text_frame",False): continue
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if not r.text.strip(): continue
                rPr=r._r.find(qn('a:rPr'))
                ea=rPr.find(qn('a:ea')) if rPr is not None else None
                print(f"  {sh.name!r:14s} sz={r.font.size.pt if r.font.size else 'INHERIT'} latin={r.font.name} ea={ea.get('typeface') if ea is not None else None} {r.text[:14]!r}")
