# -*- coding: utf-8 -*-
"""把模板页里的 <p:grpSp> 递归展开成顶层形状：把组的 off/ext 与 chOff/chExt 变换写进每个子形状。
带 rot / flip 的组一律跳过（无法安全烘焙）。"""
import copy, os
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
    """递归展开 el 的后代组；返回 True 表示处理过。"""
    tag_grp = qn('p:grpSp')
    # 先深层
    for child in list(el):
        if child.tag == tag_grp:
            flatten(child, stats)
    # 再处理 el 的直接 grpSp 子节点
    for child in list(el):
        if child.tag != tag_grp: continue
        x = xfrm_of(child)
        if x is None: continue
        if x.get('rot') or x.get('flipH') or x.get('flipV'):
            stats['skip_rot'] += 1; continue
        off, ext = x.find(qn('a:off')), x.find(qn('a:ext'))
        cho, che = x.find(qn('a:chOff')), x.find(qn('a:chExt'))
        if None in (off, ext, cho, che):
            stats['skip_bad'] += 1; continue
        gx, gy = num(off.get('x')), num(off.get('y'))
        gw, gh = num(ext.get('cx')), num(ext.get('cy'))
        cx0, cy0 = num(cho.get('x')), num(cho.get('y'))
        cw, chh = num(che.get('cx')), num(che.get('cy'))
        if cw and chh and gw and gh:
            sx, sy = gw / cw, gh / chh
        else:
            sx = sy = 1.0
            gx = gy = 0.0
        for gchild in list(child):
            if gchild.tag in (qn('p:nvGrpSpPr'), qn('p:grpSpPr')):
                continue
            gx_f = xfrm_of(gchild)
            if gx_f is None:
                child.addnext(gchild); continue
            o, e = gx_f.find(qn('a:off')), gx_f.find(qn('a:ext'))
            if o is None or e is None:
                child.addnext(gchild); continue
            nx = gx + (num(o.get('x')) - cx0) * sx
            ny = gy + (num(o.get('y')) - cy0) * sy
            nw = num(e.get('cx')) * sx
            nh = num(e.get('cy')) * sy
            o.set('x', str(int(round(nx)))); o.set('y', str(int(round(ny))))
            e.set('cx', str(int(round(nw)))); e.set('cy', str(int(round(nh))))
            child.addnext(gchild)
        child.getparent().remove(child)
        stats['flattened'] += 1
    return True

prs = Presentation(SRC)
stats = {'flattened':0,'skip_rot':0,'skip_bad':0}
for slide in prs.slides:
    spTree = slide.shapes._spTree
    flatten(spTree, stats)
prs.save(DST)
print(stats)
print("saved", os.path.getsize(DST))

chk = Presentation(DST)
for i, sl in enumerate(chk.slides, 1):
    if i in (1,5,8,14,22):
        print(f"  P{i}: 顶层形状 {len(sl.shapes)}")
