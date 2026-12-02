import os,sys
src=r"C:\Users\Administrator\Desktop\PPT\《一叶皮筏渡黄河，一桨薪火照青年》ppt(1).pptx"
out=r"D:\0.computer\1.Python\ppt-helper\work28-gaojincheng-shiliu\_tpl_render"
os.makedirs(out,exist_ok=True)
import win32com.client as w
app=w.Dispatch("PowerPoint.Application")
pres=app.Presentations.Open(src, WithWindow=False)
for i,sl in enumerate(pres.Slides,1):
    sl.Export(os.path.join(out,f"tpl{i:02d}.png"),"PNG",1280,720)
pres.Close()
print("done", len(os.listdir(out)))
