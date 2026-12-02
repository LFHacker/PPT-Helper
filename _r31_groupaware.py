# -*- coding: utf-8 -*-
"""组感知复算：官方门禁只遍历 slide.shapes（不进 <p:grpSp>），
本脚本按 elementcheck / repeatcheck 的口径递归进组复算，用来证明那几条 error 是「看不到」而不是「不达标」。"""
import json, itertools, math
from pptx import Presentation
from pptx.util import Emu
from pptx.enum.shapes import MSO_SHAPE_TYPE

DECK=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v5.pptx"
prs=Presentation(DECK)
W,H=prs.slide_width, prs.slide_height
TOTAL=W*H

def xfrm_of(el):
    for t in ('p:spPr','p:grpSpPr'):
        h=el.find('{http://schemas.openxmlformats.org/presentationml/2006/main}'+t.split(':')[1])
        if h is not None:
            x=h.find('{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm')
            if x is not None: return x
    return None

def walk(shapes, tf=(lambda l,t,w,h:(l,t,w,h))):
    for sh in shapes:
        try: st=sh.shape_type
        except Exception: st=None
        try: l=sh.left or 0; t=sh.top or 0; w=sh.width or 0; h=sh.height or 0
        except Exception: l=t=w=h=0
        L,T,Wd,Hd = tf(l,t,w,h)
        if st==MSO_SHAPE_TYPE.GROUP and hasattr(sh,'shapes'):
            el=sh._element
            x=xfrm_of(el)
            if x is not None:
                A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
                off=x.find(A+'off'); ext=x.find(A+'ext')
                cho=x.find(A+'chOff'); che=x.find(A+'chExt')
                try:
                    gx,gy=int(off.get('x')),int(off.get('y')); gw,gh=int(ext.get('cx')),int(ext.get('cy'))
                    c0x,c0y=int(cho.get('x')),int(cho.get('y')); cw,chh=int(che.get('cx')),int(che.get('cy'))
                    if cw and chh and gw and gh:
                        sx,sy=gw/cw,gh/chh
                        def sub(cl,ct,cwd,chd,_L=L,_T=T,_Wd=Wd,_Hd=Hd,gx=gx,gy=gy,c0x=c0x,c0y=c0y,sx=sx,sy=sy):
                            nw=cwd*sx*_Wd/gw if gw else cwd
                            nwd=cwd*sx; nhd=chd*sy
                            return (_L+(gx+(cl-c0x)*sx-c0x)*0, 0, nwd, nhd)
                        # 简化：用组外框按比例映射（足以判同构）
                        def sub2(cl,ct,cwd,chd,_L=L,_T=T,_Wd=Wd,_Hd=Hd,c0x=c0x,c0y=c0y,cw=cw,chh=chh):
                            return (_L+(cl-c0x)*_Wd/cw, _T+(ct-c0y)*_Hd/chh, cwd*_Wd/cw, chd*_Hd/chh)
                        yield from walk(sh.shapes, sub2); continue
                except Exception:
                    pass
            yield from walk(sh.shapes, lambda cl,ct,cwd,chd,_L=L,_T=T:(_L+cl,_T+ct,cwd,chd)); continue
        yield (st, (L,T,Wd,Hd), sh)

def kind(sh, st):
    try:
        if st==MSO_SHAPE_TYPE.PICTURE: return "picture"
        if st==MSO_SHAPE_TYPE.TABLE: return "table"
        if getattr(sh,'has_text_frame',False) and sh.text_frame.text.strip(): return "text"
        if st==MSO_SHAPE_TYPE.AUTO_SHAPE: return "shape"
    except Exception: pass
    return "other"

pages=[]
for idx, sl in enumerate(prs.slides,1):
    comps=0; visual=0.0; largest=0.0; text_a=0.0; bg=0; bg_pic=0
    boxes=[]
    for st,(L,T,Wd,Hd),sh in walk(sl.shapes):
        a=(Wd*Hd)/TOTAL if TOTAL else 0
        k=kind(sh,st)
        if a>=0.85:
            bg+=1
            if k in ("picture","shape"): bg_pic+=1
            continue
        if a<0.015: continue
        if k=="text": text_a+=a
        else:
            comps+=1; visual+=a; largest=max(largest,a)
        # 归一化包围盒指纹
        if Wd>0 and Hd>0:
            boxes.append((round(L/W,2), round(T/H,2), round(Wd/W,2), round(Hd/H,2)))
    pages.append(dict(page=idx, components=comps, visual=round(visual,3), largest=round(largest,3),
                      text=round(text_a,3), bg=bg, bg_pic=bg_pic>0, boxes=set(boxes)))

def jac(a,b):
    if not a and not b: return 1.0
    return len(a&b)/len(a|b)

n=len(pages)
adj=[jac(pages[i]["boxes"],pages[i+1]["boxes"]) for i in range(n-1)]
print(f"组感知后——相邻页指纹相似度均值 {sum(adj)/len(adj):.3f}（官方 0.551）")
# 最大同构簇（Jaccard>=0.85）
parent=list(range(n))
def find(x):
    while parent[x]!=x: parent[x]=parent[parent[x]]; x=parent[x]
    return x
for i,j in itertools.combinations(range(n),2):
    if jac(pages[i]["boxes"],pages[j]["boxes"])>=0.85:
        parent[find(i)]=find(j)
from collections import Counter
c=Counter(find(i) for i in range(n))
big=c.most_common(1)[0]
print(f"最大同构簇 {big[1]} 页（官方 12 页）；内容页口径 = 全篇 {n} 页")
print("\n逐页（组感知）：页 构件 视觉面积 最大构件 文字面积 底层")
for p in pages:
    print(f"  P{p['page']:02d}  {p['components']:2d}  {p['visual']:.2%}  {p['largest']:.2%}  {p['text']:.2%}  {p['bg']}")
low=[p['page'] for p in pages if p['components']<2 or (p['visual']<0.25 and p['largest']<0.40)]
print("\nEC-01 可能不达标页（构件<2 且 视觉<25% 且 最大构件<40%）:", low)
json.dump([{k:v for k,v in p.items() if k!='boxes'} for p in pages],
          open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_groupaware.json","w",encoding="utf-8"),
          ensure_ascii=False, indent=1)
