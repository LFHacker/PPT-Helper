from PIL import Image
import numpy as np
base=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_tpl_renders"
def bbox(png, x0,x1,y0,y1, label):
    a=np.asarray(Image.open(png).convert("RGB"))[y0:y1, x0:x1]
    nw=(a.sum(axis=2) < 700)
    ys,xs=np.where(nw)
    if len(xs)==0: print(label,"EMPTY"); return
    bx0,bx1,by0,by1 = xs.min()+x0, xs.max()+x0, ys.min()+y0, ys.max()+y0
    print(f"{label}: L={bx0/120:.3f} T={by0/120:.3f} W={(bx1-bx0)/120:.3f} H={(by1-by0)/120:.3f}  (px {bx0},{by0},{bx1},{by1})")
bbox(base+r"\p05.png", 90, 520, 230, 790, "P5 card")
bbox(base+r"\p14.png", 1060, 1500, 380, 790, "P14 panel")
