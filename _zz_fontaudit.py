# -*- coding: utf-8 -*-
"""Audit fonts/media in the finished deck."""
import sys, io, os, re, zipfile
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tools"))
from pptx import Presentation
import zz_api as A

P = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\out\白衣秉丹心_祁连石榴红.pptx"
prs = Presentation(P)
print("slides:", len(prs.slides))

fonts = {}
nosize = []
for i, s in enumerate(prs.slides, 1):
    for sh, rect in A.sh_iter(s.shapes):
        if not sh.has_text_frame:
            continue
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if not r.text.strip():
                    continue
                sz = r.font.size.pt if r.font.size else None
                nm = r.font.name
                key = (nm, sz)
                fonts[key] = fonts.get(key, 0) + 1
                if sz is None:
                    nosize.append((i, sh.name, r.text[:18]))

print("\n-- fonts used (name, size) -> run count --")
for (nm, sz), n in sorted(fonts.items(), key=lambda kv: -kv[1]):
    print(f"  {str(nm):24s} {str(sz):6s} {n}")

print("\nruns without explicit size:", len(nosize))
for row in nosize[:20]:
    print("   ", row)

z = zipfile.ZipFile(P)
media = [n for n in z.namelist() if n.startswith("ppt/media/")]
fonts_parts = [n for n in z.namelist() if n.startswith("ppt/fonts/")]
print("\nmedia files:", len(media), " fonts:", len(fonts_parts))
print("size:", round(os.path.getsize(P) / 1048576, 1), "MB")
