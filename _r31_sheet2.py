from PIL import Image, ImageDraw
import glob, os
D=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\renders\final"
files=sorted(glob.glob(os.path.join(D,"p*.png")))
cols, rows = 4, 6
tw, th = 400, 225
pad, top = 10, 26
W=cols*tw+pad*(cols+1); H=rows*(th+top)+pad*(rows+1)
sheet=Image.new("RGB",(W,H),(245,245,248)); d=ImageDraw.Draw(sheet)
for i,f in enumerate(files):
    r,c=divmod(i,cols); x=pad+c*(tw+pad); y=pad+r*(th+top+pad)
    sheet.paste(Image.open(f).convert("RGB").resize((tw,th), Image.LANCZOS),(x,y+top))
    d.rectangle([x-1,y+top-1,x+tw,y+top+th], outline=(200,200,205))
    d.text((x+2,y+6), os.path.basename(f).replace(".png",""), fill=(30,30,40))
out=os.path.join(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out","总览图.jpg")
sheet.save(out, quality=90); print(out, sheet.size)
