# -*- coding: utf-8 -*-
from PIL import Image
import os
B=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\images"
OUT=os.path.join(B,"processed"); os.makedirs(OUT, exist_ok=True)
jobs=[
 # 大会堂外景：压缩底部空广场，让国徽与柱廊占满
 ("08_dahuitang.jpg","08_card.jpg",0.690,(560,95,1360,1180)),
 # 全国人大会议会场：避开被切断的会标，取「国徽+红幕+代表席」
 ("14_huichang.jpg","14_panel.jpg",0.759,(590,330,1330,1268)),
]
for src,dst,asp,box in jobs:
    im=Image.open(os.path.join(B,src)).convert("RGB")
    x0,y0,x1,y1=box; x1=min(x1,im.width); y1=min(y1,im.height)
    w,h=x1-x0,y1-y0
    tw=int(h*asp)
    if tw<=w:
        cx=(x0+x1)//2; x0=cx-tw//2; x1=x0+tw
    else:
        th=int(w/asp); cy=(y0+y1)//2; y0=cy-th//2; y1=y0+th
    c=im.crop((x0,y0,x1,y1)); c.save(os.path.join(OUT,dst), quality=92)
    print(f"{dst}: {c.width}x{c.height} aspect={c.width/c.height:.3f}")
