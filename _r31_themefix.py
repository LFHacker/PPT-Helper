# -*- coding: utf-8 -*-
"""把模板主题/版式里那 6 个「本机没有」的族名换成七款内的字体，
这样换机不会回退，也能被 embed 一并处理。幻灯片正文 run 全部已写死三档字体，不受影响。"""
import zipfile, os, re
SRC=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v5.pptx"
DST=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\out\deck_v7.pptx"
MAP={
 "思源黑体 CN Medium":"方正楷体_GBK",
 "思源黑体 CN Bold":"方正楷体_GBK",
 "思源宋体 CN Heavy":"方正楷体_GBK",
 "阿里巴巴普惠体 M":"方正楷体_GBK",
 "阿里巴巴普惠体 R":"方正楷体_GBK",
 "汉仪许静行楷W":"方正北魏楷书_GBK",
}
zin=zipfile.ZipFile(SRC); data={n:zin.read(n) for n in zin.namelist()}; zin.close()
hits=0
for n in list(data):
    if not (n.endswith(".xml") and (n.startswith("ppt/theme/") or n.startswith("ppt/slideLayouts/") or n.startswith("ppt/slideMasters/") or n.startswith("ppt/slides/"))):
        continue
    try: txt=data[n].decode("utf-8")
    except UnicodeDecodeError: continue
    orig=txt
    for k,v in MAP.items():
        if k in txt:
            hits+=txt.count(k); txt=txt.replace(k,v)
    if txt!=orig: data[n]=txt.encode("utf-8")
order=["[Content_Types].xml"]+sorted(k for k in data if k!="[Content_Types].xml")
if os.path.exists(DST): os.remove(DST)
with zipfile.ZipFile(DST,"w",zipfile.ZIP_DEFLATED) as z:
    for n in order: z.writestr(n,data[n])
print("replacements:", hits, "size", os.path.getsize(DST))
