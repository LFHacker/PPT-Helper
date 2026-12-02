import zipfile, re
SRC=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
z=zipfile.ZipFile(SRC)
names=z.namelist()
print("entries", len(names))
for n in names:
    if n.startswith("ppt/slides/") or n in ("[Content_Types].xml","ppt/presentation.xml","ppt/_rels/presentation.xml.rels"):
        print(" ", n, z.getinfo(n).file_size)
ct=z.read("[Content_Types].xml").decode("utf-8")
print("\n--- CT override sample ---")
for m in re.findall(r'<Override[^>]*slides/slide\d+\.xml[^>]*/>', ct)[:3]:
    print(m)
pres=z.read("ppt/presentation.xml").decode("utf-8")
i=pres.find("<p:sldIdLst>")
print("\n--- sldIdLst head ---")
print(pres[i:i+400])
rels=z.read("ppt/_rels/presentation.xml.rels").decode("utf-8")
print("\n--- pres rels tail ---")
print(rels[-600:])
