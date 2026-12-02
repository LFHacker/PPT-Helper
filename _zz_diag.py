# -*- coding: utf-8 -*-
"""Diagnose a pptx package: zip, content types, slide XML, shape-id duplicates."""
import sys, io, re, zipfile
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from lxml import etree

P = sys.argv[1] if len(sys.argv) > 1 else \
    r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\out\白衣秉丹心_祁连石榴红.pptx"

z = zipfile.ZipFile(P)
print("zip bad:", z.testzip())
names = z.namelist()
print("entries:", len(names))
ct = z.read("[Content_Types].xml").decode("utf-8")
ov = re.findall(r'PartName="([^"]+)"', ct)
slides = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
print("slide parts:", len(slides))
miss = [s for s in slides if "/" + s not in ov]
print("slides missing override:", miss[:5])
extra = [o for o in ov if o.startswith("/ppt/slides/") and o.lstrip("/") not in names]
print("overrides without part:", len(extra), extra[:6])

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
PNS = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
for s in sorted(slides, key=lambda n: int(re.findall(r"\d+", n)[-1])):
    try:
        root = etree.fromstring(z.read(s))
    except Exception as e:
        print("XML ERR", s, e)
        continue
    ids = [c.get("id") for c in root.iter(PNS + "cNvPr")]
    dup = [i for i in set(ids) if ids.count(i) > 1]
    if dup:
        print(s, "DUPLICATE cNvPr id:", dup)
    # runs without a:t
    for r in root.iter(A + "r"):
        t = r.find(A + "t")
        if t is None:
            print(s, "run without a:t", etree.tostring(r, encoding="unicode")[:120])
            break
    # empty paragraphs
    for p in root.iter(A + "p"):
        if len(p) == 0:
            print(s, "EMPTY a:p at", p.getparent().getparent().get("name", "?"))
            break
print("done")
