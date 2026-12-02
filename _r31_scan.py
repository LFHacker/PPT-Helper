from PIL import Image
import numpy as np
base=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\renders\v1"
im=Image.open(base+r"\p14.png").convert("RGB"); a=np.asarray(im)
# 沿 y=600 扫描红色像素，找竖线位置
row=a[600]
red=[(x) for x in range(1600) if row[x][0]>140 and row[x][1]<80 and row[x][2]<80]
# 聚类连续段
seg=[]; 
for x in red:
    if seg and x-seg[-1][-1]<=2: seg[-1].append(x)
    else: seg.append([x])
print("y=600 红色竖线 x(px):", [(s[0],s[-1]) for s in seg])
col=a[:,1460]
red2=[(y) for y in range(900) if col[y][0]>140 and col[y][1]<80 and col[y][2]<80]
seg2=[]
for y in red2:
    if seg2 and y-seg2[-1][-1]<=2: seg2[-1].append(y)
    else: seg2.append([y])
print("x=1460 红色横线 y(px):", [(s[0],s[-1]) for s in seg2])
