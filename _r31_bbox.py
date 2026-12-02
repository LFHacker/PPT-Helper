from PIL import Image
import numpy as np
base=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_tpl_renders"
def bbox(png, x0,x1,y0,y1, label):
    im=Image.open(png).convert("RGB"); a=np.asarray(im)
    sub=a[y0:y1, x0:x1]
    # non-white pixels
    nw = (sub.sum(axis=2) < 720)
    ys,xs = np.where(nw)
    if len(xs)==0:
        print(label,"empty"); return
    bx0,bx1 = xs.min()+x0, xs.max()+x0
    by0,by1 = ys.min()+y0, ys.max()+y0
    print(f"{label}: px x[{bx0},{bx1}] y[{by0},{by1}]  ->  in  L={bx0/120:.2f} T={by0/120:.2f} W={(bx1-bx0)/120:.2f} H={(by1-by0)/120:.2f}")
# P5 left illustration region: x 60..600, y 150..760
bbox(base+r"\p05.png", 60, 620, 140, 770, "P5 left illu")
# P14 right illustration: x 1050..1250, y 300..800
bbox(base+r"\p14.png", 1040, 1280, 330, 800, "P14 right illu")
# P9 lower-left card: x 100..470, y 300..770
bbox(base+r"\p09.png", 90, 500, 300, 780, "P9 lowerleft card")
