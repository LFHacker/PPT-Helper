from pptx import Presentation
from pptx.util import Emu
for tag,P in (("v5",r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v5.pptx"),
              ("v6",r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v6.pptx")):
    prs=Presentation(P); sl=prs.slides[8]
    print(f"==== {tag} 第9页 顶层形状 {len(sl.shapes)}")
    for sh in list(sl.shapes)[:14]:
        try: L=Emu(sh.left).inches; T=Emu(sh.top).inches; W=Emu(sh.width).inches; H=Emu(sh.height).inches
        except Exception: L=T=W=H=None
        txt = sh.text_frame.text[:14] if getattr(sh,"has_text_frame",False) else ""
        print(f"  {sh.name[:22]!r:24s} L={L} T={T} W={W} H={H} {txt!r}")
