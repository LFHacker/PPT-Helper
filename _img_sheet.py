from PIL import Image, ImageDraw
import glob,os
fs=sorted(glob.glob(r"work26-baiyi-qilian/images/*.jpg"))
fs=[f for f in fs if "_final" not in f]
tw,th=420,280
cols=4; rows=(len(fs)+cols-1)//cols
sheet=Image.new("RGB",(cols*tw,rows*th),"white")
d=ImageDraw.Draw(sheet)
for i,f in enumerate(fs):
    im=Image.open(f).convert("RGB")
    im.thumbnail((tw-6,th-26))
    x=(i%cols)*tw; y=(i//cols)*th
    sheet.paste(im,(x+3,y+22))
    d.text((x+5,y+4),f"{i+1}. {os.path.basename(f)}  {Image.open(f).size}",fill="black")
sheet.save(r"work28-gaojincheng-shiliu\_img_sheet.jpg",quality=88)
print(sheet.size,len(fs))
