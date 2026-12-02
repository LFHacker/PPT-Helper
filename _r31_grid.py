from PIL import Image, ImageDraw
base=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_tpl_renders"
def grid(png,out,step=120):
    im=Image.open(png).convert("RGB")
    d=ImageDraw.Draw(im)
    for x in range(0,1601,step):
        d.line([(x,0),(x,900)],fill=(0,150,255),width=1)
        d.text((x+3,3), str(x//120), fill=(0,90,200))
    for y in range(0,901,step):
        d.line([(0,y),(1600,y)],fill=(0,150,255),width=1)
        d.text((3,y+1), str(y//120), fill=(0,90,200))
    im.save(out)
for n in (5,9,14):
    grid(base+f"\\p{n:02d}.png", base+f"\\grid_p{n:02d}.png")
print("ok")
