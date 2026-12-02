# -*- coding: utf-8 -*-
"""解析组合嵌套后的绝对坐标（含 chOff/chExt 变换），输出每个文字形状的真实位置。"""
import sys
from pptx import Presentation
from pptx.util import Emu

def bbox(sh):
    try: return (sh.left or 0, sh.top or 0, sh.width or 0, sh.height or 0)
    except Exception: return (0,0,0,0)

def walk(shapes, T, out):
    for sh in shapes:
        l,t,w,h = bbox(sh)
        l,t,w,h = T(l,t,w,h)
        try: st = sh.shape_type
        except Exception: st = None
        if st == 6 and hasattr(sh, "shapes"):
            # 组内坐标 -> 组外
            grp=l,t,w,h
            xfrm = sh._element.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm')
            ch_off = ch_ext = None
            if xfrm is not None:
                co = xfrm.find('{http://schemas.openxmlformats.org/drawingml/2006/main}chOff')
                ce = xfrm.find('{http://schemas.openxmlformats.org/drawingml/2006/main}chExt')
                if co is not None and ce is not None:
                    ch_off = (int(co.get('x')), int(co.get('y')))
                    ch_ext = (int(ce.get('cx')), int(ce.get('cy')))
            def sub_child(cl,ct,cw,chh):
                if ch_off and ch_ext and ch_ext[0] and ch_ext[1]:
                    sx = w / ch_ext[0]; sy = h / ch_ext[1]
                    return (l + (cl-ch_off[0])*sx, t + (ct-ch_off[1])*sy, cw*sx, chh*sy)
                return (l+cl, t+ct, cw, chh)
            walk(sh.shapes, sub_child, out)
            continue
        out.append((sh.name, (l,t,w,h), getattr(sh,"has_text_frame",False) and sh.text_frame.text.strip()[:30] or ""))

prs=Presentation(sys.argv[1])
target=[int(x) for x in sys.argv[2].split(",")]
lines=[]
for i,sl in enumerate(prs.slides,1):
    if i not in target: continue
    out=[]
    walk(sl.shapes, lambda l,t,w,h:(l,t,w,h), out)
    lines.append(f"===== P{i}")
    for name,(l,t,w,h),txt in out:
        if not txt: continue
        lines.append(f"  {name!r:38s} L={Emu(l).inches:5.2f} T={Emu(t).inches:5.2f} W={Emu(w).inches:5.2f} H={Emu(h).inches:5.2f}  {txt!r}")
open(sys.argv[3],"w",encoding="utf-8").write("\n".join(lines))
print("ok", len(lines))
