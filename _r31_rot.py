import zipfile,re
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template23.pptx"
z=zipfile.ZipFile(P)
tot={'rot':0,'flipH':0,'flipV':0,'grp':0,'grpNest':0}
for n in z.namelist():
    if n.startswith("ppt/slides/slide") and n.endswith(".xml"):
        x=z.read(n).decode("utf-8")
        tot['rot']+=len(re.findall(r'\brot="',x))
        tot['flipH']+=len(re.findall(r'flipH="1"',x))
        tot['flipV']+=len(re.findall(r'flipV="1"',x))
        tot['grp']+=len(re.findall(r'<p:grpSp>',x))
        tot['grpNest']+=len(re.findall(r'<p:grpSpPr>',x))
print(tot)
# 检查有无 chOff != off 的组
x=z.read("ppt/slides/slide5.xml").decode("utf-8")
for m in re.finditer(r'<p:grpSpPr>.*?</p:grpSpPr>', x, re.S)  :
    print(m.group(0)[:300].replace("\n",""))
    break
