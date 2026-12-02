from pptx import Presentation
from pptx.oxml.ns import qn
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v5.pptx"
prs=Presentation(P); sl=prs.slides[8]
def xfrm_of(el):
    for t in ('p:spPr','p:grpSpPr'):
        h=el.find(qn(t))
        if h is not None:
            x=h.find(qn('a:xfrm'))
            if x is not None: return x
    return el.find(qn('p:xfrm'))
def gs(v): return int(v) if v is not None else None
def dump(el, d=0):
    for c in el:
        if c.tag==qn('p:grpSp'):
            x=xfrm_of(c)
            nv=c.find(qn('p:nvGrpSpPr'))
            nm = nv.find(qn('p:cNvPr')).get('name') if nv is not None else "?"
            if x is None:
                print("  "*d, "组", nm, "no xfrm"); continue
            off,ext=x.find(qn('a:off')),x.find(qn('a:ext'))
            cho,che=x.find(qn('a:chOff')),x.find(qn('a:chExt'))
            print("  "*d, f"组 {nm!r} off=({gs(off.get('x'))},{gs(off.get('y'))}) ext=({gs(ext.get('cx'))},{gs(ext.get('cy'))}) chOff=({gs(cho.get('x'))},{gs(cho.get('y'))}) chExt=({gs(che.get('cx'))},{gs(che.get('cy'))}) rot={x.get('rot')}")
            dump(c, d+1)
dump(sl.shapes._spTree)
