# -*- coding: utf-8 -*-
from PIL import Image
import os
B=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\images"
OUT=os.path.join(B,"processed"); os.makedirs(OUT, exist_ok=True)
jobs=[
 ("08_dahuitang.jpg","08_card.jpg",0.690,(546,120,1374,1320)),   # 大会堂外景：国徽+柱廊
 ("12_dalitang.jpg","12_card.jpg",0.690,(463,0,1457,1440)),      # 万人大礼堂：星空顶+满场
 ("14_huichang.jpg","14_panel.jpg",0.759,(474,0,1445,1280)),     # 全国人大会议会场
]
for src,dst,asp,box in jobs:
    im=Image.open(os.path.join(B,src)).convert("RGB")
    x0,y0,x1,y1=box
    x1=min(x1,im.width); y1=min(y1,im.height)
    w,h=x1-x0,y1-y0
    tgt_w=int(h*asp)
    if tgt_w<=w:
        cx=(x0+x1)//2; x0=cx-tgt_w//2; x1=x0+tgt_w
    else:
        tgt_h=int(w/asp); cy=(y0+y1)//2; y0=cy-tgt_h//2; y1=y0+tgt_h
    c=im.crop((x0,y0,x1,y1))
    c.save(os.path.join(OUT,dst), quality=92)
    print(f"{dst}: {c.width}x{c.height} aspect={c.width/c.height:.3f} (target {asp})")
