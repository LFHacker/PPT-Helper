# -*- coding: utf-8 -*-
"""23 页模板基底：复制模板页 5/6/8/16；共用部件（tags 等）一并复制并改指向。"""
import zipfile, re, os
SRC=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
DST=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template23.pptx"
COPIES=[5,6,8,16]; NEW_START=20
SHARED_OK=("media/","slideLayouts/","slideMasters/","notesSlides/")

zin=zipfile.ZipFile(SRC); data={n:zin.read(n) for n in zin.namelist()}; zin.close()
pres=data["ppt/presentation.xml"].decode("utf-8")
rels=data["ppt/_rels/presentation.xml.rels"].decode("utf-8")
ct=data["[Content_Types].xml"].decode("utf-8")
next_rid=max(int(x) for x in re.findall(r'Id="rId(\d+)"',rels))+1
next_sid=max(int(x) for x in re.findall(r'<p:sldId id="(\d+)"',pres))+1

a_sld=a_rel=a_ct=""
for i,src in enumerate(COPIES):
    nn=NEW_START+i
    data[f"ppt/slides/slide{nn}.xml"]=data[f"ppt/slides/slide{src}.xml"]
    r=data[f"ppt/slides/_rels/slide{src}.xml.rels"].decode("utf-8")
    # 对不能共用的部件（tags 等）做一份拷贝
    def fix(m):
        whole=m.group(0)
        tgt=re.search(r'Target="([^"]+)"',whole).group(1)
        if any(k in tgt for k in SHARED_OK):
            return whole
        base=tgt.rsplit("/",1)[-1]
        stem,ext=(base.rsplit(".",1)+[""])[:2]
        newbase=f"{stem}_s{nn}.{ext}"
        newtgt=tgt.rsplit("/",1)[0]+"/"+newbase
        oldpart="ppt/"+tgt.replace("../","")
        newpart="ppt/"+newtgt.replace("../","")
        data[newpart]=data[oldpart]
        data["[Content_Types]"]=data.get("[Content_Types]")
        return whole.replace(f'Target="{tgt}"', f'Target="{newtgt}"')
    r2=re.sub(r'<Relationship[^>]*/>', fix, r)
    data[f"ppt/slides/_rels/slide{nn}.xml.rels"]=r2.encode("utf-8")
    rid=f"rId{next_rid+i}"; sid=next_sid+i
    a_sld+=f'<p:sldId id="{sid}" r:id="{rid}"/>'
    a_rel+=(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{nn}.xml"/>')
# 为新出现的 tags 部件补 Content_Types Override（原有的都是显式 Override）
existing=set(re.findall(r'PartName="([^"]+)"',ct))
for n in list(data):
    if re.match(r'ppt/tags/tag_s?\d*_s\d+\.xml$', n) or ("/tags/" in n and "_s" in n.rsplit("/",1)[-1]):
        if "/"+n not in existing:
            a_ct+=(f'<Override PartName="/{n}" ContentType="application/vnd.openxmlformats-'
                   f'officedocument.presentationml.tags+xml"/>')
            existing.add("/"+n)
for i in range(len(COPIES)):
    a_ct+=(f'<Override PartName="/ppt/slides/slide{NEW_START+i}.xml" ContentType="application/vnd.'
           f'openxmlformats-officedocument.presentationml.slide+xml"/>')

pres=pres.replace("</p:sldIdLst>",a_sld+"</p:sldIdLst>",1)
rels=rels.replace("</Relationships>",a_rel+"</Relationships>",1)
ct=ct.replace("</Types>",a_ct+"</Types>",1)
data["ppt/presentation.xml"]=pres.encode(); data["ppt/_rels/presentation.xml.rels"]=rels.encode(); data["[Content_Types].xml"]=ct.encode()

order=["[Content_Types].xml"]+sorted(k for k in data if k!="[Content_Types].xml")
if os.path.exists(DST): os.remove(DST)
with zipfile.ZipFile(DST,"w",zipfile.ZIP_DEFLATED) as z:
    for n in order: z.writestr(n,data[n])
print("written", os.path.getsize(DST))
print("新 tags 部件:", [n for n in data if "/tags/" in n and "_s" in n.rsplit("/",1)[-1]])
from pptx import Presentation
print("页数", len(Presentation(DST).slides))
