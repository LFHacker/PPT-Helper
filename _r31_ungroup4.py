# -*- coding: utf-8 -*-
"""只展开「恒等变换」的包装组（off=0, ext=0 或 ext 与 chExt 同为 0）：
不换算任何坐标，只把包装层去掉，因此渲染必须逐像素不变。带真实缩放的组一律保留。"""
import os
from pptx import Presentation
from pptx.oxml.ns import qn

SRC=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v5.pptx"
DST=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v6.pptx"

def xfrm_of(el):
    for tag in ('p:spPr','p:grpSpPr'):
        h = el.find(qn(tag))
        if h is not None:
            x = h.find(qn('a:xfrm'))
            if x is not None: return x
    return el.find(qn('p:xfrm'))
def num(v): return int(v) if v is not None else 0

def flatten(el, st):
    for c in list(el):
        if c.tag == qn('p:grpSp'): flatten(c, st)
    for c in list(el):
        if c.tag != qn('p:grpSp'): continue
        x = xfrm_of(c)
        if x is None: st['skip']+=1; continue
        if x.get('rot') or x.get('flipH') or x.get('flipV'): st['skip']+=1; continue
        off, ext = x.find(qn('a:off')), x.find(qn('a:ext'))
        cho, che = x.find(qn('a:chOff')), x.find(qn('a:chExt'))
        if None in (off, ext, cho, che): st['skip']+=1; continue
        gx, gy = num(off.get('x')), num(off.get('y'))
        gw, gh = num(ext.get('cx')), num(ext.get('cy'))
        cw, chh = num(che.get('cx')), num(che.get('cy'))
        identity = (gx == 0 and gy == 0 and (gw == 0 or gw == cw) and (gh == 0 or gh == chh))
        if not identity:
            st['keep_scaled'] += 1; continue
        kids=[k for k in c if k.tag not in (qn('p:nvGrpSpPr'), qn('p:grpSpPr'))]
        for k in kids: c.addprevious(k)
        c.getparent().remove(c)
        st['flattened'] += 1

prs = Presentation(SRC); st={'flattened':0,'keep_scaled':0,'skip':0}
for s in prs.slides: flatten(s.shapes._spTree, st)
prs.save(DST)
print(st, os.path.getsize(DST))
for i,sl in enumerate(Presentation(DST).slides,1):
    if i in (1,5,9,11,14,22): print(f"  P{i} 顶层 {len(sl.shapes)}")
