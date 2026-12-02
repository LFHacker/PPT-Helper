# -*- coding: utf-8 -*-
import zipfile, re, os, sys
SRC=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
def build(dst, copies, newstart=20, droptags=False):
    zin=zipfile.ZipFile(SRC); data={n:zin.read(n) for n in zin.namelist()}; zin.close()
    pres=data["ppt/presentation.xml"].decode("utf-8")
    rels=data["ppt/_rels/presentation.xml.rels"].decode("utf-8")
    ct=data["[Content_Types].xml"].decode("utf-8")
    next_rid=max(int(x) for x in re.findall(r'Id="rId(\d+)"',rels))+1
    next_sid=max(int(x) for x in re.findall(r'<p:sldId id="(\d+)"',pres))+1
    a_sld=a_rel=a_ct=""
    for i,src in enumerate(copies):
        nn=newstart+i
        data[f"ppt/slides/slide{nn}.xml"]=data[f"ppt/slides/slide{src}.xml"]
        r=data[f"ppt/slides/_rels/slide{src}.xml.rels"].decode("utf-8")
        if droptags:
            r=re.sub(r'<Relationship[^>]*/tags/[^>]*/>','',r)
        data[f"ppt/slides/_rels/slide{nn}.xml.rels"]=r.encode("utf-8")
        rid=f"rId{next_rid+i}"; sid=next_sid+i
        a_sld+=f'<p:sldId id="{sid}" r:id="{rid}"/>'
        a_rel+=(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/'
                f'2006/relationships/slide" Target="slides/slide{nn}.xml"/>')
        a_ct+=(f'<Override PartName="/ppt/slides/slide{nn}.xml" ContentType="application/vnd.'
               f'openxmlformats-officedocument.presentationml.slide+xml"/>')
    pres=pres.replace("</p:sldIdLst>",a_sld+"</p:sldIdLst>",1)
    rels=rels.replace("</Relationships>",a_rel+"</Relationships>",1)
    ct=ct.replace("</Types>",a_ct+"</Types>",1)
    data["ppt/presentation.xml"]=pres.encode(); data["ppt/_rels/presentation.xml.rels"]=rels.encode()
    data["[Content_Types].xml"]=ct.encode()
    order=["[Content_Types].xml"]+sorted(k for k in data if k!="[Content_Types].xml")
    if os.path.exists(dst): os.remove(dst)
    with zipfile.ZipFile(dst,"w",zipfile.ZIP_DEFLATED) as z:
        for n in order: z.writestr(n,data[n])
    print("built",os.path.basename(dst))
build(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_dupA.pptx",[5])          # 只复制 slide5
build(r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\_dupB.pptx",[5,6],droptags=True)
