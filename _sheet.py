import os,glob,sys
from PIL import Image, ImageDraw
d=os.path.join("work13","高金城_白衣秉丹心","images_raw",sys.argv[1])
files=sorted(glob.glob(os.path.join(d,"*.jpg"))+glob.glob(os.path.join(d,"*.png")))
if not files: print("none"); sys.exit()
W,H=320,220; cols=4
rows=(len(files)+cols-1)//cols
sh=Image.new("RGB",(cols*W, rows*(H+18)),"white"); dr=ImageDraw.Draw(sh)
for k,f in enumerate(files):
    try:
        im=Image.open(f).convert("RGB"); im.thumbnail((W-4,H-4))
    except Exception:
        continue
    c,r=k%cols,k//cols; x,y=c*W,r*(H+18)
    sh.paste(im,(x+(W-im.width)//2,y+(H-im.height)//2))
    dr.rectangle([x,y,x+W-1,y+H-1],outline=(180,0,0),width=1)
    dr.text((x+4,y+H+3), "%02d  %s"%(k+1, os.path.basename(f)[:34]), fill=(0,0,0))
p=os.path.join(d,"_sheet.jpg"); sh.save(p,quality=88); print(p, sh.size)
