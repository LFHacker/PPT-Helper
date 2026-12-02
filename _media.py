import sys,io,os,zipfile
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
P=r"C:\Users\Administrator\Desktop\PPT\《一叶皮筏渡黄河，一桨薪火照青年》ppt(1).pptx"
from PIL import Image
z=zipfile.ZipFile(P)
for n in sorted(z.namelist()):
    if n.startswith("ppt/media/"):
        info=z.getinfo(n)
        try:
            im=Image.open(io.BytesIO(z.read(n)))
            print(f"{n:32s} {info.file_size/1024:8.0f}KB  {im.size[0]}x{im.size[1]} {im.format}")
        except Exception as e:
            print(n, info.file_size, e)
print("slides:", [n for n in z.namelist() if n.startswith("ppt/slides/slide")])
