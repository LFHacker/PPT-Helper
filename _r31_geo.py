from pptx import Presentation
from pptx.util import Emu
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
prs=Presentation(p)
lines=[]
def inch(v):
    try: return round(Emu(v).inches,2)
    except: return None
for i,sl in enumerate(prs.slides,1):
    lines.append(f"===== P{i}  shapes={len(sl.shapes)}")
    for sh in sl.shapes:
        t=""
        try:
            if sh.has_text_frame and sh.text_frame.text.strip():
                t=sh.text_frame.text.replace("\n"," ⏎ ")[:55]
        except: pass
        lines.append(f"  {sh.shape_type} name={sh.name!r} L={inch(sh.left)} T={inch(sh.top)} W={inch(sh.width)} H={inch(sh.height)} txt={t!r}")
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_geo.txt","w",encoding="utf-8").write("\n".join(lines))
print("ok", prs.slide_width.inches, prs.slide_height.inches)
