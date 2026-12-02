from PIL import Image
import os
B=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\images"
im=Image.open(os.path.join(B,"14_huichang.jpg")).convert("RGB")
x0,y0,x1,y1=560,445,1360,1268
h=y1-y0; tw=int(h*0.758); cx=(x0+x1)//2; x0=cx-tw//2; x1=x0+tw
c=im.crop((x0,y0,x1,y1)); c.save(os.path.join(B,"processed","14_panel.jpg"), quality=92)
print(c.width, c.height, round(c.width/c.height,3))
