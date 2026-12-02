# -*- coding: utf-8 -*-
"""zip 级复制页 + 丢弃 docProps/app.xml（页数统计对不上会让 PowerPoint 拒开）。"""
import zipfile, re, os
SRC = r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
DST = r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template23.pptx"
COPIES = [5, 6, 8, 16]
NEW_START = 20

zin = zipfile.ZipFile(SRC); data = {n: zin.read(n) for n in zin.namelist()}; zin.close()

pres = data["ppt/presentation.xml"].decode("utf-8")
rels = data["ppt/_rels/presentation.xml.rels"].decode("utf-8")
ct   = data["[Content_Types].xml"].decode("utf-8")

next_rid = max(int(x) for x in re.findall(r'Id="rId(\d+)"', rels)) + 1
next_sid = max(int(x) for x in re.findall(r'<p:sldId id="(\d+)"', pres)) + 1

add_sld = add_rel = add_ct = ""
for i, srcno in enumerate(COPIES):
    newno = NEW_START + i
    data[f"ppt/slides/slide{newno}.xml"] = data[f"ppt/slides/slide{srcno}.xml"]
    data[f"ppt/slides/_rels/slide{newno}.xml.rels"] = data[f"ppt/slides/_rels/slide{srcno}.xml.rels"]
    rid, sid = f"rId{next_rid+i}", next_sid+i
    add_sld += f'<p:sldId id="{sid}" r:id="{rid}"/>'
    add_rel += (f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
                f'officeDocument/2006/relationships/slide" Target="slides/slide{newno}.xml"/>')
    add_ct  += (f'<Override PartName="/ppt/slides/slide{newno}.xml" ContentType='
                f'"application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')

pres = pres.replace("</p:sldIdLst>", add_sld + "</p:sldIdLst>", 1)
rels = rels.replace("</Relationships>", add_rel + "</Relationships>", 1)
ct   = ct.replace("</Types>", add_ct + "</Types>", 1)

# 丢掉 docProps/app.xml（它的 <Slides>19</Slides> 与实际页数不符）
data.pop("docProps/app.xml", None)
ct = re.sub(r'<Override[^>]*docProps/app\.xml[^>]*/>', '', ct)
dot = data["_rels/.rels"].decode("utf-8")
dot = re.sub(r'<Relationship[^>]*app\.xml[^>]*/>', '', dot)
data["_rels/.rels"] = dot.encode("utf-8")

data["ppt/presentation.xml"] = pres.encode("utf-8")
data["ppt/_rels/presentation.xml.rels"] = rels.encode("utf-8")
data["[Content_Types].xml"] = ct.encode("utf-8")

order = ["[Content_Types].xml"] + sorted(k for k in data if k != "[Content_Types].xml")
if os.path.exists(DST): os.remove(DST)
with zipfile.ZipFile(DST, "w", zipfile.ZIP_DEFLATED) as zout:
    for n in order: zout.writestr(n, data[n])
print("written", os.path.getsize(DST))

from pptx import Presentation
print("页数", len(Presentation(DST).slides))
