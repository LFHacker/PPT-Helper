import zipfile,re
P=r"D:\0.computer\1.Python\ppt-helper\work31-renmin-daibiao\template.pptx"
z=zipfile.ZipFile(P)
print([n for n in z.namelist() if "tags" in n])
ct=z.read("[Content_Types].xml").decode()
print("CT Defaults:", re.findall(r'<Default Extension="(\w+)"', ct))
print("tags Override:", re.findall(r'<Override[^>]*tags[^>]*/>', ct))
print(z.read("ppt/tags/tag1.xml").decode()[:400])
