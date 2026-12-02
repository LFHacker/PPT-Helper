from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Emu
p=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
prs=Presentation(p)
def walk(shapes, depth=0):
    for sh in shapes:
        try: st=sh.shape_type
        except Exception: st=None
        if st==6:
            yield from walk(sh.shapes, depth+1)
        else:
            yield sh, depth
lines=[]
for i,sl in enumerate(prs.slides,1):
    lines.append(f"===== P{i}")
    for sh,d in walk(sl.shapes):
        if str(sh.shape_type).startswith("PICTURE"):
            rid=None
            for blip in sh._element.iter(qn('a:blip')):
                rid=blip.get(qn('r:embed'))
            rel = sl.part.rels.get(rid) if rid else None
            tgt = rel.target_ref.split('/')[-1] if rel else None
            lines.append(f"  PIC {sh.name!r} rId={rid} -> {tgt}  L={Emu(sh.left).inches:.2f} T={Emu(sh.top).inches:.2f} W={Emu(sh.width).inches:.2f} H={Emu(sh.height).inches:.2f}")
open(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_pics.txt","w",encoding="utf-8").write("\n".join(lines))
print("ok")
