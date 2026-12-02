from PIL import Image
import numpy as np
base=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\renders\v1"
def bbox(png,x0,x1,y0,y1,label,thr=700):
    a=np.asarray(Image.open(png).convert("RGB"))[y0:y1,x0:x1]
    nw=(a.sum(axis=2)<thr)
    ys,xs=np.where(nw)
    if len(xs)==0: print(label,"EMPTY"); return None
    b=(xs.min()+x0,ys.min()+y0,xs.max()+x0,ys.max()+y0)
    print(f"{label}: L={b[0]/120:.3f} T={b[1]/120:.3f} W={(b[2]-b[0])/120:.3f} H={(b[3]-b[1])/120:.3f} aspect={(b[2]-b[0])/(b[3]-b[1]):.3f} px={b}")
    return b
bbox(base+r"\p08.png",80,520,230,800,"P8 card")
bbox(base+r"\p14.png",1040,1500,370,790,"P14 panel")
