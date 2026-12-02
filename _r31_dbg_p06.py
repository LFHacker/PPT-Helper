from PIL import Image
import numpy as np
A=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\renders\v5\p06.png"
B=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\renders\v7\p06.png"
a=np.asarray(Image.open(A).convert("RGB"),dtype=np.int16)
b=np.asarray(Image.open(B).convert("RGB"),dtype=np.int16)
d=np.abs(a-b).max(axis=2)
ys,xs=np.where(d>12)
print("差异像素", len(xs), f"{len(xs)/(1600*900)*100:.2f}%")
if len(xs): print("bbox px", xs.min(), ys.min(), xs.max(), ys.max())
# 保存并排对比
im=Image.new("RGB",(1600,900))
im.paste(Image.open(A),(0,0)); im.save(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_cmp_v5_p06.png")
Image.open(B).save(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_cmp_v7_p06.png")
