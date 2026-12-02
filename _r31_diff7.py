from PIL import Image, ImageChops
import numpy as np, glob, os
A=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\renders\\v7"
B=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\renders\v6"
worst=[]
for f in sorted(glob.glob(os.path.join(A,"p*.png"))):
    n=os.path.basename(f); g=os.path.join(B,n)
    if not os.path.exists(g): print("missing",n); continue
    a=np.asarray(Image.open(f).convert("RGB"),dtype=np.int16)
    b=np.asarray(Image.open(g).convert("RGB"),dtype=np.int16)
    diff=np.abs(a-b).max(axis=2)
    bad=(diff>12).mean()*100
    worst.append((bad,n,float(diff.mean())))
worst.sort(reverse=True)
for bad,n,m in worst[:8]:
    print(f"  {n}: 差异像素 {bad:.3f}%  平均差 {m:.3f}")
print("全部 <=0.05% ?", all(w[0]<=0.05 for w in worst))

