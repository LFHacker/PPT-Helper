from pptx import Presentation
from pptx.util import Emu
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
prs=Presentation(p)
def I(v):
    try: return round(Emu(v).inches,2)
    except: return None
lines=[]
def dump(shapes, ind=0, pno=None):
    for sh in shapes:
        try: st=sh.shape_type
        except Exception: st=None
        t=""
        if getattr(sh,"has_text_frame",False) and sh.text_frame.text.strip():
            t=" | "+sh.text_frame.text.replace("\n","⏎")[:40]
        lines.append("  "*ind + f"[{st}] {sh.name} L={I(sh.left)} T={I(sh.top)} W={I(sh.width)} H={I(sh.height)}{t}")
        if st==6:
            dump(sh.shapes, ind+1, pno)
for i,sl in enumerate(prs.slides,1):
    if i in (5,9,14):
        lines.append(f"===== P{i}")
        dump(sl.shapes)
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_tree.txt","w",encoding="utf-8").write("\n".join(lines))
print("ok")
