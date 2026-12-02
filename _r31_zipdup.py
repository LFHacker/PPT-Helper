# -*- coding: utf-8 -*-
"""zip 级复制页：把模板页 5/6/8/16 各复制一份，成为 slide20..23。"""
import zipfile, re, shutil, os
SRC = r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
DST = r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template23.pptx"
COPIES = [5, 6, 8, 16]          # 源页号
NEW_START = 20                  # 新页起始编号

zin = zipfile.ZipFile(SRC)
data = {n: zin.read(n) for n in zin.namelist()}
zin.close()

pres = data["ppt/presentation.xml"].decode("utf-8")
rels = data["ppt/_rels/presentation.xml.rels"].decode("utf-8")
ct   = data["[Content_Types].xml"].decode("utf-8")

used_rids = set(int(x) for x in re.findall(r'Id="rId(\d+)"', rels))
next_rid = max(used_rids) + 1
used_ids = set(int(x) for x in re.findall(r'<p:sldId id="(\d+)"', pres))
next_sid = max(used_ids) + 1

add_sld, add_rel, add_ct = "", "", ""
for i, srcno in enumerate(COPIES):
    newno = NEW_START + i
    data[f"ppt/slides/slide{newno}.xml"] = data[f"ppt/slides/slide{srcno}.xml"]
    data[f"ppt/slides/_rels/slide{newno}.xml.rels"] = data[f"ppt/slides/_rels/slide{srcno}.xml.rels"]
    rid = f"rId{next_rid + i}"; sid = next_sid + i
    add_sld += f'<p:sldId id="{sid}" r:id="{rid}"/>'
    add_rel += (f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
                f'officeDocument/2006/relationships/slide" Target="slides/slide{newno}.xml"/>')
    add_ct  += (f'<Override PartName="/ppt/slides/slide{newno}.xml" ContentType='
                f'"application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')

# 1) sldIdLst 追加
assert "</p:sldIdLst>" in pres
pres = pres.replace("</p:sldIdLst>", add_sld + "</p:sldIdLst>", 1)
# 2) presentation rels 追加
assert "</Relationships>" in rels
rels = rels.replace("</Relationships>", add_rel + "</Relationships>", 1)
# 3) content types 追加
assert "</Types>" in ct
ct = ct.replace("</Types>", add_ct + "</Types>", 1)

data["ppt/presentation.xml"] = pres.encode("utf-8")
data["ppt/_rels/presentation.xml.rels"] = rels.encode("utf-8")
data["[Content_Types].xml"] = ct.encode("utf-8")

# 按键名排序写出（[Content_Types].xml 依旧按 OPC 习惯先写）
order = ["[Content_Types].xml"] + sorted(k for k in data if k != "[Content_Types].xml")
if os.path.exists(DST): os.remove(DST)
with zipfile.ZipFile(DST, "w", zipfile.ZIP_DEFLATED) as zout:
    for n in order:
        zout.writestr(n, data[n])
print("written", DST, os.path.getsize(DST))

from pptx import Presentation
p = Presentation(DST)
print("python-pptx 读到页数", len(p.slides))
for i, sl in enumerate(p.slides, 1):
    if i >= 20:
        nimg = sum(1 for r in sl.part.rels.values() if "image" in r.reltype)
        print(f"  P{i} shapes={len(sl.shapes)} imgs={nimg}")
