import zipfile, re
from lxml import etree
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template23.pptx"
z=zipfile.ZipFile(P)
bad=[]
for n in z.namelist():
    if n.endswith(".xml") or n.endswith(".rels"):
        try: etree.fromstring(z.read(n))
        except Exception as e: bad.append((n,str(e)[:120]))
print("XML 解析失败:", bad if bad else "无")
pres=z.read("ppt/presentation.xml").decode("utf-8")
i=pres.find("<p:sldIdLst>"); j=pres.find("</p:sldIdLst>")
lst=re.findall(r'<p:sldId id="(\d+)" r:id="(rId\d+)"/>', pres[i:j])
print("sldId 条数", len(lst), "唯一 id", len(set(x[0] for x in lst)), "唯一 rId", len(set(x[1] for x in lst)))
rels=z.read("ppt/_rels/presentation.xml.rels").decode("utf-8")
rl=re.findall(r'Id="(rId\d+)"[^>]*Target="([^"]+)"', rels)
print("rels 条数", len(rl), "唯一 Id", len(set(x[0] for x in rl)))
missing=[r for r in lst if r[1] not in {x[0] for x in rl}]
print("sldId 指向不存在的 rel:", missing)
tgt={x[0]:x[1] for x in rl}
setfiles=set(z.namelist())
miss=[(k,v) for k,v in tgt.items() if v.startswith("slides/") and ("ppt/"+v) not in setfiles]
print("rel 指向不存在的 slide 文件:", miss)
print("zip 条目数", len(z.namelist()), "唯一", len(set(z.namelist())))
print("首条", z.namelist()[0], "前5", z.namelist()[:5])
