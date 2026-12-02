# -*- coding: utf-8 -*-
"""展开 <p:grpSp>：把组的 off/ext+chOff/chExt 变换写进子形状，并保持原有 z 序。"""
import os
from pptx import Presentation
from pptx.oxml.ns import qn

SRC=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v5.pptx"
DST=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v6.pptx"

def xfrm_of(el):
    for tag in ('p:spPr','p:grpSpPr'):
        holder = el.find(qn(tag))
        if holder is not None:
            x = holder.find(qn('a:xfrm'))
            if x is not None: return x
    return el.find(qn('p:xfrm'))
def num(v): return int(v) if v is not None else 0

def flatten(el, stats):
    for child in list(el):
        if child.tag == qn('p:grpSp'):
            flatten(child, stats)
    for child in list(el):
        if child.tag != qn('p:grpSp'): continue
        x = xfrm_of(child)
        if x is None: stats['skip_bad']+=1; continue
        if x.get('rot') or x.get('flipH') or x.get('flipV'):
            stats['skip_rot']+=1; continue
        off, ext = x.find(qn('a:off')), x.find(qn('a:ext'))
        cho, che = x.find(qn('a:chOff')), x.find(qn('a:chExt'))
        if None in (off, ext, cho, che): stats['skip_bad']+=1; continue
        gx, gy = num(off.get('x')), num(off.get('y'))
        gw, gh = num(ext.get('cx')), num(ext.get('cy'))
        cx0, cy0 = num(cho.get('x')), num(cho.get('y'))
        cw, chh  = num(che.get('cx')), num(che.get('cy'))
        if cw and chh and gw and gh:
            sx, sy = gw/cw, gh/chh
        else:
            sx = sy = 1.0; gx = gy = 0.0
        kids=[k for k in child if k.tag not in (qn('p:nvGrpSpPr'), qn('p:grpSpPr'))]
        for k in kids:
            kx = xfrm_of(k)
            if kx is not None:
                o, e = kx.find(qn('a:off')), kx.find(qn('a:ext'))
                if o is not None and e is not None:
                    nx = gx + (num(o.get('x'))-cx0)*sx
                    ny = gy + (num(o.get('y'))-cy0)*sy
                    o.set('x', str(int(round(nx)))); o.set('y', str(int(round(ny))))
                    e.set('cx', str(int(round(num(e.get('cx'))*sx))))
                    e.set('cy', str(int(round(num(e.get('cy'))*sy))))
        for k in kids:                  # 正序 addprevious → 原始 z 序不变
            child.addprevious(k)
        child.getparent().remove(child)
        stats['flattened']+=1

prs = Presentation(SRC)
stats={'flattened':0,'skip_rot':0,'skip_bad':0}
for slide in prs.slides:
    flatten(slide.shapes._spTree, stats)
prs.save(DST)
print(stats, os.path.getsize(DST))

